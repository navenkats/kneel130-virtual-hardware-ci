#!/usr/bin/env python3
"""Real SG13G2 PSP103 NMOS + cap_cmim LC-DCO on provisional palace:L2_tight EM tank (A-08 OPEN)."""
from __future__ import annotations
import json, os, re, shutil, subprocess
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
    probe = [f"=== spinit copied: {(od/'.spiceinit').exists()} ==="]
    for fn, lo, hi in (("capacitors_mod.lib", 60, 130), ("sg13g2_moslv_mod.lib", 60, 115)):
        fp = MD / fn
        if fp.exists():
            lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
            probe.append(f"=== {fn} [{lo}..{hi}] ===\n" + "\n".join(f"{i+1}: {lines[i]}" for i in range(lo-1, min(hi, len(lines)))))
    (od / "pdk_probe.txt").write_text("\n".join(probe), encoding="utf-8")
    return env

def run_ng(cir: Path, od: Path, env: dict, timeout: int = 120):
    cir = cir.resolve(); od = od.resolve()
    p = subprocess.run(["ngspice", "-b", str(cir)], cwd=str(od), env=env, capture_output=True, text=True, timeout=timeout, check=False)
    cir.with_suffix(".log").write_text((p.stdout or "") + "\n" + (p.stderr or ""), encoding="utf-8")
    return p

def _num_rows(wf: Path):
    rows = []
    for ln in wf.read_text(encoding="utf-8", errors="replace").splitlines():
        q = ln.split()
        if not q: continue
        try: rows.append([float(x) for x in q])
        except ValueError: continue
    return rows

