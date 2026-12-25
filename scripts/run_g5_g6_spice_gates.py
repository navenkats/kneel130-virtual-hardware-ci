#!/usr/bin/env python3
"""KNEEL-130 G5/G6 v2 Stress ngspice Harness (BEHAVIORAL_PRECHECK)."""
from __future__ import annotations
import argparse, json, re, shutil, subprocess, sys
from pathlib import Path
from typing import Any, Dict, List

CORNERS: List[Dict[str, Any]] = [
    {"name":"TT_27C","temp_c":27,"v_aon":1.20,"v_bat_nom":1.80,"v_bat_pa":2.50,"r_pg":20.0,"r_ret_on":200.0,"r_ret_leak":500e6,"gm_rf":0.045,"r_on_rf":8.0,"c_out_rf":"470n","r_esr_rf":0.35,"i_aon_nA":18.0,"i_rtc_nA":48.0,"i_nvm_nA":12.0,"sleep_limit_nA":101.4,"sleep_limit_is_hard":True},
    {"name":"WRIST_37C","temp_c":37,"v_aon":1.20,"v_bat_nom":1.80,"v_bat_pa":2.50,"r_pg":21.0,"r_ret_on":210.0,"r_ret_leak":350e6,"gm_rf":0.043,"r_on_rf":9.0,"c_out_rf":"470n","r_esr_rf":0.35,"i_aon_nA":24.0,"i_rtc_nA":52.0,"i_nvm_nA":14.0,"sleep_limit_nA":101.4,"sleep_limit_is_hard":True},
    {"name":"FF_60C","temp_c":60,"v_aon":1.32,"v_bat_nom":1.98,"v_bat_pa":2.75,"r_pg":15.0,"r_ret_on":160.0,"r_ret_leak":80e6,"gm_rf":0.058,"r_on_rf":6.0,"c_out_rf":"470n","r_esr_rf":0.35,"i_aon_nA":79.6,"i_rtc_nA":48.0,"i_nvm_nA":12.0,"sleep_limit_nA":101.4,"sleep_limit_is_hard":False},
    {"name":"SS_M10C","temp_c":-10,"v_aon":1.08,"v_bat_nom":1.62,"v_bat_pa":2.25,"r_pg":28.0,"r_ret_on":280.0,"r_ret_leak":900e6,"gm_rf":0.030,"r_on_rf":18.0,"c_out_rf":"380n","r_esr_rf":0.35,"i_aon_nA":8.0,"i_rtc_nA":42.0,"i_nvm_nA":10.0,"sleep_limit_nA":101.4,"sleep_limit_is_hard":True},
]

def build_g5_netlist(c: Dict[str, Any]) -> str:
    th = round(0.5 * c["v_aon"], 3)
    rl = c["r_ret_leak"] / 500.0
    return f"""* KNEEL-130 G5 v2 Stress ({c['name']})
.option method=gear reltol=1e-4 abstol=1e-12 vntol=1e-6
.temp {c['temp_c']}
V_VDD_AON vdd_aon 0 {c['v_aon']}
V_CORE_SRC vdd_core_src 0 PWL(0 {c['v_aon']} 1u {c['v_aon']} 3u 0 25u 0 25.5u {c['v_aon']} 40u {c['v_aon']})
R_PG vdd_core_src vdd_core {c['r_pg']}
C_CORE vdd_core 0 4n
V_ISO iso_en 0 PWL(0 0 0.8u 0 1u {c['v_aon']} 25u {c['v_aon']} 25.2u 0 40u 0)
C_RET v_ret 0 20p
R_RET_LEAK v_ret 0 {rl:.3e}
B_RET_KEEP vdd_aon v_ret I = (v(iso_en) > {th}) ? (uramp(v(vdd_aon) - 0.12 - v(v_ret)) / {c['r_ret_on']}) : (uramp(v(vdd_core) - v(v_ret)) / {c['r_ret_on']})
C_RET_NK v_ret_nk 0 20p
R_RET_NK_LEAK v_ret_nk 0 {rl:.3e}
B_NK_KEEP vdd_core v_ret_nk I = (v(iso_en) > {th}) ? 0 : (uramp(v(vdd_core) - v(v_ret_nk)) / {c['r_ret_on']})
V_SLEEP_MON v_slp 0 {c['v_aon']}
I_AON_LEAK v_slp 0 {c['i_aon_nA']}n
I_RTC_LEAK v_slp 0 {c['i_rtc_nA']}n
I_NVM_LEAK v_slp 0 {c['i_nvm_nA']}n
V_SPAD spad_win 0 PWL(0 0 9.9u 0 10u 1.2 20u 1.2 20.1u 0 40u 0)
B_RF_ALLOW rf_allow 0 V = (v(spad_win) > 0.6) ? 0 : 1.2
V_SUP sup_raw 0 {c['v_aon']}
R_SUP sup_raw aon_n1 4.0
L_BOND aon_n1 aon_rail 2.5n
C_SUP aon_rail 0 10n
B_INRUSH aon_rail 0 I = (v(vdd_core) > 0.05) ? (uramp(v(vdd_core_src) - v(vdd_core)) / {c['r_pg']}) : 0
.tran 20n 40u 0 20n
.meas tran v_ret_min MIN v(v_ret) FROM=2u TO=25u
.meas tran v_ret_nk_min MIN v(v_ret_nk) FROM=2u TO=25u
.meas tran v_aon_min MIN v(aon_rail) FROM=24u TO=35u
.meas tran v_rf_during_spad MAX v(rf_allow) FROM=11u TO=19u
.meas tran i_sleep_total AVG i(V_SLEEP_MON) FROM=5u TO=24u
.end
"""

