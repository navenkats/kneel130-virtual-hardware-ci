#!/usr/bin/env python3
"""Run #12 fast openEMS PEC U-loop controls: MUR@1e-5, all-MUR, all-PEC, padded PML_8 (A-08 OPEN)."""
from __future__ import annotations
import json, os, shutil, sys, time, traceback
from pathlib import Path
import numpy as np

CASES = [
    {"name":"c1_mur_ec1e5", "bc":["MUR","MUR","MUR","MUR","PEC","MUR"],           "ec":1e-5, "nrts":180000, "pad":0},
    {"name":"c1b_allmur",   "bc":["MUR"]*6,                                       "ec":1e-5, "nrts":180000, "pad":0},
    {"name":"c8_allpec",    "bc":["PEC"]*6,                                       "ec":3e-4, "nrts":120000, "pad":0},
    {"name":"c9_pml_pad",   "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "pad":14},
]

def _pad(edge: float, sign: float, n: int, d0: float, dmax: float, ratio: float):
    cur, d, out = float(edge), float(d0), []
    for _ in range(n):
        cur += sign * d
        out.append(round(cur, 3))
        d = min(dmax, d * ratio)
    return out

def _rd(p: Path):
    return [(float(q[0]), float(q[1])) for ln in p.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip() and not ln.strip().startswith("%") for q in [ln.split()] if len(q) >= 2]

def _tz(v): return sum(0.5*(v[i][1]+v[i+1][1])*(v[i+1][0]-v[i][0]) for i in range(len(v)-1))

def _ploss_dd(S):
    sdd = 0.5*(S[0,0]-S[0,2]-S[2,0]+S[2,2])
    scd = 0.5*(S[0,0]-S[0,2]+S[2,0]-S[2,2])
    s2d = (S[1,0]-S[1,2])/np.sqrt(2.0)
    return float(1.0 - (abs(sdd)**2 + abs(scd)**2 + abs(s2d)**2))

def run_case(cfg, od: Path, nthr: int):
    from CSXCAD import ContinuousStructure
    from CSXCAD.SmoothMeshLines import SmoothMeshLines
    from openEMS import openEMS
    t0 = time.monotonic(); cd = (od / cfg["name"]).resolve(); cd.mkdir(parents=True, exist_ok=True)
    orig_cwd = os.getcwd()
    fg = np.linspace(0.05, 25.0, 250); fhz = fg * 1e9; s = np.zeros((len(fhz), 3, 3), dtype=complex)
    ports = [(-48, 44, -42, 50), (-3, -50, 3, -44), (42, 44, 48, 50)]
    dc = {}; res = {"name": cfg["name"], "status": "RUNNING"}
    try:
        npad = int(cfg["pad"])
        xl_in = sorted(set(list(np.arange(-50, 51, 5.0)) + [-48, -42, -3, 3, 42, 48]))
        yl_in = sorted(set(list(np.arange(-50, 51, 5.0)) + [-50, -44, 44, 50]))
        if npad > 0:
            xl = sorted(set(_pad(-50.0, -1, npad, 6.0, 25.0, 1.35) + xl_in + _pad(50.0, +1, npad, 6.0, 25.0, 1.35)))
            yl = sorted(set(_pad(-50.0, -1, npad, 6.0, 25.0, 1.35) + yl_in + _pad(50.0, +1, npad, 6.0, 25.0, 1.35)))
            zs_in = list(SmoothMeshLines([-183.75,-3.75,0.0,2.8,5.6,11.23,14.23,16.13], 25.0, ratio=1.4))
            zl = sorted(set([round(float(z), 3) for z in zs_in] + _pad(16.13, +1, npad, 4.0, 25.0, 1.35)))
        else:
            xl = list(SmoothMeshLines(sorted(set(xl_in + [-150.0, 150.0])), 25.0, ratio=1.4))
            yl = list(SmoothMeshLines(sorted(set(yl_in + [-150.0, 150.0])), 25.0, ratio=1.4))
            zl = list(SmoothMeshLines([-183.75,-3.75,0.0,2.8,5.6,11.23,14.23,16.13,136.13], 30.0, ratio=1.4))
        x0a, x1a = float(xl[0]), float(xl[-1]); y0a, y1a = float(yl[0]), float(yl[-1])
        pad_info = {
            "x_lo": sum(1 for x in xl if x < -50.0), "x_hi": sum(1 for x in xl if x > 50.0),
            "y_lo": sum(1 for y in yl if y < -50.0), "y_hi": sum(1 for y in yl if y > 50.0),
            "z_hi": sum(1 for z in zl if z > 16.13), "box_xy_um": [round(x0a,1), round(x1a,1)], "z_top_um": round(float(zl[-1]),1)
        }
        res["pad_cells"] = pad_info
        for ei, pn in enumerate(("P", "CT", "N")):
            sp = (cd / f"ex{ei+1}_{pn}").resolve(); sp.mkdir(parents=True, exist_ok=True)
            fd = openEMS(NrTS=cfg["nrts"], EndCriteria=cfg["ec"])
            fd.SetGaussExcite(18.0e9, 18.0e9); fd.SetBoundaryCond(cfg["bc"])
            csx = ContinuousStructure(); fd.SetCSX(csx); m = csx.GetGrid(); m.SetDeltaUnit(1e-6)
            csx.AddMaterial("Si", epsilon=11.9, kappa=0.0).AddBox([x0a,y0a,-183.75],[x1a,y1a,0.0], priority=1)
            csx.AddMaterial("Ox", epsilon=4.1, kappa=0.0).AddBox([x0a,y0a,0.0],[x1a,y1a,14.23], priority=1)
            csx.AddMaterial("Cap", epsilon=4.4553, kappa=0.0).AddBox([x0a,y0a,14.23],[x1a,y1a,16.13], priority=1)
            csx.AddMetal("GND").AddBox([-55,-55,0.0],[55,55,0.0], priority=200)
            mt = csx.AddMetal("Uloop")
            mt.AddBox([-50,-50,11.23],[50,-40,11.23], priority=200)
            mt.AddBox([-50,-40,11.23],[-40,50,11.23], priority=200)
            mt.AddBox([40,-40,11.23],[50,50,11.23], priority=200)
            lps = [fd.AddLumpedPort(pi+1, 50.0, [px0,py0,0.0], [px1,py1,11.23], "z", 1.0 if pi==ei else 0.0, priority=500)
                   for pi, (px0,py0,px1,py1) in enumerate(ports)]
            m.SetLines("x", xl); m.SetLines("y", yl); m.SetLines("z", zl)
            if ei == 0:
                res["cells"] = int(len(xl) * len(yl) * len(zl))
                res["dims"] = f"{len(xl)}x{len(yl)}x{len(zl)}"
            try:
                fd.Run(str(sp), cleanup=False, numThreads=nthr, verbose=0)
            finally:
                os.chdir(orig_cwd)
            ui = None
            for pi, lp in enumerate(lps):
                lp.CalcPort(str(sp), fhz, ref_impedance=50.0)
                if pi == ei: ui = lp.uf_inc
            for pi, lp in enumerate(lps): s[:,pi,ei] = lp.uf_ref / ui
            ws = [_rd(sp/f"port_ut_{k}") for k in (1,2,3)]; is_ = [_rd(sp/f"port_it_{k}") for k in (1,2,3)]
            us = [_tz(w) for w in ws]; ii = [_tz(w) for w in is_]
            pk1 = max(abs(y) for _,y in ws[0])
            dc[pn] = {
                "Rh1": round(abs(us[0]-us[1])/max(1e-30,abs(ii[0])), 4),
                "Rh2": round(abs(us[1]-us[2])/max(1e-30,abs(ii[2])), 4),
                "T_ns": round(ws[0][-1][0]*1e9, 4),
                "tail1": round(abs(ws[0][-1][1])/max(1e-30,pk1), 7),
                "kcl": round(sum(ii)/max(1e-30,abs(max(ii,key=abs))), 6),
                "P_Z2": round(us[1]/ii[1], 1) if (ei==0 and abs(ii[1])>1e-30) else None,
                "P_Z3": round(us[2]/ii[2], 1) if (ei==0 and abs(ii[2])>1e-30) else None,
            }
        Z = 50.0 * np.matmul(np.eye(3)+s, np.linalg.inv(np.eye(3)-s+1e-12*np.eye(3)))
        zd = Z[:,0,0]+Z[:,2,2]-Z[:,0,2]-Z[:,2,0]
        rd_v = np.real(zd); w = 2*np.pi*fhz; ld_nH = np.imag(zd)/w*1e9
        i244 = int(np.argmin(np.abs(fg-2.44))); mk = (fg <= 15.0)
        r213 = dc["CT"]["Rh1"]*dc["CT"]["Rh2"]/max(1e-30, dc["CT"]["Rh1"]+dc["CT"]["Rh2"])
        sv = float(np.max(np.linalg.svd(s, compute_uv=False)))
        res.update({
            "status":"OK","R_0p05":round(float(rd_v[0]),4),"R_2p44":round(float(rd_v[i244]),4),
            "R_min_15":round(float(np.min(rd_v[mk])),4),"R_max_15":round(float(np.max(rd_v[mk])),4),
            "L_2p44_nH":round(float(ld_nH[i244]),4),"R213":round(r213,4),
            "ratio":round(float(rd_v[0])/max(1e-9,r213),2),"sigma_max":round(sv,5),
            "Ploss_2p44":round(_ploss_dd(s[i244]),5),
            "P_Zload":f"({dc['P']['P_Z2']},{dc['P']['P_Z3']})",
            "T_ns":min(dc[k]["T_ns"] for k in ("P","CT","N")),
            "tail1_max":max(dc[k]["tail1"] for k in ("P","CT","N")),
            "kcl_max":max(abs(dc[k]["kcl"]) for k in ("P","CT","N")),
            "dc":dc,"wall_s":round(time.monotonic()-t0,2)
        })
    except Exception as ex:
        os.chdir(orig_cwd)
        res.update({"status":"ERR","err":str(ex),"tb":traceback.format_exc()[-1000:]})
    print(json.dumps({k:v for k,v in res.items() if k not in ("dc","tb")}), flush=True)
    return res

def main():
    od = Path("r10_results/openems_ctrl").resolve(); od.mkdir(parents=True, exist_ok=True)
    nthr = max(1, min(os.cpu_count() or 1, 4))
    rows = [run_case(c, od, nthr) for c in CASES]
    (od / "summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    md = ["## Run #12 — openEMS PEC U-Loop Controls (`A-08: OPEN`)", "",
          "| Case | Dims (Cells) | Pad x/y/z | `R@0.05G` | `R@2.44G` | `R_min..max<=15G` | `L@2.44G` | `ratio` | `Ploss@2.44G` | `P_Zload` | `T_ns` | `kcl_max` | `sigma_max` | `wall_s` |",
          "| :--- | :---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        if r["status"] == "OK":
            pc = r["pad_cells"]; ps = f"{pc['x_lo']}/{pc['y_lo']}/{pc['z_hi']}"
            md.append(f"| `{r['name']}` | {r['dims']} ({r['cells']}) | {ps} | {r['R_0p05']:+.4f} | {r['R_2p44']:+.4f} | {r['R_min_15']:+.3f}..{r['R_max_15']:+.3f} | {r['L_2p44_nH']:.3f} | {r['ratio']:.2f} | {r['Ploss_2p44']:+.5f} | {r['P_Zload']} | {r['T_ns']:.3f} | {r['kcl_max']:.1e} | {r['sigma_max']:.5f} | {r['wall_s']} |")
        else:
            md.append(f"| `{r['name']}` | ERR | - | - | - | {r.get('err','')[:50]} | - | - | - | - | - | - | - | - |")
    (od / "summary.md").write_text("\n".join(md)+"\n", encoding="utf-8")
    shutil.copy2(od / "summary.md", od.parent / "oe_ctrl_summary.md")
    if not any(r["status"] == "OK" for r in rows): sys.exit(1)

if __name__ == "__main__": main()
