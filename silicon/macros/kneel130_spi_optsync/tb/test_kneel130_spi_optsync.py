from __future__ import annotations
import inspect
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

CLK_NS, SPI_HALF_CLKS = 31.25, 8
ADDR_CHIP_ID, ADDR_CTRL, ADDR_STATUS, ADDR_CQ_GATE = 0x00, 0x04, 0x08, 0x0C
ADDR_SPAD_WIN, ADDR_CH_MASK, ADDR_MESH_TX, ADDR_MESH_RX = 0x10, 0x14, 0x18, 0x1C
ADDR_NODE_CFG, ADDR_MESH_META, ADDR_MESH_STATS = 0x20, 0x24, 0x28
_CLK_KEY = "unit" if "unit" in inspect.signature(Clock).parameters else "units"

async def _wait(dut, n: int) -> None:
    for _ in range(n): await RisingEdge(dut.clk)

async def _spi_xfer(dut, rw: int, addr: int, data: int = 0) -> tuple[int, bool, bool]:
    frame = ((rw & 1) << 39) | ((addr & 0x7F) << 32) | (data & 0xFFFFFFFF)
    rd, txp, pa = 0, False, False
    async def _samp(c: int) -> None:
        nonlocal txp, pa
        for _ in range(c):
            await RisingEdge(dut.clk)
            if int(dut.tx_go_pulse_o.value): txp = True
            if int(dut.pa_en_lv_o.value): pa = True
    dut.spi_cs_n.value = 0; dut.spi_sclk.value = 0; await _samp(SPI_HALF_CLKS)
    for i in range(39, -1, -1):
        dut.spi_mosi.value = (frame >> i) & 1; await _samp(SPI_HALF_CLKS)
        dut.spi_sclk.value = 1
        if i < 32: rd = (rd << 1) | int(dut.spi_miso.value)
        await _samp(SPI_HALF_CLKS); dut.spi_sclk.value = 0
    await _samp(SPI_HALF_CLKS); dut.spi_cs_n.value = 1; dut.spi_mosi.value = 0; await _samp(SPI_HALF_CLKS)
    return rd, txp, pa

async def spi_wr(dut, addr: int, data: int) -> tuple[bool, bool]:
    _, txp, pa = await _spi_xfer(dut, 1, addr, data); return txp, pa

async def spi_rd(dut, addr: int) -> int:
    v, _, _ = await _spi_xfer(dut, 0, addr, 0); return v

async def _init(dut) -> None:
    cocotb.start_soon(Clock(dut.clk, CLK_NS, **{_CLK_KEY: "ns"}).start())
    dut.rst_n.value = 0; dut.spi_cs_n.value = 1; dut.spi_sclk.value = 0; dut.spi_mosi.value = 0
    dut.spad_win_i.value = 0; dut.uvlo_i.value = 0; dut.rx_push_i.value = 0; dut.rx_data_i.value = 0; dut.rx_meta_i.value = 0
    await _wait(dut, 6); dut.rst_n.value = 1; await _wait(dut, 6)

@cocotb.test()
async def test_chip_id_and_optsync_safety(dut) -> None:
    await _init(dut)
    assert await spi_rd(dut, ADDR_CHIP_ID) == 0x4B4E0130
    assert int(dut.opt_sync_en_o.value) == 1 and int(dut.rf_allow_o.value) == 1
    assert await spi_rd(dut, ADDR_CH_MASK) == 0x7
    await spi_wr(dut, ADDR_SPAD_WIN, 0x01); assert int(dut.rf_allow_o.value) == 0
    txp, pa = await spi_wr(dut, ADDR_CTRL, 0x03); assert not txp and not pa
    assert await spi_rd(dut, ADDR_STATUS) == 0x00000004
    txp, pa = await spi_wr(dut, ADDR_CTRL, 0x01); assert not txp and not pa
    assert (await spi_rd(dut, ADDR_STATUS) & 0x02) == 0x02 and int(dut.irq_o.value) == 1
    await spi_wr(dut, ADDR_SPAD_WIN, 0x00); await spi_wr(dut, ADDR_CTRL, 0x02)
    dut.spad_win_i.value = 1; await _wait(dut, 4); assert int(dut.rf_allow_o.value) == 0
    dut.spad_win_i.value = 0; await _wait(dut, 4); assert int(dut.rf_allow_o.value) == 1
    dut.uvlo_i.value = 1; await _wait(dut, 4)
    txp, pa = await spi_wr(dut, ADDR_CTRL, 0x03); assert not txp and not pa
    dut.uvlo_i.value = 0; await _wait(dut, 4)
    await spi_wr(dut, ADDR_CQ_GATE, 0x04); assert int(dut.cq_gate_o.value) == 4
    await spi_wr(dut, ADDR_MESH_TX, 0x0104596C)
    txp, pa = await spi_wr(dut, ADDR_CTRL, 0x03); assert txp and pa
    assert await spi_rd(dut, ADDR_STATUS) == 0x00000014

@cocotb.test()
async def test_mesh_rx_dedup_clear_and_sw_reset(dut) -> None:
    await _init(dut)
    await spi_wr(dut, ADDR_NODE_CFG, 0x02010103)
    assert await spi_rd(dut, ADDR_NODE_CFG) == 0x02010103
    dut.rx_push_i.value = 1; dut.rx_data_i.value = 0x0104596C; dut.rx_meta_i.value = 0x01010301
    await _wait(dut, 1); dut.rx_push_i.value = 0; await _wait(dut, 2); assert int(dut.irq_o.value) == 1
    dut.rx_push_i.value = 1; await _wait(dut, 1); dut.rx_push_i.value = 0; await _wait(dut, 2)
    assert await spi_rd(dut, ADDR_MESH_RX) == 0x0104596C
    assert await spi_rd(dut, ADDR_MESH_META) == 0x01010301 and int(dut.irq_o.value) == 0
    await spi_wr(dut, ADDR_MESH_META, 0x01010301); await spi_wr(dut, ADDR_MESH_TX, 0x0104596C)
    txp, _ = await spi_wr(dut, ADDR_CTRL, 0x03); assert txp
    assert await spi_rd(dut, ADDR_MESH_STATS) == 0x01010101
    await spi_wr(dut, ADDR_CTRL, 0x04)
    assert await spi_rd(dut, ADDR_NODE_CFG) == 0x02010001
    assert await spi_rd(dut, ADDR_MESH_STATS) == 0x00000000
    assert await spi_rd(dut, ADDR_STATUS) == 0x00000004