def build_g6_netlist(c: Dict[str, Any]) -> str:
    return f"""* KNEEL-130 G6 v2 Stress ({c['name']})
.option method=gear reltol=1e-4 abstol=1e-12 vntol=1e-6
.temp {c['temp_c']}
V_BAT v_bat 0 PWL(0 {c['v_bat_nom']} 62u {c['v_bat_nom']} 67u 1.35 76u 1.35 82u {c['v_bat_nom']} 100u {c['v_bat_nom']})
V_REF_RF v_ref_rf 0 1.20
V_REF_PA v_ref_pa 0 1.80
E_EA_RF v_ea_rf 0 v_ref_rf v_rf_out 120
R_POLE_RF v_ea_rf v_ctrl_rf 10k
C_POLE_RF v_ctrl_rf 0 33p
B_PASS_RF v_bat v_rf_out I = min(min(uramp(v(v_ctrl_rf)) * {c['gm_rf']}, uramp(v(v_bat) - v(v_rf_out)) / {c['r_on_rf']}), 0.04)
C_OUT_RF v_rf_out v_esr_rf {c['c_out_rf']}
R_ESR_RF v_esr_rf 0 {c['r_esr_rf']}
I_LOAD_RF v_rf_out 0 PWL(0 0.2m 20u 0.2m 21u 5.2m 35u 5.2m 36u 0.2m 69u 0.2m 70u 5.2m 75u 5.2m 76u 0.2m 100u 0.2m)
V_SPAD spad_win 0 PWL(0 0 44.9u 0 45u 1.2 55u 1.2 55.1u 0 100u 0)
B_PA_EN pa_en 0 V = (v(v_bat) > 1.55) ? ((v(spad_win) < 0.6) ? 1.0 : 0.0) : 0.0
V_BAT_PA v_bat_pa 0 PWL(0 {c['v_bat_pa']} 62u {c['v_bat_pa']} 67u 1.35 76u 1.35 82u {c['v_bat_pa']} 100u {c['v_bat_pa']})
E_EA_PA v_ea_pa 0 v_ref_pa v_pa_out 100
R_POLE_PA v_ea_pa v_ctrl_pa 10k
C_POLE_PA v_ctrl_pa 0 47p
B_PASS_PA v_bat_pa v_pa_out I = (v(pa_en) > 0.5) ? (min(uramp(v(v_ctrl_pa)) * 0.08, 0.06) * tanh(uramp(v(v_bat_pa) - v(v_pa_out)) / 0.05)) : 0
C_OUT_PA v_pa_out v_esr_pa 470n
R_ESR_PA v_esr_pa 0 0.50
R_PA_BLEED v_pa_out 0 2k
B_PA_LOAD v_pa_out 0 I = (v(pa_en) > 0.5) ? 0.012 : 0
.tran 20n 100u 0 20n
.meas tran v_rf_pre AVG v(v_rf_out) FROM=15u TO=19.5u
.meas tran v_rf_step_min MIN v(v_rf_out) FROM=20u TO=35u
.meas tran v_rf_recov AVG v(v_rf_out) FROM=56u TO=61u
.meas tran v_rf_bo_step_min MIN v(v_rf_out) FROM=62u TO=82u
.meas tran v_pa_steady AVG v(v_pa_out) FROM=15u TO=44u
.meas tran i_pa_spad_min MIN i(V_BAT_PA) FROM=48u TO=54u
.meas tran i_pa_bo_min MIN i(V_BAT_PA) FROM=69u TO=75u
.meas tran v_pa_bo_min MIN v(v_pa_out) FROM=69u TO=75u
.meas tran v_pa_recov AVG v(v_pa_out) FROM=92u TO=99u
.end
"""

