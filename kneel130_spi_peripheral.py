# Renode IronPython Peripheral for KNEEL-130 Companion ASIC (v2 Multi-Hop Mesh)
# Attach via `Python.PythonPeripheral` in kneel130_silabs_board.repl
#
# Extended Mesh Register Map:
#   0x00 REG_CHIP_ID    (R)   : 0x4B4E0130 ('KN' + 0x0130)
#   0x04 REG_CTRL       (R/W) : bit0=TX_GO, bit1=OPT_SYNC_EN, bit2=SW_RESET, bit3=CLEAR_AIR
#   0x08 REG_STATUS     (R)   : bits[7:4]=BURSTS, bit3=RX_READY, bit2=AON_SLEEP, bit1=OPT_COLLISION
#   0x0C REG_CQ_GATE    (R/W) : Watch-Skin Contact-Q state (0..4)
#   0x10 REG_SPAD_WIN   (R/W) : bit0=1 while SPAD optical exposure window is active
#   0x14 REG_CH_MASK    (R/W) : bit0=Ch37, bit1=Ch38, bit2=Ch39
#   0x18 REG_MESH_TX    (W)   : 32-bit packed frame [seq:8][cq:8][risk:8][hr:8]
#   0x1C REG_MESH_RX    (R)   : Pops next unread frame from RX FIFO (or legacy slot)
#   0x20 REG_NODE_CFG   (R/W) : [tx_ttl:4][rx_mask:8][tx_group:8][node_id:8] (enables v2 mesh)
#   0x24 REG_MESH_META  (R/W) : [hop_cnt:8][ttl:8][last_hop:8][src_id:8]
#   0x28 REG_MESH_STATS (R)   : [dedup_drops:8][fwd_cnt:8][rx_cnt:8][tx_cnt:8]
import System

if request.IsInit:
    kneel_ctrl = 0x02          # OPT_SYNC_EN=1
    kneel_cq_gate = 0x00       # 0=VALID
    kneel_spad_win = 0x00      # 0=IDLE, 1=SPAD optical exposure active
    kneel_ch_mask = 0x07       # Ch37, Ch38, Ch39
    kneel_bursts = 0
    kneel_collision = 0
    kneel_mesh_tx = 0
    kneel_last_tx = 0
    kneel_last_rx = 0
    # v2 Multi-Hop Mesh State (lock-free per-transmitter air channels)
    kneel_cfg_set = False
    kneel_node_id = 1
    kneel_tx_group = 0
    kneel_rx_mask = 0x01
    kneel_tx_ttl = 2
    kneel_meta_override = 0
    kneel_last_rx_meta = 0
    kneel_rx_fifo = []
    kneel_cursors = {}
    kneel_seen = {}
    kneel_tx_cnt = 0
    kneel_rx_cnt = 0
    kneel_fwd_cnt = 0
    kneel_dedup_drops = 0
    self.NoisyLog("KNEEL-130 Virtual Companion v2 initialized (Multi-Hop Mesh + AON Run 11N: 101.4 nA)")