def _tail(log_p: Path):
    if not log_p.exists(): return "no log"
    lns = [x.strip() for x in log_p.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    return " | ".join(lns[-3:])[:160]

def cal_cap_cmim(od: Path, env: dict, cap_lib: Path, cap_sec: str):
    vals = {}
    for mval in (1, 2):
        wf = (od / f"cap_cal_m{mval}.txt").resolve(); cir = (od / f"cap_cal_m{mval}.cir").resolve()
        cir.write_text(f'''* cap_cmim calibration m={mval}
.lib "{cap_lib}" {cap_sec}
.temp 27
X_C p 0 cap_cmim w=9.32u l=9.32u m={mval}
V1 p 0 DC 0 AC 1
.ac dec 3 2.44G 2.44G
.control
set wr_singlescale
run
let ce_r = real(-imag(i(V1))/(2*pi*2.44e9))
wrdata {wf} ce_r
quit
.endc
.end
''', encoding="utf-8")
        p = run_ng(cir, od, env, 45)
        rows = _num_rows(wf) if (p.returncode == 0 and wf.exists()) else []
        if rows and len(rows[0]) >= 2: vals[mval] = rows[0][1] * 1e15
    c1 = vals.get(1); c2 = vals.get(2)
    m_works = (c1 is not None and c2 is not None and 1.90 <= (c2 / max(1e-9, c1)) <= 2.10)
    return c1, c2, m_works

def cal_nmos_w(od: Path, env: dict):
    wf = (od / "mos_cal.txt").resolve(); cir = (od / "mos_cal.cir").resolve()
    cir.write_text(f'''* sg13_lv_nmos gm calibration (Vdd=1.2V)
.lib "{MD/"cornerMOSlv.lib"}" mos_tt
.temp 27
X1 d g 0 0 sg13_lv_nmos w=40u l=0.13u ng=8 m=1
Vds d 0 1.2
Vgs g 0 0.6
.control
set wr_singlescale
dc Vgs 0.45 0.90 0.01
let id1 = -i(Vds)
let gm1 = deriv(id1)
wrdata {wf} id1 gm1
quit
.endc
.end
''', encoding="utf-8")
    p = run_ng(cir, od, env, 45)
    raw = _num_rows(wf) if (p.returncode == 0 and wf.exists()) else []
    rows = []
    for r in raw:
        if len(r) == 3: rows.append((r[0], r[1]*1e3, r[2]*1e3))
        elif len(r) >= 4: rows.append((r[0], r[1]*1e3, r[3]*1e3))
    best = min(rows, key=lambda r: abs(r[1]-1.0)) if rows else None
    if best is None:
        return {"ok":False,"err":_tail(cir.with_suffix(".log")),"picked_w_um":40.0,"picked_ng":8}
    w_req = 40.0 * max(1.0, min(3.0, 15.0 / max(1.0, best[2])))
    ng = max(4, int(round(w_req / 5.0)))
    return {"ok":True,"vgs_1mA":round(best[0],3),"id_40u_mA":round(best[1],3),"gm_40u_mS":round(best[2],2),"picked_w_um":round(ng*5.0,1),"picked_ng":ng}

def _cap_lines(side: str, node: str, m_se: float, m_works: bool):
    if m_works:
        return f"X_{side} {node} 0 cap_cmim w=9.32u l=9.32u m={m_se:.4f}", round(m_se, 3)
    n = max(1, int(round(m_se)))
    return "\n".join(f"X_{side}_{k} {node} 0 cap_cmim w=9.32u l=9.32u" for k in range(n)), float(n)

def sim_dco(od: Path, env: dict, cap_lib: Path, cap_sec: str, corner: str, code: int, c_unit_ff: float, m_works: bool, w_um: float, ng: int, itail_mA: float):
    c_diff_ff = C_MIN_FF + code * C_LSB_FF
    m_se = max(0.5, (2.0 * c_diff_ff) / c_unit_ff)
    cp_blk, m_eff = _cap_lines("CP", "vp", m_se, m_works)
    cn_blk, _ = _cap_lines("CN", "vn", m_se, m_works)
    c_eff_diff = m_eff * c_unit_ff / 2.0
    tag = f"{corner}_c{code}_it{str(itail_mA).replace('.','p')}"
    wf = (od / f"dco_{tag}.txt").resolve(); cir = (od / f"dco_{tag}.cir").resolve()
    cir.write_text(f'''* KNEEL-130 NMOS Cross-Coupled LC-DCO (PSP103 + cap_cmim + EM tank, A-08 OPEN)
.lib "{MD/'cornerMOSlv.lib'}" {corner}
.lib "{cap_lib}" {cap_sec}
.include "{EM_SP}"
.temp 27
.options method=gear reltol=1e-3 abstol=1e-10
VDD vdd 0 1.20
X_IND vp vdd vn kneel130_dco_ind_2n0_em
{cp_blk}
{cn_blk}
X_M1 vp vn nt 0 sg13_lv_nmos w={w_um:.1f}u l=0.13u ng={ng} m=1
X_M2 vn vp nt 0 sg13_lv_nmos w={w_um:.1f}u l=0.13u ng={ng} m=1
I_TAIL nt 0 {itail_mA}m
R_ST vp vn 100k
.ic v(vp)=1.25 v(vn)=1.15
.control
set wr_singlescale
tran 10p 40n uic
let vd = v(vp) - v(vn)
wrdata {wf} vd v(vp) v(vn) v(nt)
quit
.endc
.end
''', encoding="utf-8")
    p = run_ng(cir, od, env, 120)
    if p.returncode != 0 or not wf.exists():
        return {"corner":corner,"code":code,"itail_mA":itail_mA,"status":f"ERR_RC_{p.returncode}","err":_tail(cir.with_suffix(".log"))}
    raw = _num_rows(wf)
    if not raw:
        return {"corner":corner,"code":code,"itail_mA":itail_mA,"status":"EMPTY_WF","err":_tail(cir.with_suffix(".log"))}
    arr = np.array(raw, dtype=float)
    if arr.shape[1] >= 8: t_s, vd, vp, vn, vnt = arr[:,0], arr[:,1], arr[:,3], arr[:,5], arr[:,7]
    elif arr.shape[1] >= 5: t_s, vd, vp, vn, vnt = arr[:,0], arr[:,1], arr[:,2], arr[:,3], arr[:,4]
    else: return {"corner":corner,"code":code,"itail_mA":itail_mA,"status":f"BAD_COLS_{arr.shape[1]}"}
    t_ns = t_s * 1e9; mk = (t_ns >= 25.0); ts, vs = t_ns[mk], vd[mk]
    vpp = float(np.max(vs)-np.min(vs)); vpk = float(np.max(vp[mk])); vmin = float(np.min(vp[mk])); vntm = float(np.mean(vnt[mk]))
    zc = [ts[i]+(0-vs[i])*(ts[i+1]-ts[i])/(vs[i+1]-vs[i]) for i in range(len(vs)-1) if vs[i]<=0 and vs[i+1]>0]
    fosc = float(1.0 / np.median(np.diff(zc))) if len(zc) >= 4 else 0.0
    osc = (vpp > 0.25 and 1.5 < fosc < 3.5)
    ts_i = next((float(t_ns[i]) for i in range(len(t_ns)) if abs(vd[i]) >= 0.5*(vpp/2)), None) if osc else None
    return {"corner":corner,"code":code,"itail_mA":itail_mA,"C_bank_diff_fF":round(c_eff_diff,1),"m_se":m_eff,
            "status":"OK" if osc else "NO_OSC","f_osc_GHz":round(fosc,4),"v_pp_diff_V":round(vpp,3),
            "v_pk_se_V":round(vpk,3),"v_min_se_V":round(vmin,3),"v_nt_mean_V":round(vntm,3),"t_start_ns":round(ts_i,2) if ts_i else None}

def main():
    od = Path("r10_results/dco_psp103").resolve(); od.mkdir(parents=True, exist_ok=True)
    env = setup_env(od); cap_lib = MD / "cornerCAP.lib"; cap_sec = "cap_typ"
    c1, c2, m_works = cal_cap_cmim(od, env, cap_lib, cap_sec); mc = cal_nmos_w(od, env)
    print(f"[DCO] cap_cmim m1={c1} fF m2={c2} fF m_works={m_works} | nmos_cal={mc}", flush=True)
    cu = c1 if c1 is not None else 131.92
    rows = []
    for c in (0, 5, 10, 15): rows.append(sim_dco(od, env, cap_lib, cap_sec, "mos_tt", c, cu, m_works, mc["picked_w_um"], mc["picked_ng"], 2.0))
    for it in (1.0, 1.5): rows.append(sim_dco(od, env, cap_lib, cap_sec, "mos_tt", 5, cu, m_works, mc["picked_w_um"], mc["picked_ng"], it))
    for cr in ("mos_ss", "mos_ff"):
        for c in (5, 10): rows.append(sim_dco(od, env, cap_lib, cap_sec, cr, c, cu, m_works, mc["picked_w_um"], mc["picked_ng"], 2.0))
    tt_f = [r["f_osc_GHz"] for r in rows if r["corner"]=="mos_tt" and r["itail_mA"]==2.0 and r["status"]=="OK"]
    cov = (min(tt_f) <= 2.402 and max(tt_f) >= 2.480) if tt_f else False
    out = {"assumption_id":"A-08","status":"OPEN_PENDING_HUMAN_REVIEW","fidelity":"EM_TANK_PSP103_ACTIVE_IDEAL_TAIL_PRECHECK",
           "cap_lib":"cornerCAP.lib:cap_typ","cap_unit_m1_fF":c1,"cap_unit_m2_fF":c2,"cap_m_works":m_works,
           "nmos_cal":mc,"covers_BLE_tt":cov,"runs":rows}
    (od / "dco_psp103_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    md = ["## Run #11 — Real SG13G2 PSP103 + `cap_cmim` LC-DCO Pre-Check (`A-08: OPEN`)", "",
          f"- **Fidelity:** `EM_TANK_PSP103_ACTIVE_IDEAL_TAIL_PRECHECK` | **NMOS:** `sg13_lv_nmos` `W={mc['picked_w_um']}u/L=0.13u (ng={mc['picked_ng']})`, `Vdd=1.20 V`",
          f"- **`cap_cmim` (9.32×9.32 µm):** `m1={c1}` fF, `m2={c2}` fF, `m_works={m_works}` | **`nmos_cal.ok`:** `{mc['ok']}` | **Covers BLE (TT, 2 mA):** `{cov}`", "",
          "| Corner | `I_tail` | Code | `C_bank_diff` | `f_osc` (GHz) | `V_pp,diff` | `V_min..pk,SE` | `V_nt` | `t_start` | Status |",
          "| :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | :--- |"]
    for r in rows:
        sw = f"{r.get('v_min_se_V','-')}..{r.get('v_pk_se_V','-')}" if "v_pk_se_V" in r else "-"
        st = r["status"] if r["status"] == "OK" else f"{r['status']} ({r.get('err','')[:45]})"
        md.append(f"| `{r['corner']}` | {r['itail_mA']} mA | {r['code']} | {r.get('C_bank_diff_fF','-')} fF | {r.get('f_osc_GHz','-')} | {r.get('v_pp_diff_V','-')} | {sw} | {r.get('v_nt_mean_V','-')} | {r.get('t_start_ns','-')} | `{st}` |")
    (od / "dco_psp103_summary.md").write_text("\n".join(md)+"\n", encoding="utf-8")
    shutil.copy2(od / "dco_psp103_summary.md", od.parent / "dco_psp103_summary.md")
    if tt_f:
        tc = [(r["code"], r["f_osc_GHz"]) for r in rows if r["corner"]=="mos_tt" and r["itail_mA"]==2.0 and r["status"]=="OK"]
        fig, ax = plt.subplots(figsize=(6.2, 3.8), dpi=140)
        ax.plot([x[0] for x in tc], [x[1] for x in tc], "o-", label="mos_tt (PSP103, 2.0 mA)")
        ax.axhspan(2.402, 2.480, color="green", alpha=0.18, label="BLE 2.402-2.480 GHz")
        ax.set_xlabel("4-bit Code"); ax.set_ylabel("f_osc (GHz)"); ax.grid(True, alpha=0.3); ax.legend()
        ax.set_title("KNEEL-130 PSP103 + cap_cmim LC-DCO (A-08 OPEN)"); fig.tight_layout(); fig.savefig(od/"dco_psp103_tuning.png"); plt.close(fig)

if __name__ == "__main__": main()
