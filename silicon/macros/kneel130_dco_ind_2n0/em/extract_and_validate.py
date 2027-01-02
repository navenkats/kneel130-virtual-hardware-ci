#!/usr/bin/env python3
"""KNEEL-130 Macro #2: L/Q/R/SRF extraction, snp2le fit & ngspice validation."""
from __future__ import annotations
import argparse, json, math, re, shutil, subprocess, sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BLE_FREQS_GHZ = (2.402, 2.440, 2.480)

def read_s3p(path: Path) -> Tuple[np.ndarray, np.ndarray, float]:
    try:
        import skrf as rf; ntw = rf.Network(str(path)); return ntw.f/1e9, ntw.s, float(np.real(ntw.z0[0,0]))
    except Exception:
        toks: List[float] = []; fs, fmt, z0 = 1.0, "RI", 50.0
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = raw.split("!")[0].strip()
            if not ln: continue
            if ln.startswith("#"):
                ps = ln[1:].upper().split()
                if "HZ" in ps and "GHZ" not in ps and "MHZ" not in ps: fs = 1e-9
                elif "MHZ" in ps: fs = 1e-3
                elif "KHZ" in ps: fs = 1e-6
                for c in ("RI","MA","DB"):
                    if c in ps: fmt = c
                if "R" in ps: z0 = float(ps[ps.index("R")+1])
                continue
            toks.extend(float(x) for x in ln.split())
        arr = np.array(toks, dtype=float).reshape(-1, 19); fg = arr[:,0]*fs; d = arr[:,1:].reshape(-1,3,3,2)
        s = (d[...,0]+1j*d[...,1]) if fmt=="RI" else (d[...,0]*np.exp(1j*np.deg2rad(d[...,1])) if fmt=="MA" else (10.0**(d[...,0]/20.0))*np.exp(1j*np.deg2rad(d[...,1])))
        return fg, s, z0

def s_to_z(s: np.ndarray, z0: float) -> np.ndarray:
    eye = np.eye(3, dtype=complex); z = np.zeros_like(s, dtype=complex)
    for k in range(s.shape[0]):
        den = eye - s[k]
        if np.linalg.cond(den) > 1e12: den = den + 1e-12*eye
        z[k] = z0 * (eye + s[k]) @ np.linalg.inv(den)
    return z

def s3p_to_s2p_ct_floating(s3: np.ndarray) -> np.ndarray:
    s2 = np.zeros((s3.shape[0],2,2), dtype=complex); idx = (0,2)
    for k in range(s3.shape[0]):
        den = 1.0 - s3[k,1,1]; den = den if abs(den)>=1e-12 else 1e-12+0j
        for io, ii in enumerate(idx):
            for jo, ji in enumerate(idx): s2[k,io,jo] = s3[k,ii,ji] + (s3[k,ii,1]*s3[k,1,ji])/den
    return s2

def write_s2p(fg: np.ndarray, s2: np.ndarray, path: Path, z0: float = 50.0) -> None:
    with path.open("w", encoding="utf-8") as fh:
        fh.write(f"! Reduced 2-port (CT float; P, N)\n# GHz S RI R {z0:.1f}\n")
        for k, f in enumerate(fg): fh.write(f"{f:.8f} " + " ".join(f"{x.real:.8e} {x.imag:.8e}" for x in (s2[k,0,0],s2[k,1,0],s2[k,0,1],s2[k,1,1])) + "\n")

