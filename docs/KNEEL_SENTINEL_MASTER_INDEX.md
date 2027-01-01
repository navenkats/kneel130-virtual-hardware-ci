# KNEEL-130 & SENTINEL-IK — Master Repository Index

> **Last Verified Sync:** Friday, January 1, 2027 (IST)
> **Overall Chip Governance (`ECD-001`):** **NOT TAPE-OUT READY**
> **Active RF Assumption (`A-08`):** **`OPEN`** — Provisional `palace:L2_tight` reference only; `cap_cmim` NOT frozen; zero fabricated silicon performance claims.
> **Single Source of Truth:** `https://github.com/navenkats/kneel130-virtual-hardware-ci`
> **Local Workspace:** `C:\Users\Dell\Downloads\kneel130_renode_ws`
> **Recommended Google Drive Mirror:** `My Drive/KNEEL_SENTINEL_REPO/` (binary archives, EM `.s3p`/`.png`, Colab notebooks, PDFs, exported HTML snapshots)

---

## 1. Repository Architecture (Avoid Split-Brain)

| Layer | Canonical Location | What Lives Here | Why |
| :--- | :--- | :--- | :--- |
| **Versioned Code & CI** | GitHub: `navenkats/kneel130-virtual-hardware-ci` | `silicon/`, `scripts/`, `.github/workflows/`, `docs/`, `kneel130_readiness_scorecard.md`, `kneel130_assumption_correlation_matrix.md`, synced `dashboard/autonomous_physiological_crawler_simulation.html` | Immutable commit history, automated DRC/LVS/ngspice/Renode/EM CI, small diffs |
| **Large Artifacts & Notebooks** | Google Drive: `KNEEL_SENTINEL_REPO/` | `em_archive_r3`..`em_archive_r12` (`.s3p`, `.s2p`, `.spice`, `.png`), `SENTINEL_MedGemma2_T4.ipynb`, emails/PDFs, dated `.zip` snapshots, `manifest_sha256.csv` | Avoids bloating Git history with large solver waveforms and raw zips |
| **Interactive Visualizer** | `dashboard/autonomous_physiological_crawler_simulation.html` | 5-organ CKM crawler, MedGemma 2 sandbox, EchoMesh, Contact-Q, KNEEL-130 floorplan & modal inspector, Renode VH | Keeps floorplan visuals tied to verified CI run IDs |
| **Ephemeral Scratch** | `%TEMP%\k130_*` *(never canonical)* | Temporary artifact unpacks and diagnostic dumps | Safe to delete after archiving summaries |

---

## 2. KNEEL-130 (IHP SG13G2) — Verified CI Run Ledger

