# KNEEL-130 + SENTINEL-IK: Assumption Audit & Stage 5 Silicon Correlation Matrix

**Document ID:** `ECD-001-AC-01` • **Process:** IHP SG13G2 ($130\ \text{nm}$, $1.60 \times 1.60\ \text{mm}$ die) + Silicon Labs Series 2/3 Host

## 1. Three Discrepancies Flagged Pre-Tape-Out
1. **Sleep Budget Scope Mismatch (`A-04`):** `AON RUN 11N` lists $101.4\ \text{nA}$ @ $37^\circ\text{C}$ ($18.0\ \text{nA}$ typ / $79.6\ \text{nA}$ fast @ $60^\circ\text{C}$), plus `32k RTC` ($48\ \text{nA}$) and `Trim NVM` ($12\ \text{nA}$). At `FF 60°C`, $79.6+48+12 = 139.6\ \text{nA}$ ($+37.7\%$). Confirm combined vs. AON-only scope.
2. **`PA LDO 1.8V` Input Rail & `G7` HV Boundary (`A-06`):** Requires upstream supply $\ge 2.0\ \text{V}$ and IHP Foundry `HV@1.2V` ESD/oxide review.
3. **Open-PDK Caveats (`A-11`, `A-12`):** Track `IHP-Open-PDK#1130` (IO diode strict-deep LVS) and `IHP-Open-PDK#683` (`metal1_pin_offgrid`) explicitly—no silent waivers.

## 2. Intent & Safety Contract
| Priority | Requirement | Non-Negotiable Safety Rule | Negotiable Trade-Off |
| :--- | :--- | :--- | :--- |
| **P0 — Optical** | `OPT_SYNC` coexistence | Radio TX **must** defer while `SPAD_WIN = 1` | Beacon latency during long burst |
| **P0 — Clinical** | Contact-Q truth | Compromised contact + perfusion drop emits `UNAVAILABLE` | COTS (`6.1%` FA) vs Si-NM (`3.4%`, $+4.9\ \text{mW}$) |
| **P1 — Power/Area** | Compact die / battery | No brownout latch-up below $1.55\ \text{V}$ | $0.55\ \text{mm}^2$ compaction vs isolation margin |
| **P2 — AI Gate** | Clinician-in-the-loop | Never auto-prescribe or clear risk $\ge 70\%$ | Local CPU vs Colab T4 |

## 3. Assumption Audit Register (`A-01`–`A-14`)
| ID | Assumption | Source | Trust | Key Blind Spot | Automated Gate | Stage 5 Proof |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **A-01** | Register map (`0x00`–`0x28`), dedup, `TTL=1` block | Renode + Run #2 (`59 s`) | **HIGH** *(logic)* | No SPI timing/CDC | `cocotb` + GLS | `SC-08` |
| **A-02** | `KNEEL_AIR_G0..G3` hop isolation | Env-var air bridge | **LOW** *(RF)* | No fading/body loss/Wi-Fi | Link-budget script | `SC-09` |
| **A-03** | `OPT_SYNC` $-68.4\ \text{dB}$ SPAD isolation | Behavioral log | **LOW** *(physics)* | Substrate/GND bounce/scatter | OpenEMS/Palace + PEX | `SC-06` |
| **A-04** | Sleep $101.4\ \text{nA}$ @ $37^\circ\text{C}$ (`FF 60°C` sum $139.6\ \text{nA}$) | AON note + G5 | **AMBIGUOUS** | Combined vs AON-only | G5 PSP103 corners | `SC-01` |
| **A-05** | `RF LDO 1.2V` droop $<50\ \text{mV}$, PSRR $>55\ \text{dB}$ | `G6` behavioral | **LOW** *(behav.)* | Phase margin/ESL/ESR | G6 PSP103 + AC/MC | `SC-02` |
| **A-06** | `PA LDO 1.8V` from $\ge2.0\ \text{V}$ rail | `G6` (`2.5 V` assumed) | **AMBIGUOUS** | Upstream rail & HV stress | G6 + **G7** HV@1.2V | `SC-03` |
| **A-07** | `32M XO` neg-$R>5\times$ESR, $<650\ \mu\text{s}$ | Spec note | **LOW** | Cold `-10°C`/`1.08V` stall | PSS/tran startup | `SC-07` |
| **A-08** | `2.4G LC-DCO` TopMetal2 (3 um) 2.0 nH inductor Q > 14 hits Ch37/38/39 | Track A EM suite staged (`kneel130_macro2_em_a08.yml`); `R_sh` placeholder **`7.5 mOhm/sq`** flagged vs **`11 mOhm/sq`** PDK typical (~1.25 vs ~1.83 ohm DC pre-skin) | **LOW - OPEN** *(Awaiting EM Run Review)* | Dummy fill, substrate eddy currents, skin effect, and bondpad parasitics degrade Q and shift SRF | `gds2palace`/Palace + `openEMS` (0.05-35 GHz), `snp2le` + `ngspice`, MIM bank & DCO re-sim | `SC-04` (VNA / spectrum analyzer phase noise & tuning) |
| **A-09** | `Class-D/E PA` $0\ \text{dBm}$, $\le30\ \mu\text{J}$/burst | Target | **LOW** | Balun mismatch/wrist pull | HB + EM balun | `SC-05` |
| **A-10** | Open-PDK SG13G2 matches wafer | PSP103 `.osdi` | **MEDIUM** | Narrower validation vs fab | Dual-corner + MC | `SC-01`–`SC-05` |
| **A-11** | Zero KLayout DRC = manufacturable | `run_drc.py` | **MEDIUM** | `gdsfill` 35–60% / `#683` | `run_drc.py` + Magic | Foundry DRC |
| **A-12** | KLayout LVS = schematic match | `run_lvs.py` | **MEDIUM** | `#1130` IO diode mismatch | KLayout + Netgen | `SC-08` |
| **A-13** | Contact-Q generalizes to elderly | Synthetic sliders | **LOW** *(clinical)* | Laxity/pigment/tremor/sweat | HIL dataset replay | Phantom + IRB |
| **A-14** | `G5`/`G6` harness proves silicon | `BEHAVIORAL_PRECHECK` | **LOW** *(macro)* | Macro sources != transistors | `silicon/netlists/*.spice` | `SC-01`–`SC-03` |

