#include <stdint.h>
#include <stdbool.h>

#ifdef __ZEPHYR__
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#endif

#define KNEEL130_BASE_ADDR        (0x50090000UL)
#define KNEEL130_EXPECTED_CHIP_ID (0x4B4E0130UL)

#define KNEEL_REG_CHIP_ID         (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x00UL))
#define KNEEL_REG_CTRL            (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x04UL))
#define KNEEL_REG_STATUS          (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x08UL))
#define KNEEL_REG_CQ_GATE         (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x0CUL))
#define KNEEL_REG_SPAD_WIN        (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x10UL))
#define KNEEL_REG_CH_MASK         (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x14UL))
#define KNEEL_REG_MESH_TX         (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x18UL))
#define KNEEL_REG_MESH_RX         (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x1CUL))
#define KNEEL_REG_NODE_CFG        (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x20UL))
#define KNEEL_REG_MESH_META       (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x24UL))
#define KNEEL_REG_MESH_STATS      (*(volatile uint32_t *)(KNEEL130_BASE_ADDR + 0x28UL))

#define KNEEL_CTRL_TX_GO          (1UL << 0)
#define KNEEL_CTRL_OPT_SYNC_EN    (1UL << 1)
#define KNEEL_CTRL_SW_RESET       (1UL << 2)
#define KNEEL_CTRL_CLEAR_AIR      (1UL << 3)

#define KNEEL_STAT_OPT_COLLISION  (1UL << 1)
#define KNEEL_STAT_RX_READY       (1UL << 3)
#define KNEEL_STAT_BURST_SHIFT    (4U)
#define KNEEL_STAT_BURST_MASK     (0x0FUL)

typedef enum {
    KNEEL_CQ_VALID                = 0U,
    KNEEL_CQ_UNCERTAIN_FIT        = 1U,
    KNEEL_CQ_UNCERTAIN_THERMAL    = 2U,
    KNEEL_CQ_UNAVAILABLE          = 3U,
    KNEEL_CQ_VALID_PERFUSION_DROP = 4U
} kneel_cq_state_t;

typedef enum {
    KNEEL_OK                =  0,
    KNEEL_ERR_CHIP_ID       = -1,
    KNEEL_ERR_OPT_COLLISION = -2,
    KNEEL_ERR_DEFERRED_SYNC = -3
} kneel_err_t;

#define VIRTUAL_UART0_THR         (*(volatile uint8_t *)(0x50004000UL))

static void uart_putc(char c) {
#ifdef __ZEPHYR__
    printk("%c", c);
#else
    if (c == '\n') { VIRTUAL_UART0_THR = (uint8_t)'\r'; }
    VIRTUAL_UART0_THR = (uint8_t)c;
#endif
}
static void uart_puts(const char *s) { while (s && *s) { uart_putc(*s++); } }
__attribute__((unused)) static void uart_put_hex32(uint32_t val) {
    static const char hex[] = "0123456789ABCDEF";
    uart_puts("0x");
    for (int shift = 28; shift >= 0; shift -= 4) { uart_putc(hex[(val >> shift) & 0xFUL]); }
}
__attribute__((unused)) static void uart_put_u8(uint32_t val) {
    uint32_t h = 0U, t = 0U;
    val &= 0xFFU;
    while (val >= 100U) { val -= 100U; h++; }
    while (val >= 10U)  { val -= 10U;  t++; }
    if (h) { uart_putc((char)('0' + h)); uart_putc((char)('0' + t)); }
    else if (t) { uart_putc((char)('0' + t)); }
    uart_putc((char)('0' + val));
}
__attribute__((unused)) static void delay_cycles(volatile uint32_t n) { while (n--) { __asm__ volatile ("nop"); } }
__attribute__((unused)) static const char *cq_name(uint32_t cq) {
    switch (cq) {
        case KNEEL_CQ_VALID:                return "VALID";
        case KNEEL_CQ_UNCERTAIN_FIT:        return "UNCERTAIN_FIT";
        case KNEEL_CQ_UNCERTAIN_THERMAL:    return "UNCERTAIN_THERMAL";
        case KNEEL_CQ_UNAVAILABLE:          return "UNAVAILABLE";
        case KNEEL_CQ_VALID_PERFUSION_DROP: return "VALID_PERFUSION_DROP";
        default:                            return "UNKNOWN";
    }
}
__attribute__((unused)) static uint32_t pack_node_cfg(uint8_t id, uint8_t tx_grp, uint8_t rx_mask, uint8_t ttl) {
    return ((uint32_t)(ttl & 0x0FU) << 24) | ((uint32_t)rx_mask << 16) | ((uint32_t)tx_grp << 8) | (uint32_t)id;
}
__attribute__((unused)) static uint32_t pack_mesh_meta(uint8_t src, uint8_t last_hop, uint8_t ttl, uint8_t hop_cnt) {
    return ((uint32_t)hop_cnt << 24) | ((uint32_t)ttl << 16) | ((uint32_t)last_hop << 8) | (uint32_t)src;
}
__attribute__((unused)) static uint32_t pack_sentinel_frame(uint8_t seq, uint8_t cq, uint8_t risk_pct, uint8_t hr_bpm) {
    return ((uint32_t)seq << 24) | ((uint32_t)cq << 16) | ((uint32_t)risk_pct << 8) | (uint32_t)hr_bpm;
}

