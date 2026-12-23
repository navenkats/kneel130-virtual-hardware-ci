import System

if request.IsInit:
    kneel_ctrl = 0x02
    kneel_cq_gate = 0x00
    kneel_spad_win = 0x00
    kneel_ch_mask = 0x07
    kneel_bursts = 0
    kneel_collision = 0
    kneel_mesh_tx = 0
    kneel_last_tx = 0
    kneel_last_rx = 0
    self.NoisyLog("KNEEL-130 Virtual Companion initialized (AON Run 11N: 101.4 nA sleep)")
elif request.IsRead:
    if request.Offset == 0x00:
        request.Value = 0x4B4E0130
    elif request.Offset == 0x04:
        request.Value = kneel_ctrl
    elif request.Offset == 0x08:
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
        air = System.Environment.GetEnvironmentVariable("KNEEL_BLE_MESH_PKT")
        val = int(air) if air else 0
        kneel_last_rx = val
        self.InfoLog("KNEEL-130 MESH RX: Received BLE ADV_NONCONN_IND frame 0x%08X" % val)
        request.Value = val
    else:
        request.Value = 0
elif request.IsWrite:
    if request.Offset == 0x04:
        kneel_ctrl = request.Value & 0x03
        if request.Value & 0x01:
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
                pkt = kneel_mesh_tx if kneel_mesh_tx != 0 else (((kneel_cq_gate & 0xF) << 16) | (kneel_bursts & 0xFFFF))
                kneel_last_tx = pkt
                System.Environment.SetEnvironmentVariable("KNEEL_BLE_MESH_PKT", str(pkt))
                self.InfoLog("KNEEL-130 TX BURST #%d: Ch37->Ch38->Ch39 ADV_NONCONN_IND (CQ=%d, PKT=0x%08X)" % (kneel_bursts, kneel_cq_gate, pkt))
    elif request.Offset == 0x0C:
        kneel_cq_gate = request.Value & 0x07
    elif request.Offset == 0x10:
        kneel_spad_win = request.Value & 0x01
    elif request.Offset == 0x14:
        kneel_ch_mask = request.Value & 0x07
    elif request.Offset == 0x18:
        kneel_mesh_tx = request.Value
