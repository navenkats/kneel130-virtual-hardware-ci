#!/usr/bin/env python3
"""Real SG13G2 PSP103 NMOS + cap_cmim LC-DCO on provisional palace:L2_tight EM tank (A-08 OPEN)."""
from __future__ import annotations
import json, os, re, shutil, subprocess, time
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

MD = Path("/foss/pdks/ihp-sg13g2/libs.tech/ngspice/models")
ND = Path("/foss/pdks/ihp-sg13g2/libs.tech/ngspice")
EM_SP = Path("silicon/macros/kneel130_dco_ind_2n0/r10_diag/kneel130_dco_ind_2n0_em.spice").resolve()
C_MIN_FF, C_MAX_FF = 1537.9, 2527.3  # provisional palace:L2_tight Run #9 budget (A-08 OPEN)
C_LSB_FF = (C_MAX_FF - C_MIN_FF) / 15.0

def setup_env(od: Path):
    env = dict(os.environ)
    for nm in ("spinit", ".spiceinit"):
        p = ND / nm
        if p.exists():
            shutil.copy2(p, od / ".spiceinit"); break
    # Also copy repo M3 script env probe
    m3 = Path("silicon/macros/kneel130_rf_ldo_1v2/spice/run_rf_ldo_psp103_check.py")
    probe = [f"=== spinit exists: {(od/'.spiceinit').exists()} ==="]
    for fn in sorted(MD.glob("*.lib")):
        secs = re.findall(r"(?im)^\s*\.lib\s+(\S+)", fn.read_text(encoding="utf-8", errors="replace"))
        probe.append(f"{fn.name}: sections={secs[:12]}")
    for fn in ("sg13g2_moslv_mod.lib", "capacitors_mod.lib"):
        fp = MD / fn
        if fp.exists():
            lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
            hdr = [f"{i+1}: {ln}" for i, ln in enumerate(lines) if re.search(r"^\s*\.subckt\s+(sg13_lv_nmos|sg13_lv_pmos|cap_cmim)|\+", ln, re.I) and i < 120]
            probe.append(f"=== {fn} ===\n" + "\n".join(hdr[:30]))
    if m3.exists(): probe.append("=== M3 check excerpt ===\n" + m3.read_text(encoding="utf-8", errors="replace")[:2500])
    (od / "pdk_probe.txt").write_text("\n".join(probe), encoding="utf-8")
    return env

def find_cap_lib():
    for fn in sorted(MD.glob("*cap*.lib")) + sorted(MD.glob("*CAP*.lib")):
        txt = fn.read_text(encoding="utf-8", errors="replace")
        secs = re.findall(r"(?im)^\s*\.lib\s+(\S+)", txt)
        if secs:
            sec = next((s for s in secs if "typ" in s.lower()), secs[0])
            return fn, sec
    return None, None

def run_ng(cir: Path, od: Path, env: dict, timeout: int = 120):
    p = subprocess.run(["ngspice", "-b", str(cir)], cwd=str(od), env=env, capture_output=True, text=True, timeout=timeout, check=False)
    cir.with_suffix(".log").write_text(p.stdout + "\n" + p.stderr, encoding="utf-8")
    return p

def cal_cap_cmim(od: Path, env: dict, cap_lib, cap_sec):
    wf = od / "cap_cal.txt"; cir = od / "cap_cal.cir"
    cir.write_text(f'* cap_cmim calibration\n.lib "{cap_lib}" {cap_sec}\n.temp 27\nX_C p 0 cap_cmim w=9.32u l=9.32u\nV1 p 0 DC 0 AC 1\n.ac dec 3 2.44G 2.44G\n.control\nrun\nlet ce = -imag(i(V1))/(2*pi*2.44e9)\nwrdata {wf} ce\nquit\n.endc\n.end\n', encoding="utf-8")
    p = run_ng(cir, od, env, 45)
    if p.returncode == 0 and wf.exists():
        toks = [ln.split() for ln in wf.read_text().splitlines() if len(ln.split()) >= 2]
        if toks: return float(toks[0][1]) * 1e15
    return None

