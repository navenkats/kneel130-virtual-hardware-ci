SIM ?= icarus
TOPLEVEL_LANG ?= verilog
VERILOG_SOURCES += $(CURDIR)/../rtl/kneel130_spi_optsync.v
TOPLEVEL = kneel130_spi_optsync
MODULE = test_kneel130_spi_optsync
COCOTB_TEST_MODULES = test_kneel130_spi_optsync
include $(shell cocotb-config --makefiles)/Makefile.sim