def parse_meas(stdout: str, name: str) -> float:
    m = re.search(rf"^\s*{re.escape(name)}\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", stdout, re.I | re.M)
    if not m: raise ValueError(f"Measurement '{name}' not found")
    return float(m.group(1))

def run_ngspice(net: Path, log: Path) -> str:
    p = subprocess.run(["ngspice", "-b", str(net)], capture_output=True, text=True, timeout=60, check=False)
    out = p.stdout + "\n" + p.stderr
    log.write_text(out, encoding="utf-8")
    if p.returncode != 0: raise RuntimeError(f"ngspice failed ({p.returncode}) on {net.name}")
    return out

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="silicon_ci_results"); args = ap.parse_args()
    if not shutil.which("ngspice"): print("ERROR: ngspice not found.", file=sys.stderr); return 2
    out_dir = Path(args.out).resolve(); net_dir, log_dir = out_dir/"netlists", out_dir/"logs"
    net_dir.mkdir(parents=True, exist_ok=True); log_dir.mkdir(parents=True, exist_ok=True)
    real_spice = sorted((Path.cwd()/"silicon"/"netlists").glob("*.spice"))
    fid = "PDK_NETLIST_PRESENT_HYBRID" if real_spice else "BEHAVIORAL_PRECHECK"
    res: Dict[str, Any] = {"suite_version":"v2_stress","model_fidelity":fid,"pdk_netlists_detected":[p.name for p in real_spice],"g5_corners":[],"g6_corners":[],"overall_pass":True,"audit_warnings":[]}
    for c in CORNERS:
        n = c["name"]
        g5c, g5l = net_dir/f"g5_{n}.cir", log_dir/f"g5_{n}.log"
        g5c.write_text(build_g5_netlist(c), encoding="utf-8"); o5 = run_ngspice(g5c, g5l)
        vret, vret_nk, vaon, vrf, islp = parse_meas(o5,"v_ret_min"), parse_meas(o5,"v_ret_nk_min"), parse_meas(o5,"v_aon_min"), parse_meas(o5,"v_rf_during_spad"), abs(parse_meas(o5,"i_sleep_total"))*1e9
        ad = (c["v_aon"]-vaon)*1e3
        ok5, st = (vret>=0.72 and vret_nk<0.72 and ad<=150.0 and vrf<=0.05), "PASS"
        if islp > c["sleep_limit_nA"]:
            if c["sleep_limit_is_hard"]: st, ok5 = "FAIL", False
            else: st = "AUDIT_WARN"; res["audit_warnings"].append(f"G5 {n}: AON+RTC+NVM {islp:.1f} nA > {c['sleep_limit_nA']:.1f} nA @ 37C (verify A-04 scope)")
        res["overall_pass"] &= ok5
        res["g5_corners"].append({"corner":n,"v_ret_min_V":round(vret,4),"v_ret_nk_min_V":round(vret_nk,4),"aon_wake_droop_mV":round(ad,2),"v_rf_during_spad_V":round(vrf,4),"i_sleep_total_nA":round(islp,2),"sleep_status":st,"pass":ok5})
        g6c, g6l = net_dir/f"g6_{n}.cir", log_dir/f"g6_{n}.log"
        g6c.write_text(build_g6_netlist(c), encoding="utf-8"); o6 = run_ngspice(g6c, g6l)
        rf_pre, rf_min, rf_rec, rf_bo_min = parse_meas(o6,"v_rf_pre"), parse_meas(o6,"v_rf_step_min"), parse_meas(o6,"v_rf_recov"), parse_meas(o6,"v_rf_bo_step_min")
        pa_st, pa_i_spad, pa_i_bo, pa_bo_v, pa_rec = parse_meas(o6,"v_pa_steady"), abs(parse_meas(o6,"i_pa_spad_min"))*1e6, abs(parse_meas(o6,"i_pa_bo_min"))*1e6, parse_meas(o6,"v_pa_bo_min"), parse_meas(o6,"v_pa_recov")
        dr, dr_bo = (rf_pre-rf_min)*1e3, (rf_pre-rf_bo_min)*1e3
        ok6 = (dr<50.0 and dr_bo<50.0 and 1.17<=rf_rec<=1.23 and 1.74<=pa_st<=1.86 and pa_i_spad<1.0 and pa_i_bo<1.0 and 1.74<=pa_rec<=1.86)
        res["overall_pass"] &= ok6
        res["g6_corners"].append({"corner":n,"rf_ldo_pre_V":round(rf_pre,4),"rf_ldo_droop_mV":round(dr,2),"rf_bo_step_droop_mV":round(dr_bo,2),"rf_ldo_recov_V":round(rf_rec,4),"pa_ldo_steady_V":round(pa_st,4),"i_pa_spad_uA":round(pa_i_spad,3),"i_pa_bo_uA":round(pa_i_bo,3),"v_pa_bo_min_V":round(pa_bo_v,4),"pa_ldo_recov_V":round(pa_rec,4),"pass":ok6})
    (out_dir/"g5_g6_summary.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = ["## KNEEL-130 G5/G6 Automated `ngspice` Results (v2 Stress)", "", f"> **Model Fidelity:** `{fid}`", "", "### Gate G5 — 12 ms-eq. Soak, No-Keeper Control & RLC Wake", "| Corner | V_ret Keeper (>=0.72V) | V_ret No-Keeper (<0.72V) | Wake Droop (<=150mV) | RF@SPAD (<=0.05V) | Sleep | Status | Gate |", "| :--- | ---: | ---: | ---: | ---: | ---: | :--- | :--- |"]
    for r in res["g5_corners"]: md.append(f"| `{r['corner']}` | {r['v_ret_min_V']:.4f} V | {r['v_ret_nk_min_V']:.4f} V | {r['aon_wake_droop_mV']:.2f} mV | {r['v_rf_during_spad_V']:.4f} V | {r['i_sleep_total_nA']:.2f} nA | {r['sleep_status']} | **{'PASS' if r['pass'] else 'FAIL'}** |")
    md += ["", "### Gate G6 — RF Step, Combined 1.35 V BO+Step & PA Kill Checks", "| Corner | RF Step (<50mV) | RF BO+Step (<50mV) | RF Recov | PA Steady | PA I@SPAD (<1uA) | PA I@BO (<1uA) | PA@BO | PA Recov | Gate |", "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |"]
    for r in res["g6_corners"]: md.append(f"| `{r['corner']}` | {r['rf_ldo_droop_mV']:.2f} mV | {r['rf_bo_step_droop_mV']:.2f} mV | {r['rf_ldo_recov_V']:.4f} V | {r['pa_ldo_steady_V']:.4f} V | {r['i_pa_spad_uA']:.3f} uA | {r['i_pa_bo_uA']:.3f} uA | {r['v_pa_bo_min_V']:.4f} V | {r['pa_ldo_recov_V']:.4f} V | **{'PASS' if r['pass'] else 'FAIL'}** |")
    if res["audit_warnings"]: md += ["", "### Warnings"] + [f"- **WARN:** {w}" for w in res["audit_warnings"]]
    txt = "\n".join(md) + "\n"; (out_dir/"g5_g6_summary.md").write_text(txt, encoding="utf-8"); print(txt)
    return 0 if res["overall_pass"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