def cal_nmos_w(od: Path, env: dict):
    wf = od / "mos_cal.txt"; cir = od / "mos_cal.cir"
    cir.write_text(f'* sg13_lv_nmos gm calibration (Vdd=1.2V, Id=1.0mA)\n.lib "{MD/"cornerMOSlv.lib"}" mos_tt\n.temp 27\nX1 d g 0 0 sg13_lv_nmos w=40u l=0.13u ng=8 m=1\nVds d 0 1.2\nVgs g 0 0.6\n.control\ndc Vgs 0.45 0.90 0.01\nlet id1 = -i(Vds)\nlet gm1 = deriv(id1)\nwrdata {wf} id1 gm1\nquit\n.endc\n.end\n', encoding="utf-8")
    p = run_ng(cir, od, env, 45)
    rows = []
    if p.returncode == 0 and wf.exists():
        for ln in wf.read_text().splitlines():
            q = ln.split()
            if len(q) >= 4:
                try: rows.append((float(q[0]), float(q[1])*1e3, float(q[3])*1e3))
                except ValueError: pass
    # pick point nearest Id = 1.0 mA per side (I_tail = 2.0 mA)
    best = min(rows, key=lambda r: abs(r[1]-1.0)) if rows else (0.65, 1.0, 15.0)
    w_req = 40.0 * max(1.0, min(3.0, 15.0 / max(1.0, best[2])))
    ng = max(4, int(round(w_req / 5.0)))
    return {"vgs_1mA":round(best[0],3),"id_40u_mA":round(best[1],3),"gm_40u_mS":round(best[2],2),"picked_w_um":round(ng*5.0,1),"picked_ng":ng}

def sim_dco(od: Path, env: dict, cap_lib, cap_sec, corner: str, code: int, c_unit_ff: float, w_um: float, ng: int, itail_mA: float):
    c_diff_ff = C_MIN_FF + code * C_LSB_FF
    m_se = max(0.5, (2.0 * c_diff_ff) / c_unit_ff)  # two SE MIM caps to gnd (2*C_diff each)
    tag = f"{corner}_c{code}_it{str(itail_mA).replace('.','p')}"
    wf = od / f"dco_{tag}.txt"; cir = od / f"dco_{tag}.cir"
    cir.write_text(f'''* KNEEL-130 NMOS Cross-Coupled LC-DCO (PSP103 + cap_cmim + EM tank, A-08 OPEN)
.lib "{MD/'cornerMOSlv.lib'}" {corner}
.lib "{cap_lib}" {cap_sec}
.include "{EM_SP}"
.temp 27
.options method=gear reltol=1e-3 abstol=1e-10
VDD vdd 0 1.20
X_IND vp vdd vn kneel130_dco_ind_2n0_em
X_CP vp 0 cap_cmim w=9.32u l=9.32u m={m_se:.4f}
X_CN vn 0 cap_cmim w=9.32u l=9.32u m={m_se:.4f}
X_M1 vp vn nt 0 sg13_lv_nmos w={w_um:.1f}u l=0.13u ng={ng} m=1
X_M2 vn vp nt 0 sg13_lv_nmos w={w_um:.1f}u l=0.13u ng={ng} m=1
I_TAIL nt 0 {itail_mA}m
R_ST vp vn 50k
.ic v(vp)=1.25 v(vn)=1.15
.control
tran 10p 40n uic
let vd = v(vp) - v(vn)
wrdata {wf} vd v(vp) v(vn)
quit
.endc
.end
''', encoding="utf-8")
    p = run_ng(cir, od, env, 120)
    if p.returncode != 0 or not wf.exists(): return {"corner":corner,"code":code,"itail_mA":itail_mA,"status":f"ERR_RC_{p.returncode}"}
    arr = np.array([[float(x) for x in ln.split()[:4]] for ln in wf.read_text().splitlines() if len(ln.split())>=4], dtype=float)
    t_ns = arr[:,0]*1e9; vd = arr[:,1]
    mk = (t_ns >= 25.0); ts, vs = t_ns[mk], vd[mk]
    vpp = float(np.max(vs)-np.min(vs)); v_pk_p = float(np.max(arr[mk,2]))
    zc = [ts[i]+(0-vs[i])*(ts[i+1]-ts[i])/(vs[i+1]-vs[i]) for i in range(len(vs)-1) if vs[i]<=0 and vs[i+1]>0]
    fosc = float(1.0 / np.median(np.diff(zc))) if len(zc) >= 4 else 0.0
    osc = (vpp > 0.25 and 1.5 < fosc < 3.5)
    ts_i = next((float(t_ns[i]) for i in range(len(t_ns)) if abs(vd[i]) >= 0.5*(vpp/2)), None) if osc else None
    return {"corner":corner,"code":code,"itail_mA":itail_mA,"C_bank_diff_fF":round(c_diff_ff,1),"m_se":round(m_se,3),
            "status":"OK" if osc else "NO_OSC","f_osc_GHz":round(fosc,4),"v_pp_diff_V":round(vpp,3),
            "v_peak_se_V":round(v_pk_p,3),"t_start_ns":round(ts_i,2) if ts_i else None}

