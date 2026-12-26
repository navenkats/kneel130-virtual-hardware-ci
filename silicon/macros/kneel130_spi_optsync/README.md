# KNEEL-130 Digital Macro #1: kneel130_spi_optsync (1.2 V LV, IHP SG13G2)
Register/coexistence wrapper (0x00-0x28) strictly inside the 1.2 V thin-oxide LV domain.
- RTL: rtl/kneel130_spi_optsync.v | SDC: constraints/kneel130_spi_optsync.sdc
- Hardening: librelane/config.yaml (LibreLane v3 Classic, ihp-sg13g2, sg13g2_stdcell)
- Testbench: tb/test_kneel130_spi_optsync.py + tb/Makefile (cocotb + iverilog)
