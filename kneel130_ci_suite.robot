*** Settings ***
Suite Setup                   Setup
Suite Teardown                Teardown
Test Teardown                 Test Teardown
Resource                      ${RENODEKEYWORDS}

*** Variables ***
${REPL}                       ${CURDIR}/kneel130_silabs_board.repl
${ELF}                        ${CURDIR}/kneel130_demo.elf
${BASE}                       0x50090000
${CTRL}                       0x50090004
${STATUS}                     0x50090008
${CQ_GATE}                    0x5009000C
${SPAD_WIN}                   0x50090010
${MESH_TX}                    0x50090018
${MESH_RX}                    0x5009001C

*** Test Cases ***
1. Verify KNEEL-130 Chip ID And OPT_SYNC Coexistence
    Execute Command           mach create "sentinel_ci_node"
    Execute Command           machine LoadPlatformDescription @${REPL}
    ${chip_id}=               Execute Command  sysbus ReadDoubleWord ${BASE}
    Should Contain            ${chip_id}       0x4B4E0130
    Execute Command           sysbus WriteDoubleWord ${SPAD_WIN} 0x01
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    ${st_locked}=             Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${st_locked}     0x00000004
    Execute Command           sysbus WriteDoubleWord ${SPAD_WIN} 0x00
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    ${st_after}=              Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${st_after}      0x00000014

2. Verify Compiled Cortex-M33 C Firmware Boot And UART Output
    Execute Command           mach create "sentinel_fw_node"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Create Terminal Tester    sysbus.usart0
    Execute Command           sysbus LoadELF @${ELF}
    Start Emulation
    Wait For Line On Uart     0x4B4E0130
    Wait For Line On Uart     OPT_COLLISION CAUGHT
    Wait For Line On Uart     ALL 4 KNEEL-130 VIRTUAL HARDWARE DRIVER TESTS PASSED

3. Verify 2-Node Virtual BLE Mesh ADV_NONCONN_IND Delivery
    Execute Command           mach create "sentinel_watch_1"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Execute Command           mach create "sentinel_gateway_2"
    Execute Command           machine LoadPlatformDescription @${REPL}
    Execute Command           mach set "sentinel_watch_1"
    Execute Command           sysbus WriteDoubleWord ${CQ_GATE} 0x04
    Execute Command           sysbus WriteDoubleWord ${MESH_TX} 0x0104596C
    Execute Command           sysbus WriteDoubleWord ${CTRL} 0x03
    Execute Command           mach set "sentinel_gateway_2"
    ${gw_st}=                 Execute Command  sysbus ReadDoubleWord ${STATUS}
    Should Contain            ${gw_st}         0x0000000C
    ${rx_pkt}=                Execute Command  sysbus ReadDoubleWord ${MESH_RX}
    Should Contain            ${rx_pkt}        0x0104596C
