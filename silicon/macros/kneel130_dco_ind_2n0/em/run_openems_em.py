#!/usr/bin/env python3
"""KNEEL-130 Macro #2 Independent Cross-Check: openEMS EC-FDTD (3 ports)."""
from __future__ import annotations
import argparse, json, os, time, traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

FALLBACK_STACK = {"source":"IHP_SG13G2_PUBLIC_SPEC_FALLBACK","sub_thickness_um":200.0,"sub_eps_r":11.9,"sub_sigma_S_m":2.0,"epi_thickness_um":3.75,"epi_sigma_S_m":5.0,"sio2_eps_r":4.1,"pass_thickness_um":1.5,"pass_eps_r":7.0,"tm1_z_bot_um":6.43,"tm1_z_top_um":8.43,"tm1_sigma_S_m":2.78e7,"tm2_z_bot_um":11.23,"tm2_z_top_um":14.23,"tm2_sigma_S_m":3.03e7,"tv2_sigma_S_m":1.6e7}
OPENEMS_LEVELS = {
    "L1_coarse": {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":1e-3,"max_nr_ts":120000},
    "L2_medium": {"refined_xy_um":1.0,"outer_xy_um":14.0,"air_xy_um":120.0,"air_z_top_um":140.0,"end_criteria":3e-4,"max_nr_ts":250000},
}

def _safe_float(val: Any, variables: Dict[str, Any]) -> Optional[float]:
    if val is None: return None
    s = str(val).strip()
    if s in variables: s = str(variables[s]).strip()
    try: return float(s)
    except ValueError: return None

def resolve_stackup(pre: Dict[str, Any]) -> Dict[str, Any]:
    st = dict(FALLBACK_STACK); xs = pre.get("stackup_summary", {}); vm = xs.get("variables", {}) if isinstance(xs.get("variables"), dict) else {}; used: List[str] = []
    for mn, ma in xs.get("materials", {}).items():
        up = mn.upper(); sg = _safe_float(ma.get("Conductivity") or ma.get("conductivity"), vm); ep = _safe_float(ma.get("Permittivity") or ma.get("permittivity"), vm)
        if "TOPMETAL2" in up and sg is not None: st["tm2_sigma_S_m"]=sg; used.append("tm2_sigma_S_m")
        elif "TOPMETAL1" in up and sg is not None: st["tm1_sigma_S_m"]=sg; used.append("tm1_sigma_S_m")
        elif "TOPVIA2" in up and sg is not None: st["tv2_sigma_S_m"]=sg; used.append("tv2_sigma_S_m")
        elif up in ("SILICON","SUBSTRATE","SI") and sg is not None:
            st["sub_sigma_S_m"]=sg; used.append("sub_sigma_S_m")
            if ep is not None: st["sub_eps_r"]=ep; used.append("sub_eps_r")
        elif "SIO2" in up and ep is not None: st["sio2_eps_r"]=ep; used.append("sio2_eps_r")
    for lyr in xs.get("metals", []):
        nm = (lyr.get("Name") or lyr.get("name") or "").upper(); zb = _safe_float(lyr.get("Zmin") or lyr.get("zmin"), vm); zt = _safe_float(lyr.get("Zmax") or lyr.get("zmax"), vm)
        if zb is not None and zt is not None:
            if nm == "TOPMETAL1": st["tm1_z_bot_um"],st["tm1_z_top_um"]=zb,zt; used.append("tm1_z")
            elif nm == "TOPMETAL2": st["tm2_z_bot_um"],st["tm2_z_top_um"]=zb,zt; used.append("tm2_z")
    if used: st["source"] = f"HYBRID_XML ({len(used)} fields from {xs.get('path')})"
    st["xml_fields_applied"] = used; return st

def write_s3p(fg: np.ndarray, s: np.ndarray, path: Path, z0: float = 50.0) -> None:
    with path.open("w", encoding="utf-8") as fh:
        fh.write(f"! KNEEL-130 kneel130_dco_ind_2n0 openEMS EC-FDTD\n# GHz S RI R {z0:.1f}\n")
        for k, f in enumerate(fg): fh.write(f"{f:.8f} " + " ".join(f"{s[k,i,j].real:.8e} {s[k,i,j].imag:.8e}" for i in range(3) for j in range(3)) + "\n")

def load_geometry(pre: Dict[str, Any]) -> Tuple[Dict[Tuple[int, int], List[np.ndarray]], List[float]]:
    gm = pre["geometry_audit"]
    ds = gm.get("geom_dump_json")
    if ds and Path(ds).exists():
        d = json.loads(Path(ds).read_text(encoding="utf-8"))
        return {tuple(int(x) for x in k.split("/")): [np.asarray(p, dtype=float) for p in pl] for k, pl in d["polygons_by_layer"].items()}, list(d["bbox_um"])
    gp = Path(gm["em_ports_gds"])
    try:
        import gdstk
        lib = gdstk.read_gds(str(gp)); top = lib.top_level()[0]; bb = top.bounding_box(); polys = {}
        for p in top.polygons: polys.setdefault((p.layer, p.datatype), []).append(np.asarray(p.points, dtype=float))
        return polys, [float(bb[0][0]), float(bb[0][1]), float(bb[1][0]), float(bb[1][1])]
    except Exception: pass
    try:
        import klayout.db as db
        ly = db.Layout(); ly.read(str(gp)); top = ly.top_cells()[0]; dbu = ly.dbu; bb = top.bbox(); polys = {}
        for li in ly.layer_indices():
            inf = ly.get_info(li); ld = (int(inf.layer), int(inf.datatype))
            for sh in top.shapes(li).each():
                if sh.is_box() or sh.is_polygon() or sh.is_path():
                    poly = sh.polygon.resolved_holes()
                    polys.setdefault(ld, []).append(np.asarray([[pt.x*dbu, pt.y*dbu] for pt in poly.each_point_hull()], dtype=float))
        return polys, [bb.left*dbu, bb.bottom*dbu, bb.right*dbu, bb.top*dbu]
    except Exception: pass
    import gdspy
    lib = gdspy.GdsLibrary(infile=str(gp)); top = lib.top_level()[0]; bb = top.get_bounding_box()
    return {tuple(ld): [np.asarray(p, dtype=float) for p in pl] for ld, pl in top.get_polygons(by_spec=True).items()}, [float(bb[0][0]), float(bb[0][1]), float(bb[1][0]), float(bb[1][1])]

def run_level(lv: str, pre: Dict[str, Any], out_root: Path, fg: np.ndarray, nthr: int) -> Dict[str, Any]:
    from CSXCAD import ContinuousStructure
    from CSXCAD.SmoothMeshLines import SmoothMeshLines
    from openEMS import openEMS
    cfg = OPENEMS_LEVELS[lv]; ld = out_root / lv; ld.mkdir(parents=True, exist_ok=True)
    meta: Dict[str, Any] = {"solver":"openEMS_EC_FDTD","level":lv,"status":"RUNNING","config":cfg}; t0 = time.monotonic()
    try:
        st = resolve_stackup(pre); meta["stackup_used"] = st
        polys, bb_flat = load_geometry(pre); bb = ((bb_flat[0], bb_flat[1]), (bb_flat[2], bb_flat[3])); pd = pre["geometry_audit"]["port_definition"]["ports"]; sg = pre["geometry_audit"]["port_definition"]["subgnd_bar_um"]
        if cfg["refined_xy_um"] > 2.0: raise ValueError("Violates >=2 cells in 4.0 um bevel gap!")
        x0a,y0a,x1a,y1a = float(bb[0][0])-cfg["air_xy_um"], float(bb[0][1])-cfg["air_xy_um"], float(bb[1][0])+cfg["air_xy_um"], float(bb[1][1])+cfg["air_xy_um"]
        zsb, zpt, zat = -st["sub_thickness_um"], st["tm2_z_top_um"]+st["pass_thickness_um"], st["tm2_z_top_um"]+st["pass_thickness_um"]+cfg["air_z_top_um"]
        fhz = fg * 1e9; s_mat = np.zeros((len(fhz), 3, 3), dtype=complex); pnames = ("P","CT","N")
        for ei, en in enumerate(pnames):
            sp = ld / f"ex_port{ei+1}_{en}"; sp.mkdir(parents=True, exist_ok=True)
            fd = openEMS(NrTS=cfg["max_nr_ts"], EndCriteria=cfg["end_criteria"])
            fd.SetGaussExcite(18.0e9, 18.0e9); fd.SetBoundaryCond(["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"])
            csx = ContinuousStructure(); fd.SetCSX(csx); m = csx.GetGrid(); m.SetDeltaUnit(1e-6)
            csx.AddMaterial("Silicon", epsilon=st["sub_eps_r"], kappa=st["sub_sigma_S_m"]).AddBox([x0a,y0a,zsb],[x1a,y1a,-st["epi_thickness_um"]], priority=1)
            csx.AddMaterial("EPI", epsilon=st["sub_eps_r"], kappa=st["epi_sigma_S_m"]).AddBox([x0a,y0a,-st["epi_thickness_um"]],[x1a,y1a,0.0], priority=1)
            csx.AddMaterial("SiO2", epsilon=st["sio2_eps_r"], kappa=0.0).AddBox([x0a,y0a,0.0],[x1a,y1a,st["tm2_z_top_um"]], priority=1)
            csx.AddMaterial("Passivation", epsilon=st["pass_eps_r"], kappa=0.0).AddBox([x0a,y0a,st["tm2_z_top_um"]],[x1a,y1a,zpt], priority=1)
            csx.AddMetal("SUBGND").AddBox([sg[0],sg[1],0.0],[sg[2],sg[3],0.0], priority=200)
            mt2 = csx.AddMaterial("TopMetal2", kappa=st["tm2_sigma_S_m"])
            for pts in polys.get((134,0),[]): mt2.AddLinPoly(pts.T, norm_dir="z", elevation=st["tm2_z_bot_um"], length=st["tm2_z_top_um"]-st["tm2_z_bot_um"], priority=200)
            mt1 = csx.AddMaterial("TopMetal1", kappa=st["tm1_sigma_S_m"])
            for pts in polys.get((126,0),[]): mt1.AddLinPoly(pts.T, norm_dir="z", elevation=st["tm1_z_bot_um"], length=st["tm1_z_top_um"]-st["tm1_z_bot_um"], priority=200)
            mv2 = csx.AddMaterial("TopVia2", kappa=st["tv2_sigma_S_m"])
            for pts in polys.get((133,0),[]): mv2.AddLinPoly(pts.T, norm_dir="z", elevation=st["tm1_z_top_um"], length=st["tm2_z_bot_um"]-st["tm1_z_top_um"], priority=210)
            lps = []
            for pi, pn in enumerate(pnames):
                bx = pd[pn]["box_um"]
                lps.append(fd.AddLumpedPort(pi+1, 50.0, [bx[0],bx[1],0.0], [bx[2],bx[3],st["tm2_z_bot_um"]], "z", 1.0 if pi==ei else 0.0, priority=500))
            res = cfg["refined_xy_um"]; xl = [-145.0,-35.0,35.0,145.0]; yl = [-176.0,-158.0,-135.0,108.0,136.0]
            for pn in pnames: bx=pd[pn]["box_um"]; xl+=[bx[0],bx[2]]; yl+=[bx[1],bx[3]]
            m.AddLine("x", sorted(set(list(np.arange(-136.0,136.1,res))+xl+[x0a,x1a])))
            m.AddLine("y", sorted(set(list(np.arange(-174.0,136.1,res))+yl+[y0a,y1a])))
            m.SetLines("x", SmoothMeshLines(m.GetLines("x"), cfg["outer_xy_um"], ratio=1.35))
            m.SetLines("y", SmoothMeshLines(m.GetLines("y"), cfg["outer_xy_um"], ratio=1.35))
            zs = [zsb,-st["epi_thickness_um"],0.0,st["tm1_z_bot_um"],0.5*(st["tm1_z_bot_um"]+st["tm1_z_top_um"]),st["tm1_z_top_um"],0.5*(st["tm1_z_top_um"]+st["tm2_z_bot_um"]),st["tm2_z_bot_um"],0.5*(st["tm2_z_bot_um"]+st["tm2_z_top_um"]),st["tm2_z_top_um"],zpt,zat]
            m.AddLine("z", sorted(set(zs))); m.SetLines("z", SmoothMeshLines(m.GetLines("z"), 25.0, ratio=1.4))
            if ei == 0:
                nx,ny,nz = len(m.GetLines("x")), len(m.GetLines("y")), len(m.GetLines("z"))
                meta["mesh_lines"] = {"nx":nx,"ny":ny,"nz":nz,"total_cells":nx*ny*nz}; print(f"[openEMS {lv}] {nx}x{ny}x{nz}={nx*ny*nz:,}", flush=True)
            fd.Run(str(sp), cleanup=False, numThreads=nthr, verbose=1)
            ui = None
            for pi, lp in enumerate(lps):
                lp.CalcPort(str(sp), fhz, ref_impedance=50.0)
                if pi == ei: ui = lp.uf_inc
            if ui is None: raise RuntimeError(f"Missing uf_inc port {ei+1}")
            for pi, lp in enumerate(lps): s_mat[:,pi,ei] = lp.uf_ref / ui
        s3p = ld / f"kneel130_dco_ind_2n0_openems_{lv}.s3p"; write_s3p(fg, s_mat, s3p)
        meta.update({"status":"OK","s3p_path":str(s3p),"wall_time_s":round(time.monotonic()-t0,2)})
    except Exception as ex:
        meta.update({"status":"ERROR","error":str(ex),"traceback":traceback.format_exc()[-2000:],"wall_time_s":round(time.monotonic()-t0,2)})
    (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2)+"\n"); return meta

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", default="em_a08_results/preflight/em_preflight_report.json")
    ap.add_argument("--out", default="em_a08_results/openems"); ap.add_argument("--levels", default="L1_coarse,L2_medium")
    ap.add_argument("--fstart-ghz", type=float, default=0.05); ap.add_argument("--fstop-ghz", type=float, default=35.0); ap.add_argument("--npts", type=int, default=351)
    ap.add_argument("--threads", type=int, default=max(1, min(os.cpu_count() or 1, 4)))
    args = ap.parse_args(); od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    pre = json.loads(Path(args.preflight).read_text(encoding="utf-8")); fg = np.linspace(args.fstart_ghz, args.fstop_ghz, args.npts)
    lvs = [run_level(x.strip(), pre, od, fg, args.threads) for x in args.levels.split(",") if x.strip() in OPENEMS_LEVELS]
    (od/"openems_run_summary.json").write_text(json.dumps({"solver":"openEMS_EC_FDTD","levels":lvs}, indent=2)+"\n")
    print(json.dumps({x["level"]: x["status"] for x in lvs}, indent=2))
    return 0 if any(x["status"]=="OK" for x in lvs) else 1

if __name__ == "__main__": raise SystemExit(main())
