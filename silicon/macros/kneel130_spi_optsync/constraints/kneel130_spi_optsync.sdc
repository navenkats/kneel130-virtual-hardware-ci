create_clock -name clk -period 20.0 [get_ports clk]
set_clock_uncertainty 0.25 [get_clocks clk]
set_clock_transition  0.20 [get_clocks clk]
set_false_path -from [get_ports rst_n]
set data_inputs [get_ports {spi_cs_n spi_sclk spi_mosi spad_win_i uvlo_i rx_push_i rx_data_i* rx_meta_i*}]
set_input_delay -clock clk -max 4.0 $data_inputs
set_input_delay -clock clk -min 0.5 $data_inputs
set_output_delay -clock clk -max 4.0 [all_outputs]
set_output_delay -clock clk -min 0.5 [all_outputs]
set_load 0.03 [all_outputs]
set_max_fanout 12 [current_design]
set_input_transition 0.35 [get_ports {rst_n spi_cs_n spi_sclk spi_mosi spad_win_i uvlo_i rx_push_i rx_data_i* rx_meta_i*}]
