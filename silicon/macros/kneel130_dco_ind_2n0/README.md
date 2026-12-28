# KNEEL-130 RF Passive Macro #2: `kneel130_dco_ind_2n0` (IHP SG13G2)

Symmetric **2-turn differential octagonal `2.0 nH` LC-DCO tank inductor** with exact midpoint center-tap (`CT`), built parametrically via pure KLayout (`klayout.db` / `pya`) on **`TopMetal2` (`3 um`, layer `134/0`)** with a **`TopMetal1` (`126/0`)** underpass and dual **`4 x 4` `TopVia2` (`133/0`)** arrays.

| Parameter | Value | Rule / Margin |
| :--- | :--- | :--- |
| Outer / Inner Diameter | 266.0 um / 218.0 um | Exact 45 deg bevels, `50 nm` grid snapped |
| Trace Width / Spacing | 10.0 um / 4.0 um | `TM2.a >= 2.00 um` (5x), `TM2.b >= 2.00 um` (2x) |
| Crossover Underpass | `TopMetal1` (10.0 um) + `2 x 16` `TopVia2` | `TV2.a = 0.90 um`, `1.10 um` space (`50 nm` grid), **1.55 um enc.** (>= 0.50 um) |
| Pins (`TopMetal2` `134/2`) | `P` (`x=-18 um`), `CT` (`x=0`), `N` (`x=+18 um`) | 8.0 um clear gap between adjacent feed traces |
| Fill Keep-Out (`IND` `27/0` + `*.nofill`) | 296.0 x 296.0 um (15 um margin) | Blocks `Activ`, `GatPoly`, `Metal1-5`, `TopMetal1-2` dummy fill |
| Analytical Estimate (`ANALYTICAL_WHEELER_PRE_EM`) | `L ~ 2.02 nH`, `R_dc ~ 1.27 ohm`, `Q_dc,upper ~ 24.4` | **Pre-EM only** — skin effect & substrate loss pull true `Q` down |

## Governance & Next Step (`A-08` / `SC-04`)
- **Automated DRC:** CI runs `run_drc.py` (`maximal`, `--no_density`) on the generated GDSII.
- **LVS Note:** Standard open-source `IHP-Open-PDK` LVS lacks a passive inductor device extractor, so do **not** place a dummy `.spice` loop file under `silicon/netlists/` unless paired with an `inductor3` subcircuit waiver.
- **Mandatory EM Extraction:** Extract 3-port S-parameters (`0.05-10 GHz`) via **`OpenEMS` or `gds2palace`** (`conductor_model = 'solve_inside_skin'`) and correlate against `SC-04` VNA bench data.