def extract_metrics(fg: np.ndarray, s3: np.ndarray, z0: float) -> Dict[str, Any]:
    w = 2.0*np.pi*fg*1e9; z3 = s_to_z(s3, z0)
    svm = np.array([np.linalg.svd(s3[k], compute_uv=False)[0] for k in range(len(fg))])
    rec = float(np.max(np.abs(s3 - np.transpose(s3,(0,2,1))))); sym = float(np.max(np.abs(s3[:,0,0]-s3[:,2,2])))
    zd_fl = z3[:,0,0]+z3[:,2,2]-z3[:,0,2]-z3[:,2,0]; zd_gnd = np.zeros(len(fg), dtype=complex); eye3 = np.eye(3, dtype=complex)
    for k in range(len(fg)):
        y2 = np.linalg.inv(z3[k]+1e-12*eye3)[np.ix_([0,2],[0,2])]; z2 = np.linalg.inv(y2+1e-12*np.eye(2))
        zd_gnd[k] = z2[0,0]+z2[1,1]-z2[0,1]-z2[1,0]
    def _sum(zd: np.ndarray) -> Dict[str, Any]:
        rs, xs = np.real(zd), np.imag(zd); lnH = (xs/w)*1e9
        with np.errstate(divide="ignore", invalid="ignore"): q = np.where(np.abs(rs)>1e-9, xs/rs, 0.0)
        srf = None
        for k in range(len(fg)-1):
            if xs[k]>0 and xs[k+1]<=0: srf = float(fg[k]+(xs[k]/(xs[k]-xs[k+1]))*(fg[k+1]-fg[k])); break
        mask = (fg>=0.2) & ((fg<srf) if srf else True) & (q>0)
        iq = int(np.argmax(np.where(mask, q, -1.0))) if np.any(mask) else 0
        pq, pqf = (float(q[iq]), float(fg[iq])) if np.any(mask) else (0.0, 0.0)
        pts = {f"{fb:.3f}GHz":{"L_nH":round(float(np.interp(fb,fg,lnH)),4),"R_s_ohm":round(float(np.interp(fb,fg,rs)),4),"Q":round(float(np.interp(fb,fg,q)),3)} for fb in BLE_FREQS_GHZ}
        cp = round((1.0/(((2*math.pi*srf*1e9)**2)*(pts["2.440GHz"]["L_nH"]*1e-9)))*1e15, 2) if (srf and pts["2.440GHz"]["L_nH"]>0) else None
        return {"R_dc_lowest_freq_ohm":round(float(rs[0]),4),"L_lowest_freq_nH":round(float(lnH[0]),4),"ble_points":pts,"peak_Q":round(pq,3),"peak_Q_GHz":round(pqf,3),"srf_GHz":round(srf,3) if srf else None,"implied_C_par_fF":cp,"_curves":{"r_s":rs,"l_nH":lnH,"q":q,"z_diff":zd}}
    return {"f_min_GHz":round(float(fg[0]),4),"f_max_GHz":round(float(fg[-1]),4),"n_pts":len(fg),"sigma_max_S":round(float(np.max(svm)),5),"passive":bool(np.max(svm)<=1.005),"reciprocity_max_err":round(rec,6),"pn_symmetry_max_dS11":round(sym,6),"ct_floating":_sum(zd_fl),"ct_grounded":_sum(zd_gnd)}

def strip_curves(d: Dict[str, Any]) -> Dict[str, Any]:
    return {k: (strip_curves(v) if isinstance(v, dict) else v) for k, v in d.items() if k != "_curves"}

def check_physics_validity(m: Dict[str, Any]) -> Dict[str, Any]:
    bp = m["ct_floating"]["ble_points"]["2.440GHz"]
    chk = {"passive":bool(m["passive"]),"reciprocity_le_0p01":bool(m["reciprocity_max_err"]<=0.01),"sym_dS11_le_0p05":bool(m["pn_symmetry_max_dS11"]<=0.05),"L_in_0p5_5nH":bool(0.5<=bp["L_nH"]<=5.0),"Q_gt_0":bool(bp["Q"]>0.0)}
    return {"valid": all(chk.values()), "checks": chk}

