#!/usr/bin/env python3
"""Run #12 SG13G2 PSP103 + cap_cmim LC-DCO PVT & MOS-tail sweep on provisional palace:L2_tight tank (A-08 OPEN)."""
from __future__ import annotations
import json, os, shutil, subprocess
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

MD = Path("/foss/pdks/ihp-sg13g2/libs.tech/ngspice/models")
ND = Path("/foss/pdks/ihp-sg13g2/libs.tech/ngspice")
EM_SP = Path("silicon/macros/kneel130_dco_ind_2n0/r10_diag/kneel130_dco_ind_2n0_em.spice").resolve()
C_MIN_FF, C_MAX_FF = 1537.9, 2527.3  # provisional palace:L2_tight Run #9 budget (A-08 OPEN)
C_LSB_FF = (C_MAX_FF - C_MIN_FF) / 15.0
W_CORE_UM, NG_CORE = 65.0, 13        # fixed from Run #11 nmos_cal

def setup_env(od: Path):
    env = dict(os.environ)
    for nm in ("spinit", ".spiceinit"):
        p = ND / nm
        if p.exists():
            shutil.copy2(p, od / ".spiceinit"); break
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
    return " | ".join(lns[-3:])[:140]

def cal_cap_corners(od: Path, env: dict, cap_lib: Path):
    out = {}
    for sec in ("cap_bcs", "cap_typ", "cap_wcs"):
        wf = (od / f"cap_{sec}.txt").resolve(); cir = (od / f"cap_{sec}.cir").resolve()
        cir.write_text(f'''* cap_cmim 9.32u x 9.32u ({sec})
.lib "{cap_lib}" {sec}
.temp 27
X_C p 0 cap_cmim w=9.32u l=9.32u m=1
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
        out[sec] = round(rows[0][1] * 1e15, 4) if (rows and len(rows[0]) >= 2) else None
    return out

def sim_dco(od: Path, env: dict, cap_lib: Path, mos_sec: str, cap_sec: str, temp_c: float,
            code: int, c_unit_typ_ff: float, iref_mA: float, use_mos_tail: bool):
    # Physical layout multiplicity m_se is fixed from typ unit cap so cap_bcs/cap_wcs shift C realistically
    c_nom_diff_ff = C_MIN_FF + code * C_LSB_FF
    m_se = max(0.5, (2.0 * c_nom_diff_ff) / c_unit_typ_ff)
    t_tag = f"m{int(temp_c)}" if temp_c < 0 else f"p{int(temp_c)}"
    tail_tag = "mt" if use_mos_tail else "id"
    ir_tag = str(iref_mA).replace(".", "p")
    tag = f"{mos_sec}_{cap_sec}_{t_tag}_{tail_tag}_r{ir_tag}_c{code}"
    wf = (od / f"dco_{tag}.txt").resolve(); cir = (od / f"dco_{tag}.cir").resolve()
    if use_mos_tail:
        tail_blk = f'''I_REF vdd nb {iref_mA:.4f}m
X_MREF nb nb 0 0 sg13_lv_nmos w=40.0u l=0.50u ng=8 m=1
X_MTAIL ntd nb 0 0 sg13_lv_nmos w=160.0u l=0.50u ng=32 m=1
V_TS nt ntd 0
C_NB nb 0 1p'''
        ic_blk = ".ic v(vp)=1.25 v(vn)=1.15 v(nb)=0.60 v(nt)=0.65"
        it_nom = round(4.0 * iref_mA, 2)
    else:
        tail_blk = f'''I_TAIL ntd 0 {4.0*iref_mA:.4f}m
V_TS nt ntd 0
V_NBD nb 0 0'''
        ic_blk = ".ic v(vp)=1.25 v(vn)=1.15"
        it_nom = round(4.0 * iref_mA, 2)
    cir.write_text(f'''* KNEEL-130 NMOS LC-DCO PVT ({tag}, A-08 OPEN)
.lib "{MD/'cornerMOSlv.lib'}" {mos_sec}
.lib "{cap_lib}" {cap_sec}
.include "{EM_SP}"
.temp {temp_c}
.options method=gear reltol=1e-3 abstol=1e-10
VDD vdd 0 1.20
X_IND vp vdd vn kneel130_dco_ind_2n0_em
X_CP vp 0 cap_cmim w=9.32u l=9.32u m={m_se:.4f}
X_CN vn 0 cap_cmim w=9.32u l=9.32u m={m_se:.4f}
X_M1 vp vn nt 0 sg13_lv_nmos w={W_CORE_UM:.1f}u l=0.13u ng={NG_CORE} m=1
X_M2 vn vp nt 0 sg13_lv_nmos w={W_CORE_UM:.1f}u l=0.13u ng={NG_CORE} m=1
{tail_blk}
R_ST vp vn 100k
{ic_blk}
.control
set wr_singlescale
tran 10p 40n uic
let vd = v(vp) - v(vn)
let itm = i(V_TS)
wrdata {wf} vd v(vp) v(vn) v(nt) v(nb) itm
quit
.endc
.end
''', encoding="utf-8")
    p = run_ng(cir, od, env, 120)
    base = {"mos":mos_sec,"cap":cap_sec,"temp_C":temp_c,"tail":"MOS" if use_mos_tail else "IDEAL",
            "it_nom_mA":it_nom,"code":code,"m_se":round(m_se,3)}
    if p.returncode != 0 or not wf.exists():
        return {**base, "status":f"ERR_RC_{p.returncode}", "err":_tail(cir.with_suffix(".log"))}
    raw = _num_rows(wf)
    if not raw: return {**base, "status":"EMPTY_WF", "err":_tail(cir.with_suffix(".log"))}
    arr = np.array(raw, dtype=float)
    if arr.shape[1] >= 12: t_s, vd, vp, vn, vnt, vnb, itm = arr[:,0], arr[:,1], arr[:,3], arr[:,5], arr[:,7], arr[:,9], arr[:,11]
    elif arr.shape[1] >= 7: t_s, vd, vp, vn, vnt, vnb, itm = arr[:,0], arr[:,1], arr[:,2], arr[:,3], arr[:,4], arr[:,5], arr[:,6]
    else: return {**base, "status":f"BAD_COLS_{arr.shape[1]}"}
    t_ns = t_s * 1e9; mk = (t_ns >= 25.0); ts, vs = t_ns[mk], vd[mk]
    vpp = float(np.max(vs)-np.min(vs)); vpk = float(np.max(vp[mk])); vmin = float(np.min(vp[mk]))
    vntm = float(np.mean(vnt[mk])); vnbm = float(np.mean(vnb[mk])); itm_mA = float(np.mean(itm[mk]) * 1e3)
    zc = [ts[i]+(0-vs[i])*(ts[i+1]-ts[i])/(vs[i+1]-vs[i]) for i in range(len(vs)-1) if vs[i]<=0 and vs[i+1]>0]
    fosc = float(1.0 / np.median(np.diff(zc))) if len(zc) >= 4 else 0.0
    osc = (vpp > 0.20 and 1.2 < fosc < 4.0)
    ts_i = next((float(t_ns[i]) for i in range(len(t_ns)) if abs(vd[i]) >= 0.5*(vpp/2)), None) if osc else None
    return {**base, "status":"OK" if osc else "NO_OSC", "f_osc_GHz":round(fosc,4),
            "v_pp_diff_V":round(vpp,3), "v_pk_se_V":round(vpk,3), "v_min_se_V":round(vmin,3),
            "v_nt_V":round(vntm,3), "v_nb_V":round(vnbm,3), "it_real_mA":round(itm_mA,3),
            "p_core_mW":round(1.20*itm_mA,2), "t_start_ns":round(ts_i,2) if ts_i else None}

def main():
    od = Path("r10_results/dco_psp103").resolve(); od.mkdir(parents=True, exist_ok=True)
    env = setup_env(od); cap_lib = MD / "cornerCAP.lib"
    cc = cal_cap_corners(od, env, cap_lib)
    c_typ = cc["cap_typ"] if cc.get("cap_typ") else 131.785
    c_bcs = cc["cap_bcs"] if cc.get("cap_bcs") else c_typ
    c_wcs = cc["cap_wcs"] if cc.get("cap_wcs") else c_typ
    lo_cap = "cap_bcs" if c_bcs <= c_wcs else "cap_wcs"
    hi_cap = "cap_wcs" if c_bcs <= c_wcs else "cap_bcs"
    print(f"[DCO] cap_cmim corners={cc} | lo={lo_cap} hi={hi_cap}", flush=True)

    plan = [
        ("mos_tt", "cap_typ", 27, 5, 0.375, False),
        ("mos_tt", "cap_typ", 27, 5, 0.500, False),
        ("mos_tt", "cap_typ", 27, 0, 0.375, True),
        ("mos_tt", "cap_typ", 27, 5, 0.375, True),
        ("mos_tt", "cap_typ", 27, 10, 0.375, True),
        ("mos_tt", "cap_typ", 27, 15, 0.375, True),
        ("mos_tt", "cap_typ", 27, 0, 0.500, True),
        ("mos_tt", "cap_typ", 27, 5, 0.500, True),
        ("mos_tt", "cap_typ", 27, 10, 0.500, True),
        ("mos_tt", "cap_typ", 27, 15, 0.500, True),
        ("mos_tt", "cap_typ", 37, 5, 0.375, True),
        ("mos_tt", "cap_typ", 37, 10, 0.375, True),
        ("mos_ff", lo_cap, -10, 0, 0.375, True),
        ("mos_ff", lo_cap, -10, 15, 0.375, True),
        ("mos_ss", hi_cap, 85, 0, 0.375, True),
        ("mos_ss", hi_cap, 85, 15, 0.375, True),
        ("mos_ff", hi_cap, -10, 0, 0.375, True),
        ("mos_ss", lo_cap, 85, 15, 0.375, True),
        ("mos_ss", hi_cap, 85, 0, 0.500, True),
    ]
    rows = [sim_dco(od, env, cap_lib, *cfg[:3], cfg[3], c_typ, cfg[4], cfg[5]) for cfg in plan]
    c0_hi = [r["f_osc_GHz"] for r in rows if r["tail"]=="MOS" and r["cap"]==hi_cap and r["code"]==0 and r["status"]=="OK"]
    c15_lo = [r["f_osc_GHz"] for r in rows if r["tail"]=="MOS" and r["cap"]==lo_cap and r["code"]==15 and r["status"]=="OK"]
    wc_fmin = max(c15_lo) if c15_lo else None  # highest Code-15 freq across lo_cap PVT (must be <= 2.402)
    wc_fmax = min(c0_hi) if c0_hi else None    # lowest Code-0 freq across hi_cap PVT (must be >= 2.480)
    ble_pvt_ok = (wc_fmin is not None and wc_fmax is not None and wc_fmin <= 2.402 and wc_fmax >= 2.480)
    out = {"assumption_id":"A-08","status":"OPEN_PENDING_HUMAN_REVIEW","fidelity":"EM_TANK_PSP103_MOS_TAIL_PVT_PRECHECK",
           "cap_corners_fF":cc,"lo_cap":lo_cap,"hi_cap":hi_cap,
           "cap_spread_bcs_pct":round((c_bcs/c_typ-1)*100,2),"cap_spread_wcs_pct":round((c_wcs/c_typ-1)*100,2),
           "wc_code15_loCap_max_GHz":wc_fmin,"wc_code0_hiCap_min_GHz":wc_fmax,"ble_pvt_covered":ble_pvt_ok,"runs":rows}
    (od / "dco_psp103_summary.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    md = ["## Run #12 — PSP103 + `cap_cmim` LC-DCO PVT & MOS-Tail Sweep (`A-08: OPEN`)", "",
          f"- **`cap_cmim` (9.32×9.32 µm):** `bcs={c_bcs}` fF (`{out['cap_spread_bcs_pct']:+.2f}%`), `typ={c_typ}` fF, `wcs={c_wcs}` fF (`{out['cap_spread_wcs_pct']:+.2f}%`) | `lo={lo_cap}`, `hi={hi_cap}`",
          f"- **BLE PVT Coverage (MOS tail, 2.402–2.480 GHz):** `wc_Code15(loCap)={wc_fmin}` GHz (`<=2.402`), `wc_Code0(hiCap)={wc_fmax}` GHz (`>=2.480`) → **`{ble_pvt_ok}`**", "",
          "| MOS | CAP | T(°C) | Tail | `I_nom→real` | Code | `f_osc` | `V_pp` | `V_min..pk,SE` | `V_nt/nb` | `P_core` | `t_st` | Status |",
          "| :--- | :--- | ---: | :--- | :---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: | :--- |"]
    for r in rows:
        if r["status"] == "OK":
            sw = f"{r['v_min_se_V']}..{r['v_pk_se_V']}"; vn = f"{r['v_nt_V']}/{r['v_nb_V']}"
            ir = f"{r['it_nom_mA']}→{r['it_real_mA']}mA"
            md.append(f"| `{r['mos']}` | `{r['cap']}` | {r['temp_C']} | {r['tail']} | {ir} | {r['code']} | {r['f_osc_GHz']:.4f} | {r['v_pp_diff_V']} | {sw} | {vn} | {r['p_core_mW']} mW | {r['t_start_ns']} | `OK` |")
        else:
            md.append(f"| `{r['mos']}` | `{r['cap']}` | {r['temp_C']} | {r['tail']} | {r['it_nom_mA']}mA | {r['code']} | - | - | - | - | - | - | `{r['status']}` |")
    (od / "dco_psp103_summary.md").write_text("\n".join(md)+"\n", encoding="utf-8")
    shutil.copy2(od / "dco_psp103_summary.md", od.parent / "dco_psp103_summary.md")
    fig, ax = plt.subplots(figsize=(6.8, 4.1), dpi=140)
    for ir, lbl in ((0.375, "TT 27C MOS-tail ~1.5mA"), (0.500, "TT 27C MOS-tail ~2.0mA")):
        pts = [(r["code"], r["f_osc_GHz"]) for r in rows if r["tail"]=="MOS" and r["mos"]=="mos_tt" and r["cap"]=="cap_typ" and r["temp_C"]==27 and abs(r["it_nom_mA"]-4*ir)<0.05 and r["status"]=="OK"]
        if pts: ax.plot([p[0] for p in pts], [p[1] for p in pts], "o-", label=lbl)
    for mos, cap, tc, mk, lbl in (("mos_ff",lo_cap,-10,"^","FF loCap -10C"),("mos_ss",hi_cap,85,"s","SS hiCap 85C")):
        pts = [(r["code"], r["f_osc_GHz"]) for r in rows if r["tail"]=="MOS" and r["mos"]==mos and r["cap"]==cap and r["temp_C"]==tc and abs(r["it_nom_mA"]-1.5)<0.05 and r["status"]=="OK"]
        if pts: ax.plot([p[0] for p in pts], [p[1] for p in pts], mk+"--", label=lbl)
    ax.axhspan(2.402, 2.480, color="green", alpha=0.18, label="BLE 2.402-2.480 GHz")
    ax.set_xlabel("4-bit Code"); ax.set_ylabel("f_osc (GHz)"); ax.grid(True, alpha=0.3); ax.legend(fontsize=8)
    ax.set_title("KNEEL-130 PSP103 + cap_cmim PVT Tuning (A-08 OPEN)"); fig.tight_layout(); fig.savefig(od/"dco_psp103_pvt_tuning.png"); plt.close(fig)

if __name__ == "__main__": main()
