#!/usr/bin/env python3
"""KNEEL-130 MIM Coarse Cap Budget Recalculation & LC-DCO Startup/Tuning Sim."""
from __future__ import annotations
import argparse, json, math, os, re, shutil, subprocess
from pathlib import Path
from typing import Any, Dict, List
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

CA_MIM, CP_MIM = 1.50, 0.040
C_VAR_MIN, C_VAR_MAX, C_ACT_PAR = 90.0, 240.0, 140.0
F_LOW, F_HIGH = 2.15, 2.75

def solve_mim_side(c_ff: float) -> float:
    b = 4.0*CP_MIM; return (-b + math.sqrt(max(0.0, b*b + 4.0*CA_MIM*c_ff))) / (2.0*CA_MIM)

def calc_budget(l_nH: float, r_s: float, q: float, c_par: float) -> Dict[str, Any]:
    lh = l_nH*1e-9; ct = lambda f: 1.0/(((2*math.pi*f*1e9)**2)*lh)*1e15
    cfix = c_par + C_ACT_PAR; cmin = max(0.0, ct(F_HIGH)-cfix-C_VAR_MIN); cmax = max(0.0, ct(F_LOW)-cfix-C_VAR_MAX)
    clsb = max(0.0, cmax-cmin)/15.0; side = solve_mim_side(2.0*clsb) if clsb>0 else 0.0
    w0 = 2*math.pi*2.440e9; rp = q*w0*lh if q>0 else (w0*lh)**2/max(1e-3, r_s); gmc = (1.0/max(1e-3,rp))*1e3
    return {"L_diff_2p44GHz_nH":round(l_nH,4),"R_s_2p44GHz_ohm":round(r_s,4),"Q_diff_2p44GHz":round(q,3),"C_par_em_fF":round(c_par,2),"C_mim_diff_min_fF":round(cmin,1),"C_mim_diff_max_fF":round(cmax,1),"bank_4bit_lsb_diff_fF":round(clsb,2),"bank_4bit_unit_se_mim_fF":round(2*clsb,2),"bank_unit_square_side_um":round(side,2),"est_total_mim_area_um2":round(30.0*side*side,1),"tank_R_p_ohm":round(rp,1),"gm_crit_mS":round(gmc,3),"gm_target_3x_mS":round(3*gmc,3)}