def run_snp2le_fit(s3p: Path, fg: np.ndarray, s3: np.ndarray, z0: float, od: Path, zem: Optional[np.ndarray] = None) -> Dict[str, Any]:
    od.mkdir(parents=True, exist_ok=True); sp = od / "kneel130_dco_ind_2n0_em.spice"; s2p = od / "kneel130_dco_ind_2n0_ct_float.s2p"
    write_s2p(fg, s3p_to_s2p_ct_floating(s3), s2p, z0)
    bc = [shutil.which("snp2le")] if shutil.which("snp2le") else [sys.executable, "-m", "snp2le"]
    logs: List[str] = []; list_txt = ""; help_txt = ""
    for lb, sub in (("list-structures",["-b","list-structures"]),("convert-help",["-b","convert","-h"])):
        try:
            q = subprocess.run(bc+sub, capture_output=True, text=True, timeout=30, check=False)
            logs.append(f"=== {lb} rc={q.returncode} ===\n{q.stdout}\n{q.stderr}")
            if lb=="list-structures": list_txt = (q.stdout+"\n"+q.stderr).lower()
            else: help_txt = (q.stdout+"\n"+q.stderr).lower()
        except Exception as ex: logs.append(f"=== {lb} EXC ===\n{ex}")
    fmt_args = ["--format","ngspice"] if "--format" in help_txt else (["-f","ngspice"] if " -f," in help_txt else [])
    cands: List[Tuple[str, List[str]]] = []
    for st in ("inductor-ct","inductor-pi-ct","inductor-3p"):
        if st in list_txt:
            cands.append((st, bc+["-b","convert",str(s3p),"--mode","structure","--structure",st]+fmt_args))
            if st == "inductor-ct" and "--segments" in help_txt:
                cands.append(("inductor-ct-seg2", bc+["-b","convert",str(s3p),"--mode","structure","--structure",st,"--segments","2"]+fmt_args))
            if st == "inductor-ct" and "--segments" in help_txt and "--peak-q-weight" in help_txt:
                cands.append(("inductor-ct-seg2-pq", bc+["-b","convert",str(s3p),"--mode","structure","--structure",st,"--segments","2","--peak-q-weight"]+fmt_args))
    for st in ("inductor-pi","inductor-wideband","inductor-single"):
        if st in list_txt: cands.append((st, bc+["-b","convert",str(s2p),"--mode","structure","--structure",st]+fmt_args))
    cands += [("auto-s2p", bc+["-b","convert",str(s2p)]+fmt_args), ("auto-s3p", bc+["-b","convert",str(s3p)]+fmt_args)]
    tried: List[Dict[str, Any]] = []; best: Optional[Tuple[float, str, Path]] = None
    for tag, base_cmd in cands:
        cand_sp = od / f"cand_{tag}.spice"; cmd = base_cmd + ["-o", str(cand_sp)]
        try:
            if cand_sp.exists(): cand_sp.unlink()
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
            logs.append(f"=== {tag} rc={p.returncode} cmd={' '.join(cmd)} ===\n{p.stdout}\n{p.stderr}")
            if p.returncode==0 and cand_sp.exists() and cand_sp.stat().st_size>80 and ".subckt" in cand_sp.read_text(encoding="utf-8", errors="replace").lower():
                score = 999.0
                if zem is not None and shutil.which("ngspice"):
                    vr = validate_spice_in_ngspice(cand_sp, fg, zem, od/f"val_{tag}", save_plot=False)
                    score = float(vr.get("rel_z_rmse_fit_band_pct", 999.0)) if vr.get("status")=="OK" else 999.0
                    tried.append({"tag":tag,"rmse_fit_pct":vr.get("rel_z_rmse_fit_band_pct"),"rmse_full_pct":vr.get("rel_z_rmse_pct"),"dL_2p44GHz_pct":vr.get("dL_2p44GHz_pct"),"dR_2p44GHz_pct":vr.get("dR_2p44GHz_pct")})
                else: tried.append({"tag":tag,"rmse_fit_pct":None})
                if best is None or score < best[0]: best = (score, tag, cand_sp)
                if zem is None or not tag.startswith("inductor-ct"): break
        except Exception as ex: logs.append(f"=== {tag} EXC ===\n{ex}")
    (od/"snp2le_fit.log").write_text("\n\n".join(logs), encoding="utf-8")
    if best is None: return {"source_s3p":str(s3p),"status":"FAILED","spice_model_path":None,"model_type":None,"candidates_tried":tried}
    _stxt = best[2].read_text(encoding="utf-8", errors="replace")
    _sm = re.search(r"^\s*\.subckt\s+(\S+)", _stxt, re.I | re.M)
    if _sm and _sm.group(1) != "kneel130_dco_ind_2n0_em":
        _oldn = _sm.group(1)
        _stxt = re.sub(rf"(?i)^(\s*\.(?:subckt|ends)\s+){re.escape(_oldn)}\b", r"\g<1>kneel130_dco_ind_2n0_em", _stxt, flags=re.M)
        _stxt = _stxt.replace(f"* {_oldn} -", "* kneel130_dco_ind_2n0_em -")
    sp.write_text(_stxt, encoding="utf-8", newline="\n")
    return {"source_s3p":str(s3p),"status":"OK","model_type":best[1],"spice_model_path":str(sp),"candidates_tried":tried}

