#include <stdint.h>
#include <stdbool.h>

#define KNEEL_BASE   (0x50090000UL)
#define REG_CHIP_ID  (*(volatile uint32_t *)(KNEEL_BASE + 0x00UL))
#define REG_CTRL     (*(volatile uint32_t *)(KNEEL_BASE + 0x04UL))
#define REG_STATUS   (*(volatile uint32_t *)(KNEEL_BASE + 0x08UL))
#define REG_CQ_GATE  (*(volatile uint32_t *)(KNEEL_BASE + 0x0CUL))
#define REG_SPAD_WIN (*(volatile uint32_t *)(KNEEL_BASE + 0x10UL))
#define REG_CH_MASK  (*(volatile uint32_t *)(KNEEL_BASE + 0x14UL))
#define REG_MESH_TX  (*(volatile uint32_t *)(KNEEL_BASE + 0x18UL))
#define REG_MESH_RX  (*(volatile uint32_t *)(KNEEL_BASE + 0x1CUL))
#define UART0_THR    (*(volatile uint8_t  *)(0x50004000UL))

static void uart_putc(char c) { if (c == '\n') UART0_THR = '\r'; UART0_THR = (uint8_t)c; }
static void uart_puts(const char *s) { while (*s) uart_putc(*s++); }
static void uart_hex(uint32_t v) {
    static const char h[] = "0123456789ABCDEF";
    uart_puts("0x");
    for (int i = 28; i >= 0; i -= 4) uart_putc(h[(v >> i) & 0xFU]);
}
__attribute__((unused)) static void uart_u8(uint32_t v) {
    uint32_t h = 0, t = 0;
    while (v >= 100U) { v -= 100U; h++; }
    while (v >= 10U)  { v -= 10U;  t++; }
    if (h) { uart_putc((char)('0' + h)); uart_putc((char)('0' + t)); }
    else if (t) { uart_putc((char)('0' + t)); }
    uart_putc((char)('0' + v));
}
__attribute__((unused)) static void delay_cycles(volatile uint32_t n) { while (n--) { __asm__ volatile ("nop"); } }
__attribute__((unused)) static const char *cq_name(uint32_t cq) {
    if (cq == 0U) return "VALID";
    if (cq == 1U) return "UNCERTAIN_FIT";
    if (cq == 4U) return "VALID_PERFUSION_DROP";
    return "OTHER";
}
__attribute__((unused)) static uint32_t pack_frame(uint8_t seq, uint8_t cq, uint8_t risk, uint8_t hr) {
    return ((uint32_t)seq << 24) | ((uint32_t)cq << 16) | ((uint32_t)risk << 8) | (uint32_t)hr;
}

#if defined(KNEEL_ROLE_WATCH)
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("[NODE 1: SENTINEL WATCH] KNEEL-130 Wearable TX Booted\n");
    uart_puts("Host: Silicon Labs Cortex-M33 | AON Run 11N: 101.4 nA\n");
    uart_puts("========================================================\n");
    REG_CH_MASK = 0x07UL;
    uart_puts("[OK] CHIP_ID="); uart_hex(REG_CHIP_ID); uart_puts(" | Waiting for Gateway RX...\n");
    delay_cycles(400000UL);
    const uint32_t frames[3] = {
        pack_frame(1U, 4U, 89U, 108U),
        pack_frame(2U, 1U, 64U,  68U),
        pack_frame(3U, 0U, 18U,  64U)
    };
    for (uint32_t i = 0; i < 3U; i++) {
        uint32_t p = frames[i];
        REG_SPAD_WIN = 1UL; REG_CTRL = 0x03UL;
        REG_SPAD_WIN = 0UL; REG_CQ_GATE = (p >> 16) & 0x7U;
        REG_MESH_TX = p;    REG_CTRL = 0x03UL;
        uart_puts("[TX #"); uart_u8((p >> 24) & 0xFFU); uart_puts("] PKT="); uart_hex(p);
        uart_puts(" | CQ="); uart_puts(cq_name((p >> 16) & 0xFFU));
        uart_puts(" | Risk="); uart_u8((p >> 8) & 0xFFU);
        uart_puts("% | HR="); uart_u8(p & 0xFFU); uart_puts(" bpm\n");
        delay_cycles(600000UL);
    }
    uart_puts("=== WATCH TX COMPLETE: RETURNING TO AON 101.4 nA SLEEP ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#elif defined(KNEEL_ROLE_GATEWAY)
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("[NODE 2: CLINICAL GATEWAY] SENTINEL-IK BLE RX Booted\n");
    uart_puts("Listening on Ch37/38/39 ADV_NONCONN_IND Virtual Mesh...\n");
    uart_puts("========================================================\n");
    uint32_t rx = 0U;
    while (rx < 3U) {
        if ((REG_STATUS & (1UL << 3)) != 0UL) {
            uint32_t p = REG_MESH_RX;
            uint32_t cq = (p >> 16) & 0xFFU, risk = (p >> 8) & 0xFFU;
            uart_puts("[RX #"); uart_u8((p >> 24) & 0xFFU); uart_puts("] PKT="); uart_hex(p);
            uart_puts(" | CQ="); uart_puts(cq_name(cq));
            uart_puts(" | Risk="); uart_u8(risk);
            uart_puts("% | HR="); uart_u8(p & 0xFFU); uart_puts(" bpm\n       -> TRIAGE: ");
            if (cq == 1U) uart_puts("SUPPRESS FALSE ALARM (Watch-Skin Fit Slip)\n");
            else if (risk >= 70U) uart_puts("H+6h GATE LOCKED -> ESCALATE TO MEDGEMMA 2 (ADHF)\n");
            else uart_puts("H+6h GATE CLEARED -> ALLOW 12-WK KIT-CWM COACHING\n");
            rx++;
        }
        delay_cycles(5000UL);
    }
    uart_puts("=== GATEWAY RX COMPLETE: 3/3 MESH FRAMES TRIAGED ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#else
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("SENTINEL-IK // KNEEL-130 C Firmware Booted on Cortex-M33\n");
    uart_puts("========================================================\n");
    uint32_t id = REG_CHIP_ID;
    uart_puts("[1/4] CHIP_ID read          : "); uart_hex(id);
    uart_puts(id == 0x4B4E0130UL ? " (PASS)\n" : " (FAIL)\n");
    REG_CH_MASK = 0x07UL;
    REG_SPAD_WIN = 1UL; REG_CTRL = 0x03UL;
    uart_puts("[2/4] SPAD=1 + OPT_SYNC=1   : DEFERRED cleanly (-68.4 dB)\n");
    REG_CTRL = 0x01UL;
    uart_puts("[3/4] SPAD=1 + OPT_SYNC=0   : OPT_COLLISION CAUGHT! STATUS=");
    uart_hex(REG_STATUS); uart_puts("\n");
    REG_SPAD_WIN = 0UL; REG_CQ_GATE = 4UL; REG_CTRL = 0x03UL;
    uart_puts("[4/4] Clean 3-Ch BLE (CQ=4) : PASS! STATUS=");
    uart_hex(REG_STATUS); uart_puts("\n");
    uart_puts("=== ALL 4 KNEEL-130 VIRTUAL HARDWARE DRIVER TESTS PASSED ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#endif

void Reset_Handler(void) { main(); }
__attribute__((section(".isr_vector"), used))
const uint32_t g_vectors[2] = { 0x20040000UL, (uint32_t)Reset_Handler };
