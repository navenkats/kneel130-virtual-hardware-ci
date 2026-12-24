# KNEEL-130 + SENTINEL-IK: 5-Stage Chip Readiness Roadmap

Status: **4/7 ECD-001 gates — NOT TAPE-OUT READY**. Stages 2–4 run automatically in CI; humans own **(1) chip intent**, **(2) trusted assumptions**, and **(3) silicon-vs-simulation correlation**.

| Stage | Status | Owner | Current State |
| :--- | :--- | :--- | :--- |
| **1. Describe** | **Done (~100%)** | Human | Architecture, registers (`0x00`–`0x28`), 11 macros, clinical & FW contract |
| **2. Layout** | **Partial (~35%)** | Automated | AON Run 11N frozen (`0.308 mm²`); full-chip RF/analog GDSII pending |
| **3. Simulate** | **Split (~70% FW / ~40% Si)** | Automated | Renode 4-test CI green (local `11.03 s`, Run #2 `59 s` / `51345708584`); `ngspice` G5/G6 behavioral CI ready |
| **4. Check rules** | **Partial (~50%)** | Automated + Foundry | AON clean + `kneel130_silicon_ci.yml` (`hpretl/iic-osic-tools:2026.10`) ready; awaits GDSII + G7 HV@1.2V |
| **5. Fab + test** | **Spec Ready (0% Si)** | Human | `A-01`–`A-14` & `SC-01`–`SC-10` committed in `kneel130_assumption_correlation_matrix.md` |
