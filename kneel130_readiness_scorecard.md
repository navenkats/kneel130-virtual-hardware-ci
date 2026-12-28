# KNEEL-130 + SENTINEL-IK: Where We Are on the 5-Stage Chip Readiness Roadmap

Mapped honestly against the **"Can AI design a chip that's ready for the fab?"** pipeline and **ECD-001 Governance Checklist** (current status: **4/7 gates — NOT TAPE-OUT READY**).

## Executive Snapshot

| Stage | KNEEL-130 Status | Primary Owner | What Exists Right Now |
| :--- | :--- | :--- | :--- |
| **1. Describe** | **Done (~100%)** | **Human** | Full architecture, register map, 11 macros, `A-04` Opt B & `A-06` 2.50 V +/-5% baselines locked |
| **2. Layout** | **Partial (~50%, Macro #1 Verified; #2 Scaffolded)** | **Automated Loop** | **AON Run 11N** frozen (0.308 mm2); **Macro #1 (`kneel130_spi_optsync`)** hardened (0.0782 mm2, `DRC=PASS`, `Strict LVS=PASS`); **Macro #2 (`kneel130_dco_ind_2n0`)** parametric KLayout generator scaffolded |
| **3. Simulate** | **Split (~75% FW+RTL / ~45% Analog)** | **Automated Loop** | Cortex-M33 + 4-node Renode CI green; **G5/G6 v3 behavioral** `ngspice` green (22s); **`cocotb`** RTL green on Macro #1; PSP103 PEX & `OpenEMS`/`gds2palace` EM extraction pending |
| **4. Check rules** | **Partial (~65%, Macro #1 Clean)** | **Automated Loop + Foundry** | Macro #1 passed **maximal KLayout DRC (`--no_density`)** + **strict LVS (`--combine_devices`)** + 0 antenna / 0 PDN errors. Macro #2 CI DRC wired; full-chip `gdsfill` density (35-60%) & **G7** IHP HV sign-off pending |
| **5. Fab + test** | **Spec Ready (0% Silicon)** | **Human** | Pre-committed **`SC-01`-`SC-10`** & **`A-01`-`A-14`**; no fabricated SG13G2 silicon yet |

## Verified Macro #1 Metrics (`kneel130_spi_optsync`, Run #15 / `52274291914`)
- **Verification:** `cocotb` **PASS** | `DRC (maximal, no_density)` **PASS** | `Strict LVS` **PASS** (`0` Netgen diffs, `0` illegal overlaps).
- **Area & Cells:** Die `270.4 x 289.1 um` (`0.0782 mm2`), core `0.0665 mm2`, stdcell `0.0377 mm2` (`56.65%` util; `2,335` stdcells + `3,308` fill = `5,643`).
- **Timing (50 MHz SDC):** Setup worst `+11.61 ns` (`nom_slow_1p08V_125C`, ~119 MHz Fmax), Hold worst `+0.0918 ns`, `WNS=0`, `TNS=0`.
- **Power (50 MHz, 1.2 V):** Total `1.340 mW`, leakage **`2.13 uW`** (~1.77 uA — must stay on power-gated `1.2 V` core rail, NOT inside `101.4 nA` `AON Run 11N`).
- **Physical & IR:** `74,572 um` wirelength, `14,321` single-cut vias, `0` antenna, `0` PDN errors, `0.914 mV` `VPWR` IR drop, `0.657 mV` `VGND` bounce.
- **Open Optimization Notes (non-blocking):** `25` max-fanout viols (vs strict `set_max_fanout 12`), `480` hold buffers (`760` repair buffers = `26.2%` stdcell area), `3` lint warns.

## Verified Milestone Log
- **Run #15 (`52274291914`, commit `577a29f`, `11m 2s`):** `detect-inputs` PASS (3s), `G5/G6 v3` PASS (22s), `Option 1 Macro` PASS (10m 43s).
- **Next:** Commit hardened Macro #1 GDS/SPICE, add `.gitignore`, run Stage 4 on real Macro #1 GDSII + DRC-check Macro #2 (`kneel130_dco_ind_2n0`), then run `OpenEMS`/`gds2palace` EM extraction (`A-08`).

## Track A (A-08: OPEN) & Macro #3 Prep
- Macro #2 EM pipeline staged under \silicon/macros/kneel130_dco_ind_2n0/em/\ + \.github/workflows/kneel130_macro2_em_a08.yml\ (Palace FEM primary + openEMS cross-check, 0.05-35 GHz, snp2le + ngspice, MIM & DCO re-sim).
- Macro #3 \kneel130_rf_ldo_1v2\ PSP103/OSDI infrastructure scaffolded (UNFROZEN sizing/devices; V_BAT 1.98 V vs LV 1.2 V stress flagged).
- **Governance:** A-08 stays OPEN until EM evidence review; zero tape-out authorization or silicon claims.
