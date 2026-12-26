`default_nettype none
module kneel130_spi_optsync (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        spi_cs_n,
    input  wire        spi_sclk,
    input  wire        spi_mosi,
    output reg         spi_miso,
    input  wire        spad_win_i,
    input  wire        uvlo_i,
    output wire        rf_allow_o,
    output wire        pa_en_lv_o,
    output wire        opt_collision_o,
    output wire        opt_sync_en_o,
    output reg         tx_go_pulse_o,
    output reg         clear_air_pulse_o,
    output wire        irq_o,
    output wire [2:0]  cq_gate_o,
    output wire [2:0]  ch_mask_o,
    input  wire        rx_push_i,
    input  wire [31:0] rx_data_i,
    input  wire [31:0] rx_meta_i
);
    localparam [31:0] CHIP_ID_VALUE    = 32'h4B4E_0130;
    localparam [31:0] DEFAULT_NODE_CFG = 32'h0201_0001;
    localparam [3:0]  TX_BUSY_CYCLES   = 4'd8;
    localparam [6:0]  ADDR_CHIP_ID=7'h00, ADDR_CTRL=7'h04, ADDR_STATUS=7'h08, ADDR_CQ_GATE=7'h0C;
    localparam [6:0]  ADDR_SPAD_WIN=7'h10, ADDR_CH_MASK=7'h14, ADDR_MESH_TX=7'h18, ADDR_MESH_RX=7'h1C;
    localparam [6:0]  ADDR_NODE_CFG=7'h20, ADDR_MESH_META=7'h24, ADDR_MESH_STATS=7'h28;

    reg [1:0] rst_sync_sr;
    wire sys_rst_n = rst_sync_sr[1];
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) rst_sync_sr <= 2'b00; else rst_sync_sr <= {rst_sync_sr[0], 1'b1};
    end

    reg [2:0] cs_sr, sclk_sr;
    reg [1:0] mosi_sr, spad_sr, uvlo_sr;
    always @(posedge clk or negedge sys_rst_n) begin
        if (!sys_rst_n) begin
            cs_sr <= 3'b111; sclk_sr <= 3'b000; mosi_sr <= 2'b00; spad_sr <= 2'b00; uvlo_sr <= 2'b00;
        end else begin
            cs_sr   <= {cs_sr[1:0], spi_cs_n};
            sclk_sr <= {sclk_sr[1:0], spi_sclk};
            mosi_sr <= {mosi_sr[0], spi_mosi};
            spad_sr <= {spad_sr[0], spad_win_i};
            uvlo_sr <= {uvlo_sr[0], uvlo_i};
        end
    end

    wire cs_active = ~cs_sr[1], cs_fall = (cs_sr[2:1] == 2'b10);
    wire sclk_rise = (sclk_sr[2:1] == 2'b01), sclk_fall = (sclk_sr[2:1] == 2'b10);
    wire mosi_sample = mosi_sr[1], spad_sync = spad_sr[1], uvlo_sync = uvlo_sr[1];

    reg opt_sync_en, sw_spad_win, rx_valid, last_rx_valid, opt_collision;
    reg [2:0]  cq_gate, ch_mask;
    reg [3:0]  burst_count, tx_busy_cnt;
    reg [7:0]  tx_cnt, rx_cnt, fwd_cnt, dedup_drops;
    reg [31:0] mesh_tx_reg, rx_data_reg, rx_meta_reg, tx_meta_reg, node_cfg_reg;
    reg [39:0] last_rx_key;

    wire spad_win_eff = sw_spad_win | spad_sync;
    wire tx_active = (tx_busy_cnt != 4'd0);
    wire aon_sleep = ~tx_active;
    wire [31:0] ctrl_rd_val   = {28'd0, 1'b0, 1'b0, opt_sync_en, 1'b0};
    wire [31:0] status_rd_val = {24'd0, burst_count, rx_valid, aon_sleep, opt_collision, tx_active};
    wire [31:0] stats_rd_val  = {dedup_drops, fwd_cnt, rx_cnt, tx_cnt};

    assign rf_allow_o      = ~(spad_win_eff & opt_sync_en);
    assign pa_en_lv_o      = tx_active & (~uvlo_sync) & (~(spad_win_eff & opt_sync_en));
    assign opt_collision_o = opt_collision;
    assign opt_sync_en_o   = opt_sync_en;
    assign irq_o           = opt_collision | rx_valid;
    assign cq_gate_o       = cq_gate;
    assign ch_mask_o       = ch_mask;

    reg [5:0]  bit_cnt;
    reg        cmd_rw, spi_wr_valid, spi_rx_pop;
    reg [6:0]  cmd_addr, spi_wr_addr;
    reg [31:0] rx_shift, tx_shift, spi_wr_data;
    wire [6:0] next_cmd_addr = {cmd_addr[5:0], mosi_sample};

    reg [31:0] reg_read_data;
    always @(*) begin
        case (next_cmd_addr)
            ADDR_CHIP_ID:    reg_read_data = CHIP_ID_VALUE;
            ADDR_CTRL:       reg_read_data = ctrl_rd_val;
            ADDR_STATUS:     reg_read_data = status_rd_val;
            ADDR_CQ_GATE:    reg_read_data = {29'd0, cq_gate};
            ADDR_SPAD_WIN:   reg_read_data = {31'd0, spad_win_eff};
            ADDR_CH_MASK:    reg_read_data = {29'd0, ch_mask};
            ADDR_MESH_TX:    reg_read_data = mesh_tx_reg;
            ADDR_MESH_RX:    reg_read_data = rx_data_reg;
            ADDR_NODE_CFG:   reg_read_data = node_cfg_reg;
            ADDR_MESH_META:  reg_read_data = rx_meta_reg;
            ADDR_MESH_STATS: reg_read_data = stats_rd_val;
            default:         reg_read_data = 32'd0;
        endcase
    end
    always @(posedge clk or negedge sys_rst_n) begin
        if (!sys_rst_n) begin
            bit_cnt <= 6'd0; cmd_rw <= 1'b0; cmd_addr <= 7'd0;
            rx_shift <= 32'd0; tx_shift <= 32'd0; spi_miso <= 1'b0;
            spi_wr_valid <= 1'b0; spi_wr_addr <= 7'd0; spi_wr_data <= 32'd0; spi_rx_pop <= 1'b0;
        end else begin
            spi_wr_valid <= 1'b0; spi_rx_pop <= 1'b0;
            if (cs_fall) begin
                bit_cnt <= 6'd0; cmd_rw <= 1'b0; cmd_addr <= 7'd0;
                rx_shift <= 32'd0; tx_shift <= 32'd0; spi_miso <= 1'b0;
            end else if (!cs_active) begin
                bit_cnt <= 6'd0; spi_miso <= 1'b0;
            end else if (sclk_rise) begin
                if (bit_cnt == 6'd0) cmd_rw <= mosi_sample;
                else if (bit_cnt <= 6'd7) begin
                    cmd_addr <= next_cmd_addr;
                    if (bit_cnt == 6'd7 && !cmd_rw) begin
                        tx_shift <= reg_read_data;
                        if (next_cmd_addr == ADDR_MESH_RX && rx_valid) spi_rx_pop <= 1'b1;
                    end
                end else if (bit_cnt <= 6'd39) begin
                    rx_shift <= {rx_shift[30:0], mosi_sample};
                    if (bit_cnt == 6'd39 && cmd_rw) begin
                        spi_wr_valid <= 1'b1; spi_wr_addr <= cmd_addr;
                        spi_wr_data  <= {rx_shift[30:0], mosi_sample};
                    end
                end
                if (bit_cnt < 6'd40) bit_cnt <= bit_cnt + 6'd1;
            end else if (sclk_fall && bit_cnt >= 6'd8 && bit_cnt <= 6'd39) begin
                spi_miso <= tx_shift[31]; tx_shift <= {tx_shift[30:0], 1'b0};
            end
        end
    end

    wire [39:0] incoming_rx_key = {rx_meta_i[7:0], rx_data_i};
    wire rx_is_dup   = last_rx_valid && (incoming_rx_key == last_rx_key);
    wire wr_sw_reset = spi_wr_valid && (spi_wr_addr == ADDR_CTRL) && spi_wr_data[2];

    always @(posedge clk or negedge sys_rst_n) begin
        if (!sys_rst_n) begin
            opt_sync_en <= 1'b1; cq_gate <= 3'd0; sw_spad_win <= 1'b0; ch_mask <= 3'b111;
            mesh_tx_reg <= 32'd0; rx_data_reg <= 32'd0; rx_meta_reg <= 32'd0; tx_meta_reg <= 32'd0;
            node_cfg_reg <= DEFAULT_NODE_CFG; rx_valid <= 1'b0; last_rx_valid <= 1'b0; last_rx_key <= 40'd0;
            burst_count <= 4'd0; opt_collision <= 1'b0; tx_busy_cnt <= 4'd0;
            tx_cnt <= 8'd0; rx_cnt <= 8'd0; fwd_cnt <= 8'd0; dedup_drops <= 8'd0;
            tx_go_pulse_o <= 1'b0; clear_air_pulse_o <= 1'b0;
        end else if (wr_sw_reset) begin
            opt_sync_en <= 1'b1; cq_gate <= 3'd0; sw_spad_win <= 1'b0; ch_mask <= 3'b111;
            mesh_tx_reg <= 32'd0; rx_data_reg <= 32'd0; rx_meta_reg <= 32'd0; tx_meta_reg <= 32'd0;
            node_cfg_reg <= DEFAULT_NODE_CFG; rx_valid <= 1'b0; last_rx_valid <= 1'b0; last_rx_key <= 40'd0;
            burst_count <= 4'd0; opt_collision <= 1'b0; tx_busy_cnt <= 4'd0;
            tx_cnt <= 8'd0; rx_cnt <= 8'd0; fwd_cnt <= 8'd0; dedup_drops <= 8'd0;
            tx_go_pulse_o <= 1'b0; clear_air_pulse_o <= 1'b0;
        end else begin
            tx_go_pulse_o <= 1'b0; clear_air_pulse_o <= 1'b0;
            if (tx_busy_cnt != 4'd0) tx_busy_cnt <= tx_busy_cnt - 4'd1;
            if (spi_rx_pop) rx_valid <= 1'b0;
            if (rx_push_i) begin
                if (rx_is_dup) dedup_drops <= dedup_drops + 8'd1;
                else begin
                    rx_data_reg <= rx_data_i; rx_meta_reg <= rx_meta_i; rx_valid <= 1'b1;
                    last_rx_valid <= 1'b1; last_rx_key <= incoming_rx_key; rx_cnt <= rx_cnt + 8'd1;
                end
            end
            if (spi_wr_valid) begin
                case (spi_wr_addr)
                    ADDR_CTRL: begin
                        if (spi_wr_data[3]) begin
                            rx_valid <= 1'b0; last_rx_valid <= 1'b0; clear_air_pulse_o <= 1'b1;
                        end else begin
                            opt_sync_en <= spi_wr_data[1];
                            if (spi_wr_data[0]) begin
                                if (spad_win_eff) opt_collision <= ~spi_wr_data[1];
                                else if (!uvlo_sync) begin
                                    opt_collision <= 1'b0; tx_go_pulse_o <= 1'b1; tx_busy_cnt <= TX_BUSY_CYCLES;
                                    burst_count <= burst_count + 4'd1; tx_cnt <= tx_cnt + 8'd1;
                                    if ((tx_meta_reg[7:0] != 8'd0) && (tx_meta_reg[7:0] != node_cfg_reg[7:0]))
                                        fwd_cnt <= fwd_cnt + 8'd1;
                                    tx_meta_reg <= 32'd0;
                                end
                            end
                        end
                    end
                    ADDR_CQ_GATE:   cq_gate      <= spi_wr_data[2:0];
                    ADDR_SPAD_WIN:  sw_spad_win  <= spi_wr_data[0];
                    ADDR_CH_MASK:   ch_mask      <= spi_wr_data[2:0];
                    ADDR_MESH_TX:   mesh_tx_reg  <= spi_wr_data;
                    ADDR_NODE_CFG:  node_cfg_reg <= {4'd0, spi_wr_data[27:0]};
                    ADDR_MESH_META: tx_meta_reg  <= spi_wr_data;
                    default: begin end
                endcase
            end
        end
    end
endmodule
`default_nettype wire
