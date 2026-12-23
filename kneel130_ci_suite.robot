*** Settings ***
Suite Setup                   Setup
Suite Teardown                Teardown
Test Teardown                 Test Teardown
Resource                      ${RENODEKEYWORDS}

*** Variables ***
${REPL}                     ${CURDIR}/kneel130_silabs_board.repl
${ELF}                      ${CURDIR}/kneel130_demo.elf
${BASE}                     0x50090000
${CTRL}                     0x50090004
${STATUS}                   0x50090008
${CQ_GATE}                  0x5009000c
${SPAD_WIN}                 0x50090010
${MESH_TX}                  0x50090018
${MESH_RX}                  0x5009001c
${NODE_CFG}                 0x50090020
${MESH_META}                0x50090024
${MESH_STATS}               0x50090028

*** Test Cases ***
1. Verify KNEEL-130 Chip ID And OPT_SYNC Coexistence
    [Documentation]           Deterministic register & optical coexistence gate
    Execute Command           mach create "sentinel_ci_node"
    Execute Command           machine LoadPlatformDescription @${REPL}

    ${chip_id}=             Execute Command  sysbus ReadDoubleWord ${BASE}
    Should Contain            ${chip_id}     0x4B4E0130

    Execute Command           sysbus WriteDoubleWord ${SPAD_WIN} 0x01
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    ${st_locked}=           Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${st_locked}   0x00000004

    Execute Command           sysbus WriteDoubleWord ${SPAD_WIN} 0x00
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    ${st_after}=            Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${st_after}    0x00000014

2. Verify Compiled Cortex-M33 C Firmware Boot And UART Output
    [Documentation]           Boots kneel130_demo.elf and asserts live usart0 telemetry
    Execute Command           mach create "sentinel_fw_node"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Create Terminal Tester    sysbus.usart0
    Execute Command           sysbus LoadELF @${ELF}
    Start Emulation
    Wait For Line On Uart     0x4B4E0130
    Wait For Line On Uart     OPT_COLLISION CAUGHT
    Wait For Line On Uart     ALL 4 KNEEL-130 VIRTUAL HARDWARE DRIVER TESTS PASSED

3. Verify 2-Node Virtual BLE Mesh ADV_NONCONN_IND Delivery
    [Documentation]           Node 1 (Watch) broadcasts 3-Ch BLE frame; Node 2 (Gateway) receives it
    Execute Command           mach create "sentinel_watch_1"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Execute Command           mach create "sentinel_gateway_2"
    Execute Command           machine LoadPlatformDescription @${REPL}

    # Node 1 (Watch) tags CQ=4 (VALID_PERFUSION_DROP), loads frame 0x0104596C (ID=1, CQ=4, Risk=89%, HR=108), fires TX
    Execute Command           mach set "sentinel_watch_1"
    Execute Command           sysbus WriteDoubleWord ${CQ_GATE} 0x04
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x0104596C
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03

    # Node 2 (Gateway) verifies RX_READY (bit 3 => 0x0000000C) and pops exact frame 0x0104596C
    Execute Command           mach set "sentinel_gateway_2"
    ${gw_st}=               Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${gw_st}       0x0000000C
    ${rx_pkt}=              Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${rx_pkt}      0x0104596C

4. Verify 4-Node Multi-Hop Mesh With Relay Dedup And TTL Isolation
    [Documentation]           Two watches (G0) -> Relay (Dedup + TTL>=2) -> Gateway (G1 only)
    Execute Command           mach create "mh_watch_1"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Execute Command           mach create "mh_watch_2"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Execute Command           mach create "mh_relay_3"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Execute Command           mach create "mh_gateway_4"
    Execute Command           machine LoadPlatformDescription @${REPL}

    # Clear shared RF channels and assign node IDs / RF hop zones
    Execute Command           mach set "mh_watch_1"
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x08
    Execute Command           sysbus WriteDoubleWord ${NODE_CFG} 0x02000001
    Execute Command           mach set "mh_watch_2"
    Execute Command           sysbus WriteDoubleWord ${NODE_CFG} 0x02000002
    Execute Command           mach set "mh_relay_3"
    Execute Command           sysbus WriteDoubleWord ${NODE_CFG} 0x02010103
    Execute Command           mach set "mh_gateway_4"
    Execute Command           sysbus WriteDoubleWord ${NODE_CFG} 0x01020204

    # Watch 1 sends ADHF frame + intentional duplicate retry (both TTL=2)
    Execute Command           mach set "mh_watch_1"
    Execute Command           sysbus WriteDoubleWord ${CQ_GATE} 0x04
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x0104596C
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03

    # Watch 2 sends Sepsis frame (TTL=2) + local-only frame (TTL=1)
    Execute Command           mach set "mh_watch_2"
    Execute Command           sysbus WriteDoubleWord ${CQ_GATE} 0x04
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x0104547C
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    Execute Command           sysbus WriteDoubleWord ${CQ_GATE} 0x00
    Execute Command           sysbus WriteDoubleWord ${MESH_META} 0x00010202
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x03001642
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03

    # Verify RF isolation: Gateway (G1) cannot hear Watches (G0) directly
    Execute Command           mach set "mh_gateway_4"
    ${gw_pre}=              Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${gw_pre}      0x00000004

    # Relay receives 3 unique frames (drops 1 dup), forwards only 2 with TTL>=2
    Execute Command           mach set "mh_relay_3"
    ${r1}=                  Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${r1}          0x0104596C
    Execute Command           sysbus WriteDoubleWord ${MESH_META} 0x01010301
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x0104596C
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    ${r2}=                  Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${r2}          0x0104547C
    Execute Command           sysbus WriteDoubleWord ${MESH_META} 0x01010302
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x0104547C
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    ${r3}=                  Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${r3}          0x03001642
    ${r_st}=                Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${r_st}        0x00000024
    ${r_stats}=             Execute Command  sysbus ReadDoubleWord ${MESH_STATS}
    Should Contain            ${r_stats}     0x01020302

    # Gateway receives exactly 2 relayed frames across 2 hops (TTL=1 blocked at Relay)
    Execute Command           mach set "mh_gateway_4"
    ${gw_rdy}=              Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${gw_rdy}      0x0000000C
    ${g1}=                  Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${g1}          0x0104596C
    ${gm1}=                 Execute Command  sysbus ReadDoubleWord ${MESH_META}
    Should Contain            ${gm1}         0x01010301
    ${g2}=                  Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${g2}          0x0104547C
    ${gm2}=                 Execute Command  sysbus ReadDoubleWord ${MESH_META}
    Should Contain            ${gm2}         0x01010302
    ${gw_end}=              Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${gw_end}      0x00000004
    ${g_stats}=             Execute Command  sysbus ReadDoubleWord ${MESH_STATS}
    Should Contain            ${g_stats}     0x00000200