def _resolve_ct_pins(sp_text: str, pts: List[str]) -> Tuple[int, int, Optional[int]]:
    pm = {p.upper(): i for i, p in enumerate(pts)}; cti: Optional[int] = None
    cm = re.search(r"center\s+tap\s+([A-Za-z0-9_]+)", sp_text, re.I)
    if cm and cm.group(1).upper() in pm: cti = pm[cm.group(1).upper()]
    elif "CT" in pm: cti = pm["CT"]
    elif len(pts) == 3: cti = 1
    nc = [i for i, p in enumerate(pts) if i != cti and p.upper() not in ("0","GND","SUB","REF")]
    pi = next((pm[k] for k in ("P","P1","1") if k in pm and pm[k] != cti), nc[0])
    ni = next((pm[k] for k in ("N","P3","3") if k in pm and pm[k] != cti and pm[k] != pi), next((i for i in nc if i != pi), nc[-1]))
    return pi, ni, cti

def validate_spice_in_ngspice(sp: Path, fg: np.ndarray, zem: np.ndarray, od: Path, save_plot: bool = True) -> Dict[str, Any]:
    if not shutil.which("ngspice") or not sp.exists(): return {"status":"SKIPPED_NO_NGSPICE"}
    od.mkdir(parents=True, exist_ok=True); stxt = sp.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^\s*\.subckt\s+(\S+)\s+([^\r\n]+)", stxt, re.I|re.M)
    if not m: return {"status":"FAILED_NO_SUBCKT_HEADER"}
    sn, pts = m.group(1), m.group(2).split(); pi, ni, cti = _resolve_ct_pins(stxt, pts)
    nd = ["0" if p.upper() in ("0","GND","SUB","REF") else f"n_aux_{i}" for i, p in enumerate(pts)]
    nd[pi], nd[ni] = "n_p", "n_n"; ct_fix = ""
    if cti is not None: nd[cti] = "n_ct"; ct_fix = "R_CT_FLOAT n_ct 0 1G\n"
    pmap = {pts[i]: nd[i] for i in range(len(pts))}; cir = od/"validate_snp2le.cir"; wf = od/"validate_zdiff.txt"
    cir.write_text(f'* Validate {sn} (balanced diff, CT float)\n.include "{sp}"\nX_IND {" ".join(nd)} {sn}\n{ct_fix}R_BP n_p 0 1G\nR_BN n_n 0 1G\nI_DIFF n_n n_p DC 0 AC 1.0\n.ac lin {len(fg)} {max(1e6,fg[0]*1e9):.3e} {fg[-1]*1e9:.3e}\n.control\nrun\nlet zd = v(n_p) - v(n_n)\nset wr_vecnames\nset wr_singlescale\nwrdata {wf} real(zd) imag(zd)\nquit\n.endc\n.end\n', encoding="utf-8")
    p = subprocess.run(["ngspice","-b",str(cir)], capture_output=True, text=True, timeout=120, check=False)
    (od/"validate_ngspice.log").write_text(p.stdout+"\n"+p.stderr, encoding="utf-8")
    if p.returncode!=0 or not wf.exists(): return {"status":f"FAILED_NGSPICE_RC_{p.returncode}","subckt":sn,"pin_map":pmap}
    arr = np.array([[float(x) for x in ln.split()[:3]] for ln in wf.read_text().splitlines()[1:] if len(ln.split())>=3], dtype=float)
    fsg, zsp = arr[:,0]/1e9, arr[:,1]+1j*arr[:,2]; wsp = 2*np.pi*fsg*1e9
    lsp, rsp = (np.imag(zsp)/wsp)*1e9, np.real(zsp); qsp = np.where(np.abs(rsp)>1e-9, np.imag(zsp)/rsp, 0.0)
    lem, rem = (np.imag(zem)/(2*np.pi*fg*1e9))*1e9, np.real(zem); qem = np.where(np.abs(rem)>1e-9, np.imag(zem)/rem, 0.0)
    zsi = np.interp(fg,fsg,np.real(zsp))+1j*np.interp(fg,fsg,np.imag(zsp))
    ra = float(np.sqrt(np.mean(np.abs(zsi-zem)**2))/max(1e-9,float(np.sqrt(np.mean(np.abs(zem)**2)))))*100.0
    xs = np.imag(zem); si = next((k for k in range(len(fg)-1) if xs[k]>0 and xs[k+1]<=0), None)
    fh = min(20.0, 0.9*float(fg[si])) if si is not None else min(15.0, float(fg[-1])); mk = (fg <= fh)
    rf = float(np.sqrt(np.mean(np.abs(zsi[mk]-zem[mk])**2))/max(1e-9,float(np.sqrt(np.mean(np.abs(zem[mk])**2)))))*100.0 if np.any(mk) else ra
    le, re0 = float(np.interp(2.44,fg,lem)), float(np.interp(2.44,fg,rem))
    ls, rs0, qs0 = float(np.interp(2.44,fsg,lsp)), float(np.interp(2.44,fsg,rsp)), float(np.interp(2.44,fsg,qsp))
    dl, dr = (ls-le)/max(1e-9,abs(le))*100.0, (rs0-re0)/max(1e-9,abs(re0))*100.0
    if save_plot:
        fig, ax = plt.subplots(1,3,figsize=(13.5,4.0),dpi=140)
        for a, ye, ys, t in ((ax[0],lem,lsp,"L_diff (nH)"),(ax[1],qem,qsp,"Q_diff"),(ax[2],rem,rsp,"R_s (Ohm)")):
            a.plot(fg,ye,label="EM raw",lw=2); a.plot(fsg,ys,"--",label="snp2le SPICE (bal)",lw=1.5); a.set_title(t); a.set_xlabel("GHz"); a.grid(True,alpha=0.3); a.legend()
        fig.suptitle(f"snp2le Validation ({sn}, BALANCED) RMSE_fit={rf:.2f}% (<={fh:.1f}G) dL={dl:+.2f}% dR={dr:+.2f}%"); fig.tight_layout(); fig.savefig(od/"em_snp2le_validation.png"); plt.close(fig)
    return {"status":"OK","drive":"balanced_diff_ct_float","subckt":sn,"ports":pts,"pin_map":pmap,"rel_z_rmse_pct":round(ra,3),"rel_z_rmse_fit_band_pct":round(rf,3),"fit_band_hi_GHz":round(fh,2),"dL_2p44GHz_pct":round(dl,3),"dR_2p44GHz_pct":round(dr,3),"model_L_2p44GHz_nH":round(ls,4),"model_R_2p44GHz_ohm":round(rs0,4),"model_Q_2p44GHz":round(qs0,3)}