| Run / Artifact | Workflow / Commit | Status | Key Verified Facts & Metrics |
| :--- | :--- | :--- | :--- |
| **Macro #2 Gen + DRC** (`52278644174`) | `kneel130_silicon_ci.yml` | **PASS** | `kneel130_dco_ind_2n0.gds` (`maximal`, `--no_density`); 2-turn `TopMetal2` octagon (266/218 µm, 10 µm trace, 4 µm space, 32×`TopVia2`, 296×296 µm keep-out). Wheeler pre-EM estimate: $L = 2.024\ \text{nH}$, $R_{\text{dc}} = 1.251\ \Omega$ (7.5 mΩ/sq placeholder vs PDK 11 mΩ/sq). |
| **Track A Run #2** (`52308393122`) | `kneel130_macro2_em_a08.yml` (`e6ee765`) | **PASS (Preflight)** | Host: `4 vCPU | 15.61 GB RAM`. Macro #3 (`kneel130_rf_ldo_1v2`) PSP103 probe **READY** (`sizing_frozen: False`, `device_selection_frozen: False`): `sg13_lv_pmos` 214.54 / 178.59 / 258.23 µA, `sg13_hv_pmos` 104.34 / 80.82 / 132.24 µA (`mos_tt`/`ss`/`ff`). Installed: `gds2palace 0.8.0`, `openEMS 0.37.0`, `CSXCAD 0.7.0`, `snp2le 0.1.17`, `gmsh 4.12.1`, `klayout 0.30.12`. |
| **Track A Run #9** (`52989166797`) | `kneel130_macro2_em_a08.yml` (`5ea15a6`) | **MIXED (`A-08: OPEN`)** | **`palace:L2_tight`** (`VALID`, 0.05–34.80 GHz, 141 pts, $\sigma_{\max}=0.9998$, reciprocity 0.0, $\Delta S_{11}=0.002303$): $R_{\text{dc}}@0.05\text{G}=1.5703\ \Omega$, $L@2.44\text{G}=1.8697\ \text{nH}$, $R_s@2.44\text{G}=2.0188\ \Omega$, $Q@2.44\text{G}=14.198$, Peak $Q=26.565@8.3\ \text{GHz}$, $\text{SRF}=23.99\ \text{GHz}$, $C_{\text{par}}=23.54\ \text{fF}$. `snp2le` (`inductor-ct`): `RMSE_fit` $=4.062\%$, `RMSE_full` $=15.951\%$, $L_{\text{model}}@2.44\text{G}=1.8621\ \text{nH}$ ($-0.404\%$), $R_{\text{model}}@2.44\text{G}=2.1394\ \Omega$ ($+5.976\%$), $Q_{\text{model}}@2.44\text{G}=13.338$. **Unpadded `openEMS` (853,830 cells):** `L1_sheet_nosub` (`VALID`, $R_{\text{dc}}=3.9049\ \Omega$), `L1_sheet_f12` (`REJECTED`, $\sigma_{\max}=1.95804$), `L1_sheet_pec` ($R_{\text{dc}}=1.4737\ \Omega$, $R_{2\to 13}=0.0229\ \Omega$, ratio 64.334, Peak $Q=164783@7.44\ \text{GHz}$). |
| **Run #10** (`53004350491`) | `kneel130_r10_oe_ctrl_and_dco_psp103.yml` (`b34f871`) | **FAIL (Path Bugs)** | Exposed relative-path `cwd` bugs (`max_path_len=322`, `ERR_RC_1`). Confirmed `cornerCAP.lib:cap_typ`, `cornerMOSlv.lib`, `spinit`, `sg13_lv_nmos`, and `cap_cmim` headers. |
| **Run #11 (Diag)** (`53110686515`) | `kneel130_r10_oe_ctrl_and_dco_psp103.yml` | **J2 PASS / J1 TO** | **Job 2 (`dco-psp103`):** `sg13_lv_nmos` $W=65.0\ \mu\text{m}/L=0.13\ \mu\text{m}$ (`ng=13`), `cap_cmim` 9.32×9.32 µm $m_1=131.785\ \text{fF} / m_2=263.570\ \text{fF}$ (`m_works=True`), BLE TT `True`. **Job 1 (`openems-pec-ctrl`):** timed out at 28m 15s inside `c6_upoly`; offline DFT of `c0..c6` isolated **`PML_8` vs `MUR`**: `c0` (`PML_8`) $+13.7980\ \Omega$, $Z_{\text{load}}=(-98.1,-98.1)\ \Omega$, $\sigma_{\max}=1.47422$; **`c1_mur`** $+0.0046\ \Omega$, $Z_{\text{load}}=(-50.0,-50.0)\ \Omega$, $\sigma_{\max}=1.00015$, ratio 1.94. |
| **Run #11 (Baseline)** (`53110686662`) | `kneel130_silicon_ci.yml` | **PASS** | `G5/G6` (`BEHAVIORAL_PRECHECK`), Macro #2 DRC, Stage 4 KLayout DRC/LVS/Antenna/Density **PASS** (`Option 1 Macro` skipped). **G5 (`A-04 Opt-B`):** `TT_27C` 18.0/78.0 nA, `WRIST_37C` 24.0/90.0 nA, `FF_60C` 79.6/139.6 nA (86.5% of 161.4 nA), `SS_M10C` 8.0/60.0 nA. **G6 (`A-06`):** RF Step 1.52–2.49 mV, RF BO+Step (1.28 V) 1.52–7.79 mV, RF Recov 1.1999–1.2000 V, PA `I@SPAD`/`I@BO` $=0.000\ \mu\text{A}$, PA `V@SPAD` $=0.3203\ \text{V}$, PA `V@BO` $=0.1942\text{--}0.2424\ \text{V}$, PA Recov $=1.7984\ \text{V}$. |
| **Run #12 (FW CI)** (`53143809808`) | `kneel130_ci.yml` (`1ea09af`) | **PASS (1m 11s)** | Cortex-M33 build + Renode Robot CI green; artifact `kneel130-virtual-hardware-ci-results` (11.3 KB). |
| **Run #12 (Diag)** (`53143809818`) | `kneel130_r10_oe_ctrl_and_dco_psp103.yml` (`1ea09af`) | **BOTH PASS** | **Job 1 (`openems-pec-ctrl`):** `c1_mur_ec1e5` ($+0.0046/+0.0013\ \Omega$, 0.106 nH, 332.8 s), `c1b_allmur` (identical), `c8_allpec` ($+0.0223/+0.0658\ \Omega$, 0.102 nH, ratio 8.91, 33.4 s), **`c9_pml_pad`** (55×51×32, 89,760 cells, 14/14/14 pad): **`+0.0029/+0.0037 Ω`**, $+0.001\text{..}+0.005\ \Omega$, 0.105 nH, ratio 0.07, $P_{\text{loss}}@2.44\text{G}=+0.00015$, $Z_{\text{load}}=(-50.0,-50.0)\ \Omega$, $T=0.139\ \text{ns}$, $\text{KCL}=1.0\times 10^{-3}$, $\sigma_{\max}=1.00035$, **127.43 s**. **Job 2 (`dco-psp103`):** `cap_cmim` `bcs` $=118.7554\ \text{fF}$ ($-9.89\%$), `typ` $=131.7848\ \text{fF}$, `wcs` $=144.8142\ \text{fF}$ ($+9.89\%$); MOS tail 40→160 µm ($L=0.50\ \mu\text{m}$); `wc_Code15(loCap)` $=2.3806\ \text{GHz}$ ($\le 2.402$), `wc_Code0(hiCap)` $=2.7422\ \text{GHz}$ ($\ge 2.480$) → **`BLE PVT Covered = True`**. Core power 1.96–1.99 mW @ 27°C (1.89–2.07 mW PVT @ 1.5 mA nom, real 1.574–1.724 mA). Worst startup: `mos_ss/cap_wcs/85C/c15` (0.375 Vpp, 31.98 ns). Peak SE: `mos_ff/cap_bcs/-10C/c0` (1.497 V). |
| **Run #13 (Planned)** | `kneel130_macro2_em_a08.yml` | **PENDING PUSH** | Patch drafted for 14-cell padded `PML_8` full-spiral cross-check: `L1_vol_pmlpad`, `L1_sheet_pmlpad`, `L1_pec_pmlpad` vs `palace:L2_tight` (`timeout-minutes: 90`). |