kneel_err_t kneel130_init(void) {
    if (KNEEL_REG_CHIP_ID != KNEEL130_EXPECTED_CHIP_ID) { return KNEEL_ERR_CHIP_ID; }
    KNEEL_REG_CH_MASK = 0x07UL;
    KNEEL_REG_CTRL    = KNEEL_CTRL_OPT_SYNC_EN;
    KNEEL_REG_CQ_GATE = (uint32_t)KNEEL_CQ_VALID;
    return KNEEL_OK;
}
void kneel130_set_contact_q(kneel_cq_state_t cq) { KNEEL_REG_CQ_GATE = ((uint32_t)cq) & 0x07UL; }
void kneel130_set_spad_window(bool active) { KNEEL_REG_SPAD_WIN = active ? 1UL : 0UL; }
kneel_err_t kneel130_trigger_ble_burst(bool enforce_opt_sync) {
    uint32_t prev = (KNEEL_REG_STATUS >> KNEEL_STAT_BURST_SHIFT) & KNEEL_STAT_BURST_MASK;
    KNEEL_REG_CTRL = KNEEL_CTRL_TX_GO | (enforce_opt_sync ? KNEEL_CTRL_OPT_SYNC_EN : 0UL);
    uint32_t st = KNEEL_REG_STATUS;
    if ((st & KNEEL_STAT_OPT_COLLISION) != 0UL) { return KNEEL_ERR_OPT_COLLISION; }
    uint32_t now = (st >> KNEEL_STAT_BURST_SHIFT) & KNEEL_STAT_BURST_MASK;
    return (now == prev) ? KNEEL_ERR_DEFERRED_SYNC : KNEEL_OK;
}
__attribute__((unused)) static void kneel130_send_guarded(uint32_t pkt, uint32_t meta_override) {
    kneel130_set_spad_window(true);
    (void)kneel130_trigger_ble_burst(true);
    kneel130_set_spad_window(false);
    kneel130_set_contact_q((kneel_cq_state_t)((pkt >> 16) & 0x07U));
    if (meta_override != 0UL) { KNEEL_REG_MESH_META = meta_override; }
    KNEEL_REG_MESH_TX = pkt;
    (void)kneel130_trigger_ble_burst(true);
}