def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--palace-dir", default="em_a08_results/palace"); ap.add_argument("--openems-dir", default="em_a08_results/openems"); ap.add_argument("--out", default="em_a08_results/analysis"); args = ap.parse_args()
    od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True); runs = []
    for sol, rt in (("palace",Path(args.palace_dir)),("openems",Path(args.openems_dir))):
        if not rt.exists(): continue
        s3p_list = sorted(rt.glob("*/kneel130_dco_ind_2n0_*.s3p")) or sorted(rt.glob("*/*.s3p"))
        for s3p in s3p_list:
            fg, s3, z0 = read_s3p(s3p); mt = extract_metrics(fg, s3, z0); pv = check_physics_validity(mt)
            runs.append({"solver":sol,"level":s3p.parent.name,"s3p":str(s3p),"f_ghz":fg,"s3":s3,"z0":z0,"metrics":mt,"physics_gate":pv})
    if not runs: print("ERROR: No .s3p files found.", file=sys.stderr); return 1
    fig, ax = plt.subplots(1,3,figsize=(14.0,4.2),dpi=140)
    for r in runs:
        lbl=f"{r['solver']}:{r['level']}"+("" if r["physics_gate"]["valid"] else " [REJ]"); c=r["metrics"]["ct_floating"]["_curves"]
        ax[0].plot(r["f_ghz"],c["l_nH"],label=lbl); ax[1].plot(r["f_ghz"],c["q"],label=lbl); ax[2].plot(r["f_ghz"],c["r_s"],label=lbl)
    for a, t in zip(ax,("Differential L (nH)","Differential Q","Series R_s (Ohm)")): a.axvline(2.44,color="gray",ls=":"); a.set_title(t); a.set_xlabel("GHz"); a.grid(True,alpha=0.3); a.legend(fontsize=8)
    fig.suptitle("KNEEL-130 kneel130_dco_ind_2n0 — Palace vs openEMS (A-08 OPEN)"); fig.tight_layout(); fig.savefig(od/"em_L_Q_R_comparison.png"); plt.close(fig)
    fig2, ax2 = plt.subplots(1,2,figsize=(11.5,3.9),dpi=140)
    for r in runs:
        lbl=f"{r['solver']}:{r['level']}"; s3=r["s3"]; fg=r["f_ghz"]
        ax2[0].plot(fg,20*np.log10(np.maximum(np.abs(s3[:,0,0]),1e-12)),label=f"{lbl} S11")
        ax2[0].plot(fg,20*np.log10(np.maximum(np.abs(s3[:,2,2]),1e-12)),ls="--",label=f"{lbl} S33")
        ax2[1].plot(fg,20*np.log10(np.maximum(np.abs(s3[:,2,0]),1e-12)),label=f"{lbl} S31")
    ax2[0].set_title("S11 vs S33 Symmetry (dB)"); ax2[1].set_title("S31 Transmission (dB)")
    for a in ax2: a.set_xlabel("GHz"); a.grid(True,alpha=0.3); a.legend(fontsize=7)
    fig2.tight_layout(); fig2.savefig(od/"em_sparam_overlay.png"); plt.close(fig2)
    vp = sorted([r for r in runs if r["solver"]=="palace" and r["physics_gate"]["valid"]], key=lambda x:{"L1_coarse":1,"L2_medium":2,"L2_tight":3,"L3_fine":4}.get(x["level"], 0))
    vo = sorted([r for r in runs if r["solver"]=="openems" and r["physics_gate"]["valid"] and not any(t in r["level"] for t in ("nosub","pec"))], key=lambda x:{"L1_coarse":1,"L1_tight":2,"L1_sheet":3,"L1_sheet_f12":4,"L1_sheet_pmlpad":5,"L1_vol_pmlpad":6,"L2_medium":7}.get(x["level"], 0))
    pri = vp[-1] if vp else (vo[-1] if vo else None); fd = od/"snp2le"
    fm = run_snp2le_fit(Path(pri["s3p"]), pri["f_ghz"], pri["s3"], pri["z0"], fd, pri["metrics"]["ct_floating"]["_curves"]["z_diff"]) if pri else {"status":"SKIPPED_INVALID_EM","model_type":None,"spice_model_path":None}
    vm = validate_spice_in_ngspice(Path(fm["spice_model_path"]), pri["f_ghz"], pri["metrics"]["ct_floating"]["_curves"]["z_diff"], fd) if (pri and fm["status"]=="OK") else {"status":"SKIPPED_NO_MODEL"}
    sd = None
    if vp and vo:
        pm, om = vp[-1]["metrics"]["ct_floating"], vo[-1]["metrics"]["ct_floating"]
        lp,lo,qp,qo = pm["ble_points"]["2.440GHz"]["L_nH"], om["ble_points"]["2.440GHz"]["L_nH"], pm["ble_points"]["2.440GHz"]["Q"], om["ble_points"]["2.440GHz"]["Q"]
        sd = {"dL_2p44GHz_pct":round((lp-lo)/max(1e-9,lo)*100,2),"dQ_2p44GHz_pct":round((qp-qo)/max(1e-9,qo)*100,2),"dSRF_GHz":round(pm["srf_GHz"]-om["srf_GHz"],3) if (pm["srf_GHz"] and om["srf_GHz"]) else None}
    out = {"assumption_id":"A-08","status":"OPEN_PENDING_HUMAN_REVIEW","primary_reference":f"{pri['solver']}:{pri['level']}" if pri else None,"primary_reference_valid":bool(pri),"runs":[{"solver":r["solver"],"level":r["level"],"s3p":r["s3p"],"physics_gate":r["physics_gate"],"metrics":strip_curves(r["metrics"])} for r in runs],"solver_delta":sd,"snp2le_fit":fm,"snp2le_validation":vm}
    (od/"inductor_em_summary.json").write_text(json.dumps(out, indent=2)+"\n")
    md = ["## Macro #2 Full-Wave EM Results (`kneel130_dco_ind_2n0` — `A-08: OPEN`)","","| Solver:Level | Band | `R_dc@0.05G` | `L@2.44G` | `R_s@2.44G` | `Q@2.44G` | Peak Q | SRF (GHz) | Sym dS11 | Sanity |","| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |"]
    for r in out["runs"]:
        m=r["metrics"]; cf=m["ct_floating"]; bp=cf["ble_points"]["2.440GHz"]; ok=r["physics_gate"]["valid"]
        md.append(f"| `{r['solver']}:{r['level']}` | {m['f_min_GHz']:.2f}-{m['f_max_GHz']:.2f} | {cf['R_dc_lowest_freq_ohm']:.3f} ohm | {bp['L_nH']:.3f} nH | {bp['R_s_ohm']:.3f} ohm | {bp['Q']:.2f} | {cf['peak_Q']:.2f}@{cf['peak_Q_GHz']:.1f} | {cf['srf_GHz']} | {m['pn_symmetry_max_dS11']:.4f} | {'VALID' if ok else 'REJECTED'} |")
    if vp and vo:
        md.append(""); pm = vp[-1]["metrics"]["ct_floating"]
        for vr in vo:
            om = vr["metrics"]["ct_floating"]
            lp, lo = pm["ble_points"]["2.440GHz"]["L_nH"], om["ble_points"]["2.440GHz"]["L_nH"]
            qp, qo = pm["ble_points"]["2.440GHz"]["Q"], om["ble_points"]["2.440GHz"]["Q"]
            dsrf = round(pm["srf_GHz"]-om["srf_GHz"],3) if (pm["srf_GHz"] and om["srf_GHz"]) else None
            md.append(f"- **`{vp[-1]['solver']}:{vp[-1]['level']}` vs `{vr['solver']}:{vr['level']}` (2.44 GHz):** dL={(lp-lo)/max(1e-9,lo)*100:+.2f}%, dQ={(qp-qo)/max(1e-9,qo)*100:+.2f}%, dSRF={dsrf} GHz")
    md.append(f"- **`snp2le`:** `{fm['status']}` (`{fm.get('model_type')}`) | `ngspice` check: `{vm.get('status')}` (RMSE_fit `{vm.get('rel_z_rmse_fit_band_pct')}%` <=`{vm.get('fit_band_hi_GHz')}G`, full `{vm.get('rel_z_rmse_pct')}%`, pins=`{vm.get('pin_map')}`)")
    oe_metas = sorted(Path(args.openems_dir).glob("*/mesh_level_meta.json")) if Path(args.openems_dir).exists() else []
    if oe_metas:
        md += ["", "### openEMS Diagnostics (`pml_pad`, Cells, `DC_AUDIT`, Wall Time)", "", "| Level | Status | Cells | `pml_pad` | Margin min (um) | `R_dd/R_213` | `kcl_CT` | Wall (s) |", "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for mp in oe_metas:
            mm = json.loads(mp.read_text(encoding="utf-8")); pc = mm.get("pml_domain_check", {}); da = mm.get("dc_laplace_audit", {})
            mmin = min([pc[k] for k in ("margin_xmin_um","margin_xmax_um","margin_ymin_um","margin_ymax_um","margin_zmax_um") if k in pc], default=None)
            md.append(f"| `{mm.get('level')}` | {mm.get('status')} | {mm.get('mesh_lines',{}).get('total_cells')} | {pc.get('pml_pad')} | {mmin} | {da.get('ratio_Rdd_R213')} | {da.get('CT',{}).get('kcl')} | {mm.get('wall_time_s')} |")
    mt = "\n".join(md)+"\n"; (od/"em_summary.md").write_text(mt, encoding="utf-8"); print(mt)
    return 0 if pri else 1

if __name__ == "__main__": raise SystemExit(main())