elif request.IsRead:
    # Poll all reachable RF hop groups before STATUS, MESH_RX, or MESH_STATS reads
    if kneel_cfg_set and (request.Offset == 0x08 or request.Offset == 0x1C or request.Offset == 0x28):
        for g in range(4):
            if (kneel_rx_mask & (1 << g)) == 0:
                continue
            for n in range(1, 9):
                if g == kneel_tx_group and n == kneel_node_id:
                    continue
                env_key = "KNEEL_AIR_G%d_N%d" % (g, n)
                raw_log = System.Environment.GetEnvironmentVariable(env_key)
                if not raw_log:
                    continue
                entries = [e for e in raw_log.split(",") if e]
                cur = kneel_cursors.get((g, n), 0)
                if cur < len(entries):
                    for entry in entries[cur:]:
                        parts = entry.split(":")
                        if len(parts) == 6:
                            src_id = int(parts[1]) & 0xFF
                            last_hop = int(parts[2]) & 0xFF
                            ttl = int(parts[3]) & 0xFF
                            hop_cnt = int(parts[4]) & 0xFF
                            pkt_val = int(parts[5], 16) & 0xFFFFFFFF
                            cache_key = (src_id, pkt_val)
                            if cache_key in kneel_seen:
                                kneel_dedup_drops += 1
                                self.InfoLog("KNEEL-130 MESH DEDUP [Node %d]: Dropped duplicate PKT=0x%08X from Src=%d (via Hop=%d)" % (kneel_node_id, pkt_val, src_id, last_hop))
                            else:
                                kneel_seen[cache_key] = True
                                meta_val = ((hop_cnt & 0xFF) << 24) | ((ttl & 0xFF) << 16) | ((last_hop & 0xFF) << 8) | (src_id & 0xFF)
                                kneel_rx_fifo.append((meta_val, pkt_val))
                    kneel_cursors[(g, n)] = len(entries)

    if request.Offset == 0x00:
        request.Value = 0x4B4E0130
    elif request.Offset == 0x04:
        request.Value = kneel_ctrl
    elif request.Offset == 0x08:
        if kneel_cfg_set:
            rx_ready = 1 if len(kneel_rx_fifo) > 0 else 0
        else:
            air = System.Environment.GetEnvironmentVariable("KNEEL_BLE_MESH_PKT")
            air_val = int(air) if air else 0
            rx_ready = 1 if (air_val != 0 and air_val != kneel_last_rx and air_val != kneel_last_tx) else 0
        request.Value = ((kneel_bursts & 0xF) << 4) | (rx_ready << 3) | (1 << 2) | (kneel_collision << 1)
    elif request.Offset == 0x0C:
        request.Value = kneel_cq_gate
    elif request.Offset == 0x10:
        request.Value = kneel_spad_win
    elif request.Offset == 0x14:
        request.Value = kneel_ch_mask
    elif request.Offset == 0x1C:
        if kneel_cfg_set:
            if len(kneel_rx_fifo) > 0:
                meta_val, pkt_val = kneel_rx_fifo.pop(0)
                kneel_last_rx_meta = meta_val
                kneel_last_rx = pkt_val
                kneel_rx_cnt += 1
                src_id = meta_val & 0xFF
                last_hop = (meta_val >> 8) & 0xFF
                ttl = (meta_val >> 16) & 0xFF
                hop_cnt = (meta_val >> 24) & 0xFF
                self.InfoLog("KNEEL-130 MESH RX [Node %d]: Src=%d via=%d Hops=%d TTL=%d PKT=0x%08X" % (kneel_node_id, src_id, last_hop, hop_cnt, ttl, pkt_val))
                request.Value = pkt_val
            else:
                request.Value = 0
        else:
            air = System.Environment.GetEnvironmentVariable("KNEEL_BLE_MESH_PKT")
            val = int(air) if air else 0
            kneel_last_rx = val
            self.InfoLog("KNEEL-130 MESH RX: Received BLE ADV_NONCONN_IND frame 0x%08X" % val)
            request.Value = val
    elif request.Offset == 0x20:
        request.Value = ((kneel_tx_ttl & 0xF) << 24) | ((kneel_rx_mask & 0xFF) << 16) | ((kneel_tx_group & 0xFF) << 8) | (kneel_node_id & 0xFF)
    elif request.Offset == 0x24:
        request.Value = kneel_last_rx_meta
    elif request.Offset == 0x28:
        request.Value = ((kneel_dedup_drops & 0xFF) << 24) | ((kneel_fwd_cnt & 0xFF) << 16) | ((kneel_rx_cnt & 0xFF) << 8) | (kneel_tx_cnt & 0xFF)
    else:
        request.Value = 0