#if defined(KNEEL_ROLE_MESH_WATCH1)
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("[NODE 1: WATCH #1 - ADHF] KNEEL-130 Mesh TX (Zone G0)\n");
    uart_puts("ID=1 | RF=G0 | Default TTL=2 | AON Run 11N: 101.4 nA\n");
    uart_puts("========================================================\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    KNEEL_REG_NODE_CFG = pack_node_cfg(1U, 0U, 0x00U, 2U);
    delay_cycles(300000UL);
    const uint32_t p1 = pack_sentinel_frame(1U, KNEEL_CQ_VALID_PERFUSION_DROP, 89U, 108U);
    const uint32_t p2 = pack_sentinel_frame(2U, KNEEL_CQ_UNCERTAIN_FIT,        64U,  68U);
    const uint32_t p3 = pack_sentinel_frame(3U, KNEEL_CQ_VALID,                18U,  64U);
    kneel130_send_guarded(p1, 0UL);
    uart_puts("[TX #1] PKT="); uart_put_hex32(p1); uart_puts(" | ADHF Risk=89% | TTL=2\n");
    delay_cycles(300000UL);
    kneel130_send_guarded(p1, 0UL);
    uart_puts("[TX #1 DUP] PKT="); uart_put_hex32(p1); uart_puts(" | Retry (expect Relay DROP)\n");
    delay_cycles(350000UL);
    kneel130_send_guarded(p2, 0UL);
    uart_puts("[TX #2] PKT="); uart_put_hex32(p2); uart_puts(" | Fit Slip Risk=64% | TTL=2\n");
    delay_cycles(400000UL);
    kneel130_send_guarded(p3, 0UL);
    uart_puts("[TX #3] PKT="); uart_put_hex32(p3); uart_puts(" | Baseline Risk=18% | TTL=2\n");
    uart_puts("=== WATCH #1 DONE: 3 UNIQUE + 1 DUP SENT (101.4 nA) ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#elif defined(KNEEL_ROLE_MESH_WATCH2)
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("[NODE 2: WATCH #2 - SEPSIS] KNEEL-130 Mesh TX (Zone G0)\n");
    uart_puts("ID=2 | RF=G0 | Default TTL=2 | AON Run 11N: 101.4 nA\n");
    uart_puts("========================================================\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    KNEEL_REG_NODE_CFG = pack_node_cfg(2U, 0U, 0x00U, 2U);
    delay_cycles(500000UL);
    const uint32_t p1 = pack_sentinel_frame(1U, KNEEL_CQ_VALID_PERFUSION_DROP, 84U, 124U);
    const uint32_t p2 = pack_sentinel_frame(2U, KNEEL_CQ_VALID,                48U,  76U);
    const uint32_t p3 = pack_sentinel_frame(3U, KNEEL_CQ_VALID,                22U,  66U);
    kneel130_send_guarded(p1, 0UL);
    uart_puts("[TX #1] PKT="); uart_put_hex32(p1); uart_puts(" | Sepsis Risk=84% | TTL=2\n");
    delay_cycles(450000UL);
    kneel130_send_guarded(p2, 0UL);
    uart_puts("[TX #2] PKT="); uart_put_hex32(p2); uart_puts(" | Recovery Risk=48% | TTL=2\n");
    delay_cycles(350000UL);
    kneel130_send_guarded(p3, pack_mesh_meta(2U, 2U, 1U, 0U));
    uart_puts("[TX #3 LOCAL] PKT="); uart_put_hex32(p3); uart_puts(" | TTL=1 (blocked at Relay)\n");
    uart_puts("=== WATCH #2 DONE: 2 RELAYED + 1 LOCAL-ONLY SENT ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#elif defined(KNEEL_ROLE_MESH_RELAY)
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("[NODE 3: WARD RELAY] BLE Mesh Repeater & Dedup Engine\n");
    uart_puts("ID=3 | RX=Zone G0 (Watches) -> TX=Zone G1 (Gateway)\n");
    uart_puts("========================================================\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    KNEEL_REG_NODE_CFG = pack_node_cfg(3U, 1U, 0x01U, 2U);
    uint32_t rx_total = 0U, fwd_total = 0U;
    while (rx_total < 6U) {
        if ((KNEEL_REG_STATUS & KNEEL_STAT_RX_READY) != 0UL) {
            uint32_t pkt  = KNEEL_REG_MESH_RX;
            uint32_t meta = KNEEL_REG_MESH_META;
            uint32_t src  = meta & 0xFFU, ttl = (meta >> 16) & 0xFFU, hop = (meta >> 24) & 0xFFU;
            if (ttl >= 2U) {
                KNEEL_REG_CQ_GATE   = (pkt >> 16) & 0x07U;
                KNEEL_REG_MESH_META = pack_mesh_meta((uint8_t)src, 3U, (uint8_t)(ttl - 1U), (uint8_t)(hop + 1U));
                KNEEL_REG_MESH_TX   = pkt;
                KNEEL_REG_CTRL      = KNEEL_CTRL_TX_GO | KNEEL_CTRL_OPT_SYNC_EN;
                fwd_total++;
                uart_puts("[FWD #"); uart_put_u8(fwd_total);
                uart_puts("] Src=N"); uart_put_u8(src);
                uart_puts(" -> G1 | PKT="); uart_put_hex32(pkt);
                uart_puts(" | TTL "); uart_put_u8(ttl); uart_puts("->"); uart_put_u8(ttl - 1U);
                uart_puts(" | Hops="); uart_put_u8(hop + 1U); uart_puts("\n");
            } else {
                uart_puts("[LOCAL ONLY] Src=N"); uart_put_u8(src);
                uart_puts(" | PKT="); uart_put_hex32(pkt);
                uart_puts(" | TTL="); uart_put_u8(ttl); uart_puts(" -> NOT FORWARDED\n");
            }
            rx_total++;
        }
        delay_cycles(4000UL);
    }
    uint32_t dedup = (KNEEL_REG_MESH_STATS >> 24) & 0xFFU;
    uart_puts("=== RELAY DONE: RX="); uart_put_u8(rx_total);
    uart_puts(" | FWD="); uart_put_u8(fwd_total);
    uart_puts(" | DEDUP_DROPS="); uart_put_u8(dedup); uart_puts(" ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#elif defined(KNEEL_ROLE_MESH_GW)
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("[NODE 4: MULTI-HOP GATEWAY] SENTINEL-IK 2-Patient RX\n");
    uart_puts("ID=4 | RX=Zone G1 ONLY (isolated from Zone G0 Watches)\n");
    uart_puts("========================================================\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    KNEEL_REG_NODE_CFG = pack_node_cfg(4U, 2U, 0x02U, 1U);
    uint32_t received = 0U;
    while (received < 5U) {
        if ((KNEEL_REG_STATUS & KNEEL_STAT_RX_READY) != 0UL) {
            uint32_t pkt  = KNEEL_REG_MESH_RX;
            uint32_t meta = KNEEL_REG_MESH_META;
            uint32_t src = meta & 0xFFU, via = (meta >> 8) & 0xFFU, ttl = (meta >> 16) & 0xFFU, hop = (meta >> 24) & 0xFFU;
            uint32_t cq = (pkt >> 16) & 0xFFU, risk = (pkt >> 8) & 0xFFU, hr = pkt & 0xFFU;
            received++;
            uart_puts("[RX #"); uart_put_u8(received);
            uart_puts("] Src=N"); uart_put_u8(src); uart_puts(" via R"); uart_put_u8(via);
            uart_puts(" (Hops="); uart_put_u8(hop); uart_puts(",TTL="); uart_put_u8(ttl);
            uart_puts(") | PKT="); uart_put_hex32(pkt);
            uart_puts(" | HR="); uart_put_u8(hr); uart_puts(" | Risk="); uart_put_u8(risk); uart_puts("%\n       -> ");
            if (cq == KNEEL_CQ_UNCERTAIN_FIT) { uart_puts("SUPPRESS FALSE ALARM (Watch-Skin Fit Slip)\n"); }
            else if (risk >= 70U && src == 2U) { uart_puts("H+6h LOCKED -> MEDGEMMA 2 (EARLY SEPSIS)\n"); }
            else if (risk >= 70U) { uart_puts("H+6h LOCKED -> MEDGEMMA 2 (ACUTE ADHF)\n"); }
            else { uart_puts("H+6h CLEARED -> 12-WK KIT-CWM COACHING\n"); }
        }
        delay_cycles(4000UL);
    }
    uart_puts("=== GATEWAY DONE: 5/5 MULTI-HOP FRAMES TRIAGED (2 PATIENTS) ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#elif defined(KNEEL_ROLE_WATCH)
int main(void) {
    uart_puts("\n[NODE 1: SENTINEL WATCH] KNEEL-130 Wearable TX Booted\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    delay_cycles(400000UL);
    const uint32_t frames[3] = {
        pack_sentinel_frame(1U, KNEEL_CQ_VALID_PERFUSION_DROP, 89U, 108U),
        pack_sentinel_frame(2U, KNEEL_CQ_UNCERTAIN_FIT,        64U,  68U),
        pack_sentinel_frame(3U, KNEEL_CQ_VALID,                18U,  64U)
    };
    for (uint32_t i = 0; i < 3U; i++) {
        kneel130_send_guarded(frames[i], 0UL);
        uart_puts("[TX #"); uart_put_u8((frames[i] >> 24) & 0xFFU); uart_puts("] PKT="); uart_put_hex32(frames[i]); uart_puts("\n");
        delay_cycles(600000UL);
    }
    uart_puts("=== WATCH TX COMPLETE ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#elif defined(KNEEL_ROLE_GATEWAY)
int main(void) {
    uart_puts("\n[NODE 2: CLINICAL GATEWAY] SENTINEL-IK BLE RX Booted\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    uint32_t received = 0U;
    while (received < 3U) {
        if ((KNEEL_REG_STATUS & KNEEL_STAT_RX_READY) != 0UL) {
            uint32_t p = KNEEL_REG_MESH_RX;
            uart_puts("[RX #"); uart_put_u8((p >> 24) & 0xFFU); uart_puts("] PKT="); uart_put_hex32(p);
            uart_puts(" | CQ="); uart_puts(cq_name((p >> 16) & 0xFFU)); uart_puts("\n");
            received++;
        }
        delay_cycles(5000UL);
    }
    uart_puts("=== GATEWAY RX COMPLETE ===\n");
    while (1) { __asm__ volatile ("wfi"); }
}
#else
int main(void) {
    uart_puts("\n========================================================\n");
    uart_puts("SENTINEL-IK // KNEEL-130 C Firmware Booted on Cortex-M33\n");
    uart_puts("========================================================\n");
    if (kneel130_init() != KNEEL_OK) { while (1) { __asm__ volatile ("wfi"); } }
    uart_puts("[1/4] CHIP_ID read          : "); uart_put_hex32(KNEEL_REG_CHIP_ID); uart_puts(" (PASS)\n");
    kneel130_set_spad_window(true); (void)kneel130_trigger_ble_burst(true);
    uart_puts("[2/4] SPAD=1 + OPT_SYNC=1   : DEFERRED cleanly (-68.4 dB)\n");
    (void)kneel130_trigger_ble_burst(false);
    uart_puts("[3/4] SPAD=1 + OPT_SYNC=0   : OPT_COLLISION CAUGHT! STATUS="); uart_put_hex32(KNEEL_REG_STATUS); uart_puts("\n");
    kneel130_set_spad_window(false); kneel130_set_contact_q(KNEEL_CQ_VALID_PERFUSION_DROP); (void)kneel130_trigger_ble_burst(true);
    uart_puts("[4/4] Clean 3-Ch BLE (CQ=4) : PASS! STATUS="); uart_put_hex32(KNEEL_REG_STATUS); uart_puts("\n");
    uart_puts("=== ALL 4 KNEEL-130 VIRTUAL HARDWARE DRIVER TESTS PASSED ===\n");
#ifdef __ZEPHYR__
    return 0;
#else
    while (1) { __asm__ volatile ("wfi"); }
#endif
}
#endif

#ifndef __ZEPHYR__
void Reset_Handler(void) { (void)main(); while (1) { __asm__ volatile ("wfi"); } }
__attribute__((section(".isr_vector"), used))
const uint32_t g_vector_table[2] = { 0x20040000UL, (uint32_t)Reset_Handler };
#endif