---

## 3. SENTINEL-IK & Companion Assets Inventory

| Asset | Current Location | Status | Notes |
| :--- | :--- | :--- | :--- |
| **`autonomous_physiological_crawler_simulation.html`** | `dashboard/autonomous_physiological_crawler_simulation.html` | **Synced to Run #9–#12** | Updated `KNEEL_BLOCKS`, `drawKneelDieCanvas()`, `KNEEL_CI_EVIDENCE`, `getKneelGates()`, and global `selectKneelBlock()`. |
| **`SENTINEL_MedGemma2_T4.ipynb`** | Google Drive `Colab Notebooks` *(confirm manually in Drive UI)* | **VERIFY / ARCHIVE** | Back up a dated copy into `KNEEL_SENTINEL_REPO/sentinel_ik/notebooks/`. |
| **Shared Gemini links (`aozvmgtxHQS8`, `aVUioNMhvSiy`)** | Gmail thread `SENTINEL IK` (Dec 13, 2026) | **EXTERNAL REF ONLY** | AI tools cannot fetch `share.gemini.google` URLs; export key design docs/code into GitHub or Drive. |
| **Nov 28, 2026 `index.html` attachment** | Gmail Sent (`anandn755@gmail.com` → `venkat@kinchit.in`) | **STALE (Nov 27 rev A)** | Contains `ECD-001-A01` (0.308 mm², 101.4 nA typ 37°C, 175.9 nA fast 60°C) and `ECD-001-A02` (0.614 mm² trial). Reconcile 175.9 nA vs G5 behavioral 139.6 nA. |
| **Local EM Archives (`em_archive_r3`..`r12`)** | `kneel130_renode_ws\em_archive_r*` (untracked) | **MIRROR TO DRIVE** | Keep out of Git `main`; back up with `scripts/sync_kneel_sentinel_repo.ps1`. |

---

## 4. Open Discrepancies & Next Gates

1. **`A-08` (Run #13):** Execute 14-cell padded `PML_8` full-spiral `openEMS` (`L1_vol_pmlpad`, `L1_sheet_pmlpad`, `L1_pec_pmlpad`) vs `palace:L2_tight`, review `solver_delta` and `L1_pec_pmlpad` zero-resistance collapse.
2. **DCO power target (1.15 mW vs ~1.97 mW):** Decide whether to update system power budget to ~2.0 mW or evaluate complementary NMOS+PMOS current reuse.
3. **DCO reliability & startup corners:** `mos_ff/cap_bcs/-10C/c0` hits $V_{\text{pk,SE}}=1.497\ \text{V}$ (vs 1.2 V thin-oxide nominal); `mos_ss/cap_wcs/85C/c15` drops to 0.375 Vpp / 31.98 ns ($V_{\text{nt}}-V_{\text{nb}}=0.126\ \text{V}$). Consider tail mirror $L = 0.8\text{--}1.0\ \mu\text{m}$.
4. **Macro #3 (`kneel130_rf_ldo_1v2`):** Resolve $V_{\text{BAT}}=1.98\ \text{V}$ max vs 1.2 V thin-oxide LV gate-drain rating before freezing `sg13_hv_pmos` vs protected cascode LV.
5. **Sleep-current doc reconciliation:** Reconcile Nov 28 `index.html` 175.9 nA fast 60°C vs Gate G5 behavioral CI 139.6 nA combined (79.6 nA AON-only matches).
6. **G5 / G6 transistor-level closure & G7 foundry sign-off:** Remain `BEHAVIORAL_PRECHECK` until PSP103 netlists replace behavioral blocks and IHP signs off `HV@1.2V`.
7. **Full-chip floorplan hygiene:** Reserve explicit `cap_cmim` footprint (2608.5 µm²), inductor fill keep-out (296×296 µm), and guard-ring separation between `Class-D/E PA` and `2.4G LC-DCO`.