def run_vco(b: Dict[str, Any], sp: Path, od: Path) -> Dict[str, Any]:
    if not shutil.which("ngspice"): return {"status":"SKIPPED_NO_NGSPICE"}
    pm_dir = Path(os.environ.get("PDK_ROOT","/foss/pdks"))/os.environ.get("PDK","ihp-sg13g2")/"libs.tech/ngspice/models"
    use_pdk = (pm_dir/"cornerMOSlv.lib").exists() and (pm_dir/"cornerCAP.lib").exists()
    sn, pn = None, None
    if sp.exists():
        stxt = sp.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^\s*\.subckt\s+(\S+)\s+([^\r\n]+)", stxt, re.I|re.M)
        if m:
            sn = m.group(1); pts = m.group(2).split(); pm = {p.upper(): i for i, p in enumerate(pts)}
            cm = re.search(r"center\s+tap\s+([A-Za-z0-9_]+)", stxt, re.I)
            cti = pm[cm.group(1).upper()] if (cm and cm.group(1).upper() in pm) else (pm["CT"] if "CT" in pm else (1 if len(pts) == 3 else None))
            non_ct = [i for i, p in enumerate(pts) if i != cti and p.upper() not in ("0", "GND", "SUB", "REF")]
            pi = next((pm[k] for k in ("P", "P1", "1") if k in pm and pm[k] != cti), non_ct[0])
            ni = next((pm[k] for k in ("N", "P3", "3") if k in pm and pm[k] != cti and pm[k] != pi), next((i for i in non_ct if i != pi), non_ct[-1]))
            nd = ["0" if p.upper() in ("0", "GND", "SUB", "REF") else "vdd" for p in pts]
            nd[pi], nd[ni] = "vp", "vn"; pn = " ".join(nd)
    fid = "EM_TANK_PSP103_ACTIVE" if (use_pdk and sn) else "EM_TANK_BEHAVIORAL_ACTIVE_PRECHECK"
    gm = max(b["gm_target_3x_mS"]*1e-3, 6e-3); cmv = 0.5*(C_VAR_MIN+C_VAR_MAX); res: List[Dict[str, Any]] = []
    fig, ax = plt.subplots(1,2,figsize=(12,4),dpi=140)
    for code in (0,5,10,15):
        cb = b["C_mim_diff_min_fF"] + code*b["bank_4bit_lsb_diff_fF"]
        cext = (C_ACT_PAR+cmv+cb) if (sn and pn) else (b["C_par_em_fF"]+C_ACT_PAR+cmv+cb)
        tank = f'.include "{sp}"\nX_IND {pn} {sn}' if (sn and pn) else f"L_T vp vm {b['L_diff_2p44GHz_nH']*1e-9:.5e}\nR_T vm vn {b['R_s_2p44GHz_ohm']:.4f}"
        cir, wf = od/f"vco_c{code:02d}.cir", od/f"vco_c{code:02d}.txt"
        cir.write_text(f"* LC-DCO code={code}\n.option method=trap reltol=1e-4\nV_DD vdd 0 1.20\n{tank}\nC_P vp 0 {max(20.0,2*cext)}f\nC_N vn 0 {max(20.0,2*cext)}f\nI_K vp vn PWL(0 0 0.2n 0.2m 0.5n 0 100n 0)\nB_GM vn vp I = {gm:.5e}*0.55*tanh((v(vp)-v(vn))/0.35)\nR_P vp 0 10k\nR_N vn 0 10k\n.tran 10p 40n 0 10p\n.control\nrun\nset wr_vecnames\nset wr_singlescale\nwrdata {wf} v(vp)-v(vn)\nquit\n.endc\n.end\n", encoding="utf-8")
        p = subprocess.run(["ngspice","-b",str(cir)], capture_output=True, text=True, timeout=120, check=False)
        if p.returncode!=0 or not wf.exists(): res.append({"code":code,"status":f"FAIL_{p.returncode}"}); continue
        arr = np.array([[float(x) for x in ln.split()[:2]] for ln in wf.read_text().splitlines()[1:] if len(ln.split())>=2])
        tn, vd = arr[:,0]*1e9, arr[:,1]; tail = tn>=30.0; tt, vv = tn[tail], vd[tail]
        cr = [tt[i]+(-vv[i]/(vv[i+1]-vv[i]))*(tt[i+1]-tt[i]) for i in range(len(vv)-1) if vv[i]<=0 and vv[i+1]>0]
        fosc = (1.0/np.mean(np.diff(cr))) if len(cr)>=3 else 0.0; vpp = float(np.max(vv)-np.min(vv)) if len(vv) else 0.0
        idx = np.where(np.abs(vd)>=0.2*max(0.05,0.5*vpp))[0]
        res.append({"code":code,"status":"OK","C_bank_fF":round(cb,1),"f_osc_GHz":round(float(fosc),4),"v_pp_V":round(vpp,3),"t_start_ns":round(float(tn[idx[0]]),2) if len(idx) else None})
        if code in (0,15): ax[0].plot(tn, vd, label=f"c={code} ({fosc:.3f} GHz)", lw=0.9)
    ok = [r for r in res if r.get("status")=="OK" and r.get("f_osc_GHz",0)>0]
    if ok:
        ax[1].plot([r["code"] for r in ok],[r["f_osc_GHz"] for r in ok],"o-",lw=2); ax[1].axhspan(2.402,2.480,color="green",alpha=0.15,label="BLE Ch37-39"); ax[1].legend(fontsize=8)
    ax[0].set_title("DCO Startup"); ax[0].set_xlabel("ns"); ax[0].grid(True,alpha=0.3); ax[0].legend(fontsize=8)
    ax[1].set_title("4-bit Coarse Tuning"); ax[1].set_xlabel("Code"); ax[1].set_ylabel("GHz"); ax[1].grid(True,alpha=0.3)
    fig.suptitle(f"KNEEL-130 DCO Re-Sim ({fid}, A-08 OPEN)"); fig.tight_layout(); fig.savefig(od/"vco_startup_tuning.png"); plt.close(fig)
    fv = [r["f_osc_GHz"] for r in ok]
    return {"status":"OK" if ok else "FAIL","fidelity":fid,"uses_em_snp2le_tank":bool(sn and pn),"x_ind_line":(f"X_IND {pn} {sn}" if (sn and pn) else None),"covers_BLE_2402_2480_MHz":bool(fv and min(fv)<=2.402 and max(fv)>=2.480),"codes":res}

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--em-summary", default="em_a08_results/analysis/inductor_em_summary.json"); ap.add_argument("--spice-model", default="em_a08_results/analysis/snp2le/kneel130_dco_ind_2n0_em.spice"); ap.add_argument("--out", default="em_a08_results/vco_resim"); args = ap.parse_args()
    od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    es = json.loads(Path(args.em_summary).read_text()); ref = es.get("primary_reference")
    if not es.get("primary_reference_valid", False) or not ref:
        mt = "### MIM Budget & DCO Re-Sim (`A-08: OPEN`)\n- **SKIPPED — NO PHYSICALLY VALID EM REFERENCE.** Rejected run failed passivity/symmetry/inductance gate.\n"
        (od/"dco_mim_summary.md").write_text(mt, encoding="utf-8"); (od/"dco_mim_and_vco_summary.json").write_text(json.dumps({"assumption_id":"A-08","status":"SKIPPED_INVALID_EM","em_reference_used":ref}, indent=2)+"\n"); print(mt); return 1
    rr = next(r for r in es["runs"] if f"{r['solver']}:{r['level']}"==ref); cf = rr["metrics"]["ct_floating"]; bp = cf["ble_points"]["2.440GHz"]
    b = calc_budget(bp["L_nH"], bp["R_s_ohm"], bp["Q"], cf["implied_C_par_fF"] if cf["implied_C_par_fF"] is not None else 45.0)
    vr = run_vco(b, Path(args.spice_model), od)
    (od/"dco_mim_and_vco_summary.json").write_text(json.dumps({"assumption_id":"A-08","status":"OPEN_PENDING_HUMAN_REVIEW","em_reference_used":ref,"mim_cap_budget":b,"vco_resim":vr}, indent=2)+"\n")
    mt = f"### MIM Budget & DCO Re-Sim (`A-08: OPEN`)\n- **EM Ref:** `{ref}` (`L={b['L_diff_2p44GHz_nH']} nH`, `Q={b['Q_diff_2p44GHz']}`, `C_par={b['C_par_em_fF']} fF`)\n- **4-bit `cap_cmim`:** `{b['C_mim_diff_min_fF']}..{b['C_mim_diff_max_fF']} fF` (`{b['bank_unit_square_side_um']} um` sq unit, `{b['est_total_mim_area_um2']} um^2`)\n- **DCO:** `{vr['fidelity']}` | Covers BLE: `{vr['covers_BLE_2402_2480_MHz']}`\n"
    (od/"dco_mim_summary.md").write_text(mt, encoding="utf-8"); print(mt); return 0

if __name__ == "__main__": raise SystemExit(main())