elif request.IsWrite:
    val = int(request.Value)
    if request.Offset == 0x04:
        if (val & 0x08) != 0:
            # CLEAR_AIR: wipe shared virtual RF channels between test runs
            System.Environment.SetEnvironmentVariable("KNEEL_BLE_MESH_PKT", "0")
            for g in range(4):
                for n in range(1, 9):
                    System.Environment.SetEnvironmentVariable("KNEEL_AIR_G%d_N%d" % (g, n), "")
            self.InfoLog("KNEEL-130 MESH: Cleared all virtual RF hop channels (G0..G3)")
        elif (val & 0x04) != 0:
            # SW_RESET: restore local registers and clear message cache
            kneel_ctrl = 0x02
            kneel_cq_gate = 0x00
            kneel_spad_win = 0x00
            kneel_ch_mask = 0x07
            kneel_bursts = 0
            kneel_collision = 0
            kneel_mesh_tx = 0
            kneel_last_tx = 0
            kneel_last_rx = 0
            kneel_cfg_set = False
            kneel_meta_override = 0
            kneel_last_rx_meta = 0
            kneel_rx_fifo = []
            kneel_cursors = {}
            kneel_seen = {}
            kneel_tx_cnt = 0
            kneel_rx_cnt = 0
            kneel_fwd_cnt = 0
            kneel_dedup_drops = 0
        else:
            kneel_ctrl = val & 0x03
            if (val & 0x01) != 0:
                opt_sync = (kneel_ctrl & 0x02) != 0
                if kneel_spad_win and not opt_sync:
                    kneel_collision = 1
                    self.ErrorLog("KNEEL-130 OPT_COLLISION: BLE TX fired during SPAD optical window without OPT_SYNC!")
                elif kneel_spad_win and opt_sync:
                    kneel_collision = 0
                    self.InfoLog("KNEEL-130 OPT_SYNC: Deferred BLE TX until SPAD window closes (-68.4 dB isolation)")
                else:
                    kneel_collision = 0
                    kneel_bursts += 1
                    pkt = (kneel_mesh_tx if kneel_mesh_tx != 0 else (((kneel_cq_gate & 0xF) << 16) | (kneel_bursts & 0xFFFF))) & 0xFFFFFFFF
                    kneel_last_tx = pkt
                    kneel_tx_cnt += 1
                    if kneel_cfg_set:
                        if kneel_meta_override != 0:
                            src_id = kneel_meta_override & 0xFF
                            last_hop = (kneel_meta_override >> 8) & 0xFF
                            ttl = (kneel_meta_override >> 16) & 0xFF
                            hop_cnt = (kneel_meta_override >> 24) & 0xFF
                            kneel_meta_override = 0
                            if src_id != kneel_node_id:
                                kneel_fwd_cnt += 1
                        else:
                            src_id = kneel_node_id
                            last_hop = kneel_node_id
                            ttl = kneel_tx_ttl
                            hop_cnt = 0
                        env_key = "KNEEL_AIR_G%d_N%d" % (kneel_tx_group, kneel_node_id)
                        prev_log = System.Environment.GetEnvironmentVariable(env_key)
                        seq_idx = 1 if not prev_log else (len([e for e in prev_log.split(",") if e]) + 1)
                        frame_str = "%d:%d:%d:%d:%d:%08X" % (seq_idx, src_id, last_hop, ttl, hop_cnt, pkt)
                        new_log = frame_str if not prev_log else (prev_log + "," + frame_str)
                        System.Environment.SetEnvironmentVariable(env_key, new_log)
                        self.InfoLog("KNEEL-130 MESH TX [Node %d->G%d]: Src=%d Hop=%d TTL=%d CQ=%d PKT=0x%08X" % (kneel_node_id, kneel_tx_group, src_id, hop_cnt, ttl, kneel_cq_gate, pkt))
                    else:
                        System.Environment.SetEnvironmentVariable("KNEEL_BLE_MESH_PKT", str(pkt))
                        self.InfoLog("KNEEL-130 TX BURST #%d: Ch37->Ch38->Ch39 ADV_NONCONN_IND (CQ=%d, PKT=0x%08X)" % (kneel_bursts, kneel_cq_gate, pkt))
    elif request.Offset == 0x0C:
        kneel_cq_gate = val & 0x07
    elif request.Offset == 0x10:
        kneel_spad_win = val & 0x01
    elif request.Offset == 0x14:
        kneel_ch_mask = val & 0x07
    elif request.Offset == 0x18:
        kneel_mesh_tx = val & 0xFFFFFFFF
    elif request.Offset == 0x20:
        kneel_cfg_set = True
        kneel_node_id = val & 0xFF
        kneel_tx_group = (val >> 8) & 0xFF
        kneel_rx_mask = (val >> 16) & 0xFF
        kneel_tx_ttl = (val >> 24) & 0x0F
        self.InfoLog("KNEEL-130 MESH CFG: Node=%d TX_Group=G%d RX_Mask=0x%02X Default_TTL=%d" % (kneel_node_id, kneel_tx_group, kneel_rx_mask, kneel_tx_ttl))
    elif request.Offset == 0x24:
        kneel_meta_override = val & 0xFFFFFFFF
