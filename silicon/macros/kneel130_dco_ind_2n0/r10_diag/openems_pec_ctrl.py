#!/usr/bin/env python3
"""Fast openEMS PEC U-loop controls to isolate differential DC/low-band artifact (A-08 OPEN)."""
from __future__ import annotations
import inspect, json, os, shutil, sys, time, traceback
from pathlib import Path
import numpy as np

CASES = [
    {"name":"c0_ubox_base",   "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"box",   "shape":"box",  "zport":"full"},
    {"name":"c1_mur",         "bc":["MUR","MUR","MUR","MUR","PEC","MUR"],           "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"box",   "shape":"box",  "zport":"full"},
    {"name":"c2_allpml",      "bc":["PML_8"]*6,                                     "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"box",   "shape":"box",  "zport":"full"},
    {"name":"c3_f10_ec1e5",   "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":1e-5, "nrts":200000, "f0":10.0, "fc":10.0, "prio":500, "gnd":"box",   "shape":"box",  "zport":"full"},
    {"name":"c4_prio150",     "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":150, "gnd":"box",   "shape":"box",  "zport":"full"},
    {"name":"c5_full_gnd",    "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"plane", "shape":"box",  "zport":"full"},
    {"name":"c6_upoly",       "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"box",   "shape":"poly", "zport":"full"},
    {"name":"c7_short_zport", "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"box",   "shape":"box",  "zport":"stub"},
    {"name":"c8_allpec",      "bc":["PEC"]*6,                                       "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"box",   "shape":"box",  "zport":"full"},
    {"name":"c9_thick_gnd",   "bc":["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"], "ec":3e-4, "nrts":120000, "f0":18.0, "fc":18.0, "prio":500, "gnd":"slab",  "shape":"box",  "zport":"full"},
]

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
        x0a, y0a, x1a, y1a = -150.0, -150.0, 150.0, 150.0
        for ei, pn in enumerate(("P", "CT", "N")):
            sp = (cd / f"ex{ei+1}_{pn}").resolve(); sp.mkdir(parents=True, exist_ok=True)
            fd = openEMS(NrTS=cfg["nrts"], EndCriteria=cfg["ec"])
            fd.SetGaussExcite(cfg["f0"]*1e9, cfg["fc"]*1e9); fd.SetBoundaryCond(cfg["bc"])
            csx = ContinuousStructure(); fd.SetCSX(csx); m = csx.GetGrid(); m.SetDeltaUnit(1e-6)
            csx.AddMaterial("Si", epsilon=11.9, kappa=0.0).AddBox([x0a,y0a,-183.75],[x1a,y1a,0.0], priority=1)
            csx.AddMaterial("Ox", epsilon=4.1, kappa=0.0).AddBox([x0a,y0a,0.0],[x1a,y1a,14.23], priority=1)
            csx.AddMaterial("Cap", epsilon=4.4553, kappa=0.0).AddBox([x0a,y0a,14.23],[x1a,y1a,16.13], priority=1)
            if cfg["gnd"] == "plane": gb = [x0a,y0a,0.0,x1a,y1a,0.0]
            elif cfg["gnd"] == "slab": gb = [-55,-55,-3.75,55,55,0.0]
            else: gb = [-55,-55,0.0,55,55,0.0]
            csx.AddMetal("GND").AddBox(gb[:3], gb[3:], priority=200)
            mt = csx.AddMetal("Uloop")
            if cfg["shape"] == "poly":
                pts = np.array([[-50,-50],[50,-50],[50,50],[40,50],[40,-40],[-40,-40],[-40,50],[-50,50]], dtype=float)
                mt.AddPolygon(pts.T, norm_dir="z", elevation=11.23, priority=200)
            else:
                mt.AddBox([-50,-50,11.23],[50,-40,11.23], priority=200)
                mt.AddBox([-50,-40,11.23],[-40,50,11.23], priority=200)
                mt.AddBox([40,-40,11.23],[50,50,11.23], priority=200)
            lps = []
            for pi, (px0,py0,px1,py1) in enumerate(ports):
                zt = 2.8 if cfg["zport"] == "stub" else 11.23
                if cfg["zport"] == "stub":
                    csx.AddMetal(f"Via{pi}").AddBox([px0,py0,2.8],[px1,py1,11.23], priority=210)
                lps.append(fd.AddLumpedPort(pi+1, 50.0, [px0,py0,0.0], [px1,py1,zt], "z", 1.0 if pi==ei else 0.0, priority=cfg["prio"]))
            xl = sorted(set(list(np.arange(-50,51,5.0)) + [-48,-42,-3,3,42,48,x0a,x1a]))
            yl = sorted(set(list(np.arange(-50,51,5.0)) + [-50,-44,44,50,y0a,y1a]))
            zs = [-183.75,-3.75,0.0,2.8,5.6,11.23,14.23,16.13,136.13]
            m.SetLines("x", SmoothMeshLines(xl, 25.0, ratio=1.4))
            m.SetLines("y", SmoothMeshLines(yl, 25.0, ratio=1.4))
            m.SetLines("z", SmoothMeshLines(zs, 30.0, ratio=1.4))
            if ei == 0:
                res["cells"] = int(len(m.GetLines("x"))*len(m.GetLines("y"))*len(m.GetLines("z")))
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
            pk1 = max(abs(y) for _,y in ws[0]); pk3 = max(abs(y) for _,y in ws[2])
            dc[pn] = {
                "Rh1":round(abs(us[0]-us[1])/max(1e-30,abs(ii[0])),4),
                "Rh2":round(abs(us[1]-us[2])/max(1e-30,abs(ii[2])),4),
                "T_ns":round(ws[0][-1][0]*1e9,4),
                "tail1":round(abs(ws[0][-1][1])/max(1e-30,pk1),6),
                "tail3":round(abs(ws[2][-1][1])/max(1e-30,pk3),6),
                "kcl":round(sum(ii)/max(1e-30,abs(max(ii,key=abs))),6),
            }
        Z = 50.0 * np.matmul(np.eye(3)+s, np.linalg.inv(np.eye(3)-s+1e-12*np.eye(3)))
        zd = Z[:,0,0]+Z[:,2,2]-Z[:,0,2]-Z[:,2,0]
        rd_v = np.real(zd); w = 2*np.pi*fhz; ld_nH = np.imag(zd)/w*1e9
        i244 = int(np.argmin(np.abs(fg-2.44))); i744 = int(np.argmin(np.abs(fg-7.44))); mk = (fg <= 15.0)
        r213 = dc["CT"]["Rh1"]*dc["CT"]["Rh2"]/max(1e-30, dc["CT"]["Rh1"]+dc["CT"]["Rh2"])
        sv = float(np.max(np.linalg.svd(s, compute_uv=False)))
        res.update({
            "status":"OK","R_0p05":round(float(rd_v[0]),4),"R_2p44":round(float(rd_v[i244]),4),
            "R_min_15":round(float(np.min(rd_v[mk])),4),"R_max_15":round(float(np.max(rd_v[mk])),4),
            "L_2p44_nH":round(float(ld_nH[i244]),4),"R213":round(r213,4),
            "ratio":round(float(rd_v[0])/max(1e-9,r213),2),"sigma_max":round(sv,5),
            "Ploss_0p05":round(_ploss_dd(s[0]),5),"Ploss_2p44":round(_ploss_dd(s[i244]),5),"Ploss_7p44":round(_ploss_dd(s[i744]),5),
            "T_ns":min(dc[k]["T_ns"] for k in ("P","CT","N")),
            "kcl_max":max(abs(dc[k]["kcl"]) for k in ("P","CT","N")),
            "dc":dc,"wall_s":round(time.monotonic()-t0,2)
        })
    except Exception as ex:
        os.chdir(orig_cwd)
        res.update({"status":"ERR","err":str(ex),"tb":traceback.format_exc()[-1000:]})
    print(json.dumps({k:v for k,v in res.items() if k not in ("dc","tb")}), flush=True)
    return res

def dump_ihp_refs(od: Path):
    base = Path("/foss/pdks/ihp-sg13g2/libs.tech/openems/openems_ihp_sg13g2/workflow")
    chunks = []
    try:
        import openEMS as _oe
        chunks.append(f"openEMS_module={getattr(_oe,'__file__','?')} version={getattr(_oe,'__version__','?')}")
        chunks.append("AddLumpedPort_sig=" + str(inspect.signature(_oe.openEMS.AddLumpedPort)))
        chunks.append("AddLumpedPort_doc=" + (getattr(_oe.openEMS.AddLumpedPort, "__doc__", "") or "")[:1500])
    except Exception as ex:
        chunks.append(f"openEMS_inspect_err={ex}")
    for rel, lim in (("modules/util_simulation_setup.py", 40000), ("modules/util_utilities.py", 15000), ("SG13G2_200um.xml", 15000)):
        fp = base / rel
        chunks.append(f"\n=== {rel} ===")
        chunks.append(fp.read_text(encoding="utf-8", errors="replace")[:lim] if fp.exists() else "MISSING")
    (od / "ihp_openems_full_refs.txt").write_text("\n".join(chunks), encoding="utf-8")

def main():
    od = Path("r10_results/openems_ctrl").resolve(); od.mkdir(parents=True, exist_ok=True)
    dump_ihp_refs(od)
    nthr = max(1, min(os.cpu_count() or 1, 4))
    rows = [run_case(c, od, nthr) for c in CASES]
    (od / "summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    md = ["## Run #11 — openEMS PEC U-Loop Controls (`A-08: OPEN`)", "",
          "| Case | Cells | `R@0.05G` | `R@2.44G` | `R_min..max<=15G` | `L@2.44G` | `R_2→13` | `ratio` | `Ploss@2.44G` | `T_ns` | `sigma_max` | `wall_s` |",
          "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in rows:
        if r["status"] == "OK":
            md.append(f"| `{r['name']}` | {r['cells']} | {r['R_0p05']:.4f} | {r['R_2p44']:.4f} | {r['R_min_15']:.3f}..{r['R_max_15']:.3f} | {r['L_2p44_nH']:.3f} | {r['R213']:.4f} | {r['ratio']:.2f} | {r['Ploss_2p44']:+.4f} | {r['T_ns']:.3f} | {r['sigma_max']:.5f} | {r['wall_s']} |")
        else:
            md.append(f"| `{r['name']}` | ERR | - | - | {r.get('err','')[:60]} | - | - | - | - | - | - | - |")
    (od / "summary.md").write_text("\n".join(md)+"\n", encoding="utf-8")
    shutil.copy2(od / "summary.md", od.parent / "oe_ctrl_summary.md")
    if not any(r["status"] == "OK" for r in rows): sys.exit(1)

if __name__ == "__main__": main()