def main():
    od = Path("r10_results/dco_psp103"); od.mkdir(parents=True, exist_ok=True)
    env = setup_env(od); cap_lib, cap_sec = find_cap_lib()
    if not cap_lib: raise RuntimeError("No capacitor .lib found in SG13G2 models")
    cu = cal_cap_cmim(od, env, cap_lib, cap_sec); mc = cal_nmos_w(od, env)
    print(f"[DCO] cap_lib={cap_lib.name}:{cap_sec} | unit_9p32u={cu} fF | nmos_cal={mc}", flush=True)
    if cu is None: cu = 131.92
    rows = []
    for c in (0, 5, 10, 15): rows.append(sim_dco(od, env, cap_lib, cap_sec, "mos_tt", c, cu, mc["picked_w_um"], mc["picked_ng"], 2.0))
    for cr in ("mos_ss", "mos_ff"):
        for c in (5, 10): rows.append(sim_dco(od, env, cap_lib, cap_sec, cr, c, cu, mc["picked_w_um"], mc["picked_ng"], 2.0))
    tt_f = [r["f_osc_GHz"] for r in rows if r["corner"]=="mos_tt" and r["status"]=="OK"]
    cov = (min(tt_f) <= 2.402 and max(tt_f) >= 2.480) if tt_f else False
    out = {"assumption_id":"A-08","status":"OPEN_PENDING_HUMAN_REVIEW","fidelity":"EM_TANK_PSP103_ACTIVE_IDEAL_TAIL_PRECHECK",
           "cap_lib":f"{cap_lib.name}:{cap_sec}","cap_unit_9p32u_fF":cu,"nmos_cal":mc,"covers_BLE_tt":cov,"runs":rows}
    (od / "dco_psp103_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    md = ["## Real SG13G2 PSP103 + `cap_cmim` LC-DCO Pre-Check (`A-08: OPEN`)", "",
          f"- **Fidelity:** `EM_TANK_PSP103_ACTIVE_IDEAL_TAIL_PRECHECK` | **Model:** `{cap_lib.name}:{cap_sec}`, `sg13_lv_nmos` `W={mc['picked_w_um']}u/L=0.13u (ng={mc['picked_ng']})`, `I_tail=2.0 mA`, `Vdd=1.20 V`",
          f"- **Unit `cap_cmim` (9.32×9.32 µm):** `{cu:.2f} fF` | **Covers BLE (TT):** `{cov}`", "",
          "| Corner | Code | `C_bank_diff` | `f_osc` (GHz) | `V_pp,diff` (V) | `V_pk,SE` (V) | `t_start` (ns) | Status |",
          "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |"]
    for r in rows:
        md.append(f"| `{r['corner']}` | {r['code']} | {r.get('C_bank_diff_fF','-')} fF | {r.get('f_osc_GHz','-')} | {r.get('v_pp_diff_V','-')} | {r.get('v_peak_se_V','-')} | {r.get('t_start_ns','-')} | `{r['status']}` |")
    (od / "dco_psp103_summary.md").write_text("\n".join(md)+"\n", encoding="utf-8")
    shutil.copy2(od/"dco_psp103_summary.md", Path("r10_results/dco_psp103_summary.md"))
    if tt_f:
        tc = [(r["code"], r["f_osc_GHz"]) for r in rows if r["corner"]=="mos_tt" and r["status"]=="OK"]
        fig, ax = plt.subplots(figsize=(6.2, 3.8), dpi=140)
        ax.plot([x[0] for x in tc], [x[1] for x in tc], "o-", label="mos_tt (PSP103)")
        ax.axhspan(2.402, 2.480, color="green", alpha=0.18, label="BLE 2.402-2.480 GHz")
        ax.set_xlabel("4-bit Code"); ax.set_ylabel("f_osc (GHz)"); ax.grid(True, alpha=0.3); ax.legend()
        ax.set_title("KNEEL-130 PSP103 + cap_cmim LC-DCO (A-08 OPEN)"); fig.tight_layout(); fig.savefig(od/"dco_psp103_tuning.png"); plt.close(fig)

if __name__ == "__main__": main()