## 4. Stage 5 Silicon-vs-Simulation Correlation Matrix (`SC-01`–`SC-10`)
| Test ID | Parameter | Predicted (Sim) | Pass Band | Allowed $\Delta$ | Lab Instrument | Action if Out-of-Band |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **SC-01** | Total sleep (`AON+RTC+NVM`) | $78/101.4/139.6\ \text{nA}$ | $\le101.4\ \text{nA}$ @ $37^\circ\text{C}$ | $\pm25\%$ | SMU + dark probe (`-10..60°C`) | Audit `A-04`; adjust beacon |
| **SC-02** | `RF LDO 1.2V` droop/PSRR | $<50\ \text{mV}$; $>55\ \text{dB}$ | $<50\ \text{mV}$; $\ge50\ \text{dB}$ | $\pm15\ \text{mV}/-5\ \text{dB}$ | 1 GHz scope + ripple inj. | Decap / `Trim NVM` |
| **SC-03** | `PA LDO 1.8V` UVLO/recov | Trips $<1.55\ \text{V}$; $1.80\pm0.06\ \text{V}$ | No latch-up | $\pm50\ \text{mV}$ | Supply ramp + scope | PMIC floor / retry timer |
| **SC-04** | `2.4G LC-DCO` freq & $Q$ | 2402/2426/2480 MHz | 3 ch locked (`0..60°C`) | $\pm3\%$ | Spec analyzer + BLE | Retune MIM / `Trim NVM` |
| **SC-05** | 3-Ch BLE energy & spurs | $0\ \text{dBm}$; $\le30\ \mu\text{J}$ | $\le30\ \mu\text{J}$; mask pass | $\pm20\%/\pm2\ \text{dB}$ | Shield box + PPK2/SMU | Ramp tune / PA respin |
| **SC-06** | Optical crosstalk | $-68.4\ \text{dB}$ target | $\ge60\ \text{dB}$ / $<1\%$ loss | Report dB | Dark box + SPAD host | `OPT_SYNC` lock + baffle |
| **SC-07** | `32M XO` startup/accuracy | $<650\ \mu\text{s}$; $\pm20\ \text{ppm}$ | $<1.0\ \text{ms}$ @ `-10°C` | $\pm30\%$ | Cold chamber + counter | Startup bias / XTAL ESR |
| **SC-08** | `EFR32xG24` SPI + `OPT_SYNC` | `0x4B4E0130`, 0 coll. | 100% / 10k bursts | Exact bit | `xg24_dk2601b` + LA | Patch FW + Renode model |
| **SC-09** | Multi-hop BLE PER | 100% logical | $\ge98\%$ @ 5 m | Body loss dB | 2 watch+1 relay+1 GW | TX power / retry / relay |
| **SC-10** | Contact-Q FA vs sens. | `6.1%/96%`; `3.4%/97%` | $\le8\%$ FA; $\ge95\%$ sens. | Report drift | Wrist phantom + human | Recalibrate / `cfg3` gate |

## 5. Human Sign-Off Gate
- [ ] Intent frozen (`A-04` sleep scope, `A-06` `PA LDO 1.8V` rail resolved).
- [ ] Stage 2–4 CI green on real `silicon/gds/*.gds` + `silicon/netlists/*.spice`.
- [ ] External Gate **G7** IHP Foundry `HV@1.2V` sign-off archived.
- [ ] `SC-01`–`SC-10` populated with measured silicon bench data.
