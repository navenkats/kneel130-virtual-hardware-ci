#!/usr/bin/env python3
"""KNEEL-130 Macro #2 Cross-Check: openEMS EC-FDTD (homogenized TopVia2 pillars)."""
from __future__ import annotations
import argparse, json, os, time, traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

FALLBACK_STACK = {
    "source":"IHP_SG13G2_PUBLIC_SPEC_FALLBACK","sub_thickness_um":180.0,"sub_eps_r":11.9,"sub_sigma_S_m":2.0,
    "epi_thickness_um":3.75,"epi_sigma_S_m":5.0,"sio2_eps_r":4.1,"sio2_total_um":15.7303,"pass_thickness_um":0.4,"pass_eps_r":6.6,
    "tm1_z_bot_um":6.4303,"tm1_z_top_um":8.4303,"tm1_sigma_S_m":2.78e7,"tm2_z_bot_um":11.2303,"tm2_z_top_um":14.2303,"tm2_sigma_S_m":3.03e7,"tv2_sigma_S_m":3.143e6,
}
OPENEMS_LEVELS = {
    "L1_coarse":{"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":1e-3,"max_nr_ts":180000,"metal_model":"volume"},
    "L1_tight": {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":1e-4,"max_nr_ts":320000,"metal_model":"volume"},
    "L1_sheet": {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":1e-4,"max_nr_ts":320000,"metal_model":"sheet"},
    "L1_sheet_nosub": {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":3e-4,"max_nr_ts":220000,"metal_model":"sheet","sub_lossless":True,"excite_f0_ghz":18.0,"excite_fc_ghz":18.0},
    "L1_sheet_pec":   {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":3e-4,"max_nr_ts":220000,"metal_model":"pec","sub_lossless":False,"excite_f0_ghz":18.0,"excite_fc_ghz":18.0},
    "L1_sheet_f12":   {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":100.0,"air_z_top_um":120.0,"end_criteria":3e-4,"max_nr_ts":220000,"metal_model":"sheet","sub_lossless":False,"excite_f0_ghz":12.0,"excite_fc_ghz":12.0},
    "L1_vol_pmlpad":  {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":60.0,"air_z_top_um":60.0,"outer_z_um":25.0,"pml_pad":14,"end_criteria":3e-4,"max_nr_ts":220000,"metal_model":"volume","sub_lossless":False,"excite_f0_ghz":18.0,"excite_fc_ghz":18.0},
    "L1_sheet_pmlpad":{"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":60.0,"air_z_top_um":60.0,"outer_z_um":25.0,"pml_pad":14,"end_criteria":3e-4,"max_nr_ts":220000,"metal_model":"sheet","sub_lossless":False,"excite_f0_ghz":18.0,"excite_fc_ghz":18.0},
    "L1_pec_pmlpad":  {"refined_xy_um":2.0,"outer_xy_um":20.0,"air_xy_um":60.0,"air_z_top_um":60.0,"outer_z_um":25.0,"pml_pad":14,"end_criteria":3e-4,"max_nr_ts":220000,"metal_model":"pec","sub_lossless":False,"excite_f0_ghz":18.0,"excite_fc_ghz":18.0},
    "L2_medium":{"refined_xy_um":1.0,"outer_xy_um":14.0,"air_xy_um":120.0,"air_z_top_um":140.0,"end_criteria":3e-4,"max_nr_ts":300000,"metal_model":"volume"},
}

def _safe_float(val: Any, vm: Dict[str, Any]) -> Optional[float]:
    if val is None: return None
    s = str(val).strip(); s = str(vm[s]).strip() if s in vm else s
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
        elif "PASSIV" in up and ep is not None: st["pass_eps_r"]=ep; used.append("pass_eps_r")
    for dl in xs.get("dielectrics", []):
        nm = (dl.get("Name") or dl.get("name") or "").upper(); th = _safe_float(dl.get("Thickness") or dl.get("thickness"), vm)
        if th is None: continue
        if nm == "SUBSTRATE": st["sub_thickness_um"]=th; used.append("sub_thickness_um")
        elif nm == "EPI": st["epi_thickness_um"]=th; used.append("epi_thickness_um")
        elif nm == "SIO2": st["sio2_total_um"]=th; used.append("sio2_total_um")
        elif "PASSIV" in nm: st["pass_thickness_um"]=th; used.append("pass_thickness_um")
    for lyr in xs.get("metals", []):
        nm = (lyr.get("Name") or lyr.get("name") or "").upper(); zb = _safe_float(lyr.get("Zmin") or lyr.get("zmin"), vm); zt = _safe_float(lyr.get("Zmax") or lyr.get("zmax"), vm)
        if zb is not None and zt is not None:
            if nm == "TOPMETAL1": st["tm1_z_bot_um"],st["tm1_z_top_um"]=zb,zt; used.append("tm1_z")
            elif nm == "TOPMETAL2": st["tm2_z_bot_um"],st["tm2_z_top_um"]=zb,zt; used.append("tm2_z")
    d_ox = max(0.0, st["sio2_total_um"] - st["tm2_z_top_um"]); d_p = st["pass_thickness_um"]
    st["cap_thickness_um"] = round(d_ox + d_p, 4)
    st["cap_eps_eff"] = round((d_ox + d_p) / max(1e-9, d_ox/st["sio2_eps_r"] + d_p/st["pass_eps_r"]), 4)
    if used: st["source"] = f"HYBRID_XML ({len(used)} fields from {xs.get('path')})"
    st["xml_fields_applied"] = used; return st

def _poly_area(pts: np.ndarray) -> float:
    x, y = pts[:,0], pts[:,1]; return 0.5 * float(abs(np.dot(x, np.roll(y,-1)) - np.dot(y, np.roll(x,-1))))

def cluster_via_arrays(vpolys: List[np.ndarray], tol_um: float = 4.0) -> List[Dict[str, Any]]:
    bx = [[float(p[:,0].min()), float(p[:,1].min()), float(p[:,0].max()), float(p[:,1].max()), _poly_area(p)] for p in vpolys]
    used = [False]*len(bx); out: List[Dict[str, Any]] = []
    for i in range(len(bx)):
        if used[i]: continue
        grp = [i]; used[i] = True; q = [i]
        while q:
            a = bx[q.pop()]
            for j in range(len(bx)):
                if used[j]: continue
                b = bx[j]
                if not (b[2]+tol_um<a[0] or b[0]-tol_um>a[2] or b[3]+tol_um<a[1] or b[1]-tol_um>a[3]):
                    used[j] = True; grp.append(j); q.append(j)
        x0,y0 = min(bx[k][0] for k in grp), min(bx[k][1] for k in grp)
        x1,y1 = max(bx[k][2] for k in grp), max(bx[k][3] for k in grp)
        ma = sum(bx[k][4] for k in grp); ba = max(1e-9, (x1-x0)*(y1-y0))
        out.append({"box_um":[round(x0,3),round(y0,3),round(x1,3),round(y1,3)],"cuts":len(grp),"fill_factor":round(ma/ba,4)})
    return out

def load_geometry(pre: Dict[str, Any]) -> Tuple[Dict[Tuple[int,int], List[np.ndarray]], List[float]]:
    gm = pre["geometry_audit"]; d = json.loads(Path(gm["geom_dump_json"]).read_text(encoding="utf-8"))
    return {tuple(int(x) for x in k.split("/")): [np.asarray(p, dtype=float) for p in pl] for k, pl in d["polygons_by_layer"].items()}, list(d["bbox_um"])

def write_s3p(fg: np.ndarray, s: np.ndarray, path: Path, z0: float = 50.0) -> None:
    with path.open("w", encoding="utf-8") as fh:
        fh.write(f"! KNEEL-130 kneel130_dco_ind_2n0 openEMS EC-FDTD\n# GHz S RI R {z0:.1f}\n")
        for k, f in enumerate(fg): fh.write(f"{f:.8f} " + " ".join(f"{s[k,i,j].real:.8e} {s[k,i,j].imag:.8e}" for i in range(3) for j in range(3)) + "\n")

def _pad_uniform(edge: float, sign: float, n: int, step: float) -> List[float]:
    return [round(float(edge) + sign * step * (k + 1), 3) for k in range(n)]

def run_level(lv: str, pre: Dict[str, Any], out_root: Path, fg: np.ndarray, nthr: int) -> Dict[str, Any]:
    from CSXCAD import ContinuousStructure
    from CSXCAD.SmoothMeshLines import SmoothMeshLines
    from openEMS import openEMS
    cfg = OPENEMS_LEVELS[lv]; ld = out_root / lv; ld.mkdir(parents=True, exist_ok=True)
    meta: Dict[str, Any] = {"solver":"openEMS_EC_FDTD","level":lv,"status":"RUNNING","config":cfg,"via_model":"homogenized_array_fill_factor"}; t0 = time.monotonic()
    try:
        st = resolve_stackup(pre); meta["stackup_used"] = st
        polys, bb = load_geometry(pre); pd = pre["geometry_audit"]["port_definition"]["ports"]; sg = pre["geometry_audit"]["port_definition"]["subgnd_bar_um"]
        clusters = cluster_via_arrays(polys.get((133,0), [])); meta["via_clusters"] = clusters
        if not clusters: raise RuntimeError("No TopVia2 (133/0) polygons found!")
        if cfg["refined_xy_um"] > 2.0: raise ValueError("Violates >=2 cells in 4.0 um bevel gap!")
        x0a,y0a,x1a,y1a = bb[0]-cfg["air_xy_um"], bb[1]-cfg["air_xy_um"], bb[2]+cfg["air_xy_um"], bb[3]+cfg["air_xy_um"]
        zsb, zpt = -st["sub_thickness_um"], st["tm2_z_top_um"] + st["cap_thickness_um"]; zat = zpt + cfg["air_z_top_um"]
        fhz = fg*1e9; s_mat = np.zeros((len(fhz),3,3), dtype=complex); pnames = ("P","CT","N"); dc_audit = {}
        for ei, en in enumerate(pnames):
            sp = ld / f"ex_port{ei+1}_{en}"; sp.mkdir(parents=True, exist_ok=True)
            fd = openEMS(NrTS=cfg["max_nr_ts"], EndCriteria=cfg["end_criteria"])
            fd.SetGaussExcite(float(cfg.get("excite_f0_ghz",18.0))*1e9, float(cfg.get("excite_fc_ghz",18.0))*1e9); fd.SetBoundaryCond(["PML_8","PML_8","PML_8","PML_8","PEC","PML_8"])
            csx = ContinuousStructure(); fd.SetCSX(csx); m = csx.GetGrid(); m.SetDeltaUnit(1e-6)
            pad_n = int(cfg.get('pml_pad', 0)); dxy = float(cfg['outer_xy_um']); dz_out = float(cfg.get('outer_z_um', 25.0))
            res = cfg['refined_xy_um']; xl = [-145.0,-35.0,35.0,145.0]; yl = [-176.0,-158.0,-135.0,108.0,136.0]
            for pn in pnames: bx=pd[pn]['box_um']; xl+=[bx[0],bx[2]]; yl+=[bx[1],bx[3]]
            xl_f = [float(v) for v in SmoothMeshLines(sorted(set(list(np.arange(-136.0,136.1,res))+xl+[x0a,x1a])), dxy, ratio=1.35)]
            yl_f = [float(v) for v in SmoothMeshLines(sorted(set(list(np.arange(-174.0,136.1,res))+yl+[y0a,y1a])), dxy, ratio=1.35)]
            zs = [zsb,-st['epi_thickness_um'],0.0,st['tm1_z_bot_um'],0.5*(st['tm1_z_bot_um']+st['tm1_z_top_um']),st['tm1_z_top_um'],0.5*(st['tm1_z_top_um']+st['tm2_z_bot_um']),st['tm2_z_bot_um'],0.5*(st['tm2_z_bot_um']+st['tm2_z_top_um']),st['tm2_z_top_um'],zpt,zat]
            zl_f = [float(v) for v in SmoothMeshLines(sorted(set(zs)), dz_out, ratio=1.4)]
            if pad_n > 0:
                xl_f = sorted(set(_pad_uniform(xl_f[0], -1.0, pad_n, dxy) + xl_f + _pad_uniform(xl_f[-1], 1.0, pad_n, dxy)))
                yl_f = sorted(set(_pad_uniform(yl_f[0], -1.0, pad_n, dxy) + yl_f + _pad_uniform(yl_f[-1], 1.0, pad_n, dxy)))
                zl_f = sorted(set(zl_f + _pad_uniform(zl_f[-1], 1.0, pad_n, dz_out)))
            m.SetLines('x', xl_f); m.SetLines('y', yl_f); m.SetLines('z', zl_f)
            x0b, y0b, x1b, y1b = xl_f[0], yl_f[0], xl_f[-1], yl_f[-1]
            csx.AddMaterial("Silicon", epsilon=st["sub_eps_r"], kappa=(0.0 if cfg.get("sub_lossless") else st["sub_sigma_S_m"])).AddBox([x0b,y0b,zsb],[x1b,y1b,-st["epi_thickness_um"]], priority=1)
            csx.AddMaterial("EPI", epsilon=st["sub_eps_r"], kappa=(0.0 if cfg.get("sub_lossless") else st["epi_sigma_S_m"])).AddBox([x0b,y0b,-st["epi_thickness_um"]],[x1b,y1b,0.0], priority=1)
            csx.AddMaterial("SiO2", epsilon=st["sio2_eps_r"], kappa=0.0).AddBox([x0b,y0b,0.0],[x1b,y1b,st["tm2_z_top_um"]], priority=1)
            csx.AddMaterial("CapDielEff", epsilon=st["cap_eps_eff"], kappa=0.0).AddBox([x0b,y0b,st["tm2_z_top_um"]],[x1b,y1b,zpt], priority=1)
            csx.AddMetal("SUBGND").AddBox([sg[0],sg[1],0.0],[sg[2],sg[3],0.0], priority=200)
            if cfg.get("metal_model") == "pec":
                mt2 = csx.AddMetal("TopMetal2_pec")
                for pts in polys.get((134,0),[]): mt2.AddPolygon(pts.T, norm_dir="z", elevation=st["tm2_z_bot_um"], priority=200)
                mt1 = csx.AddMetal("TopMetal1_pec")
                for pts in polys.get((126,0),[]): mt1.AddPolygon(pts.T, norm_dir="z", elevation=st["tm1_z_top_um"], priority=200)
            elif cfg.get("metal_model") == "sheet":
                mt2 = csx.AddConductingSheet("TopMetal2_sh", conductivity=st["tm2_sigma_S_m"], thickness=(st["tm2_z_top_um"]-st["tm2_z_bot_um"])*1e-6)
                for pts in polys.get((134,0),[]): mt2.AddPolygon(pts.T, norm_dir="z", elevation=st["tm2_z_bot_um"], priority=200)
                mt1 = csx.AddConductingSheet("TopMetal1_sh", conductivity=st["tm1_sigma_S_m"], thickness=(st["tm1_z_top_um"]-st["tm1_z_bot_um"])*1e-6)
                for pts in polys.get((126,0),[]): mt1.AddPolygon(pts.T, norm_dir="z", elevation=st["tm1_z_top_um"], priority=200)
            else:
                mt2 = csx.AddMaterial("TopMetal2", kappa=st["tm2_sigma_S_m"])
                for pts in polys.get((134,0),[]): mt2.AddLinPoly(pts.T, norm_dir="z", elevation=st["tm2_z_bot_um"], length=st["tm2_z_top_um"]-st["tm2_z_bot_um"], priority=200)
                mt1 = csx.AddMaterial("TopMetal1", kappa=st["tm1_sigma_S_m"])
                for pts in polys.get((126,0),[]): mt1.AddLinPoly(pts.T, norm_dir="z", elevation=st["tm1_z_bot_um"], length=st["tm1_z_top_um"]-st["tm1_z_bot_um"], priority=200)
            for ci, cl in enumerate(clusters):
                bx = cl["box_um"]; keff = st["tv2_sigma_S_m"] * cl["fill_factor"]
                if cfg.get("metal_model") == "pec":
                    csx.AddMetal(f"TopVia2_PEC_{ci}").AddBox([bx[0],bx[1],st["tm1_z_top_um"]],[bx[2],bx[3],st["tm2_z_bot_um"]], priority=210)
                else:
                    csx.AddMaterial(f"TopVia2_Array_{ci}", kappa=keff).AddBox([bx[0],bx[1],st["tm1_z_top_um"]],[bx[2],bx[3],st["tm2_z_bot_um"]], priority=210)
            lps = [fd.AddLumpedPort(pi+1, 50.0, [pd[pn]["box_um"][0],pd[pn]["box_um"][1],0.0], [pd[pn]["box_um"][2],pd[pn]["box_um"][3],st["tm2_z_bot_um"]], "z", 1.0 if pi==ei else 0.0, priority=500) for pi, pn in enumerate(pnames)]
            if ei == 0:
                xm, ym = m.GetLines("x"), m.GetLines("y"); hits = []
                for cl in clusters:
                    bx = cl["box_um"]; hx = int(sum(1 for x in xm if bx[0]<float(x)<bx[2])); hy = int(sum(1 for y in ym if bx[1]<float(y)<bx[3]))
                    hits.append({"box_um":bx,"x_lines_inside":hx,"y_lines_inside":hy})
                    if hx < 2 or hy < 2: raise RuntimeError(f"Disconnected via pillar {bx}: hx={hx}, hy={hy}")
                zm = m.GetLines("z")
                pchk = {"pml_pad":pad_n,"margin_xmin_um":round(float(bb[0])-float(xm[8]),2),"margin_xmax_um":round(float(xm[-9])-float(bb[2]),2),"margin_ymin_um":round(float(bb[1])-float(ym[8]),2),"margin_ymax_um":round(float(ym[-9])-float(bb[3]),2),"margin_zmax_um":round(float(zm[-9])-zpt,2)}
                if pad_n > 0 and min(pchk["margin_xmin_um"],pchk["margin_xmax_um"],pchk["margin_ymin_um"],pchk["margin_ymax_um"],pchk["margin_zmax_um"]) < 60.0:
                    raise RuntimeError(f"PML_8 margin < 60 um: {pchk}")
                meta["pml_domain_check"] = pchk
                meta["via_grid_hits"] = hits
                print(f"[openEMS {lv}] pml={pchk}", flush=True)
                meta["mesh_lines"] = {"nx":int(len(xm)),"ny":int(len(ym)),"nz":int(len(m.GetLines("z"))),"total_cells":int(len(xm)*len(ym)*len(m.GetLines("z")))}
                print(f"[openEMS {lv}] {len(xm)}x{len(ym)}x{len(m.GetLines('z'))}={meta['mesh_lines']['total_cells']:,} | via_hits={hits}", flush=True)
            fd.Run(str(sp), cleanup=False, numThreads=nthr, verbose=1)
            if ei == 0:
                _tr = {}
                for _fn in ("port_ut_1","port_ut_2","port_ut_3","port_it_1"):
                    _fp = sp / _fn
                    if _fp.exists():
                        _vs = []
                        for _ln in _fp.read_text(encoding="utf-8", errors="replace").splitlines():
                            _q = _ln.strip().split()
                            if _ln.strip() and not _ln.strip().startswith("%") and len(_q) >= 2:
                                try: _vs.append((float(_q[0]), abs(float(_q[1]))))
                                except ValueError: pass
                        if _vs:
                            _pk = max(v for _, v in _vs); _tl = max(v for _, v in _vs[-max(5, len(_vs)//20):])
                            _tr[_fn] = {"N": len(_vs), "T_ns": round(_vs[-1][0]*1e9, 4), "tail_over_pk": round(_tl/max(1e-30,_pk), 6)}
                meta["port_tail_ratios"] = _tr; print(f"[openEMS {lv}] ex1 tails={_tr}", flush=True)
            def _rd(p):
                return [(float(q[0]),float(q[1])) for ln in p.read_text(encoding="utf-8",errors="replace").splitlines() if ln.strip() and not ln.strip().startswith("%") for q in [ln.split()] if len(q)>=2]
            def _tz(v): return sum(0.5*(v[i][1]+v[i+1][1])*(v[i+1][0]-v[i][0]) for i in range(len(v)-1))
            if all((sp/f"port_ut_{k}").exists() and (sp/f"port_it_{k}").exists() for k in (1,2,3)):
                _u=[_tz(_rd(sp/f"port_ut_{k}")) for k in (1,2,3)]; _ii=[_tz(_rd(sp/f"port_it_{k}")) for k in (1,2,3)]
                _rh1=abs(_u[0]-_u[1])/max(1e-30,abs(_ii[0])); _rh2=abs(_u[1]-_u[2])/max(1e-30,abs(_ii[2]))
                dc_audit[en]={"R_h1":round(_rh1,4),"R_h2":round(_rh2,4),"sum":round(_rh1+_rh2,4),"kcl":round(sum(_ii)/max(1e-30,abs(max(_ii,key=abs))),6)}
            ui = None
            for pi, lp in enumerate(lps):
                lp.CalcPort(str(sp), fhz, ref_impedance=50.0)
                if pi == ei: ui = lp.uf_inc
            if ui is None: raise RuntimeError(f"Missing uf_inc port {ei+1}")
            for pi, lp in enumerate(lps): s_mat[:,pi,ei] = lp.uf_ref / ui
        if "CT" in dc_audit:
            _e2=dc_audit["CT"]; _r213=(_e2["R_h1"]*_e2["R_h2"])/max(1e-30,_e2["R_h1"]+_e2["R_h2"])
            _z0=50.0*(np.eye(3)+s_mat[0])@np.linalg.inv(np.eye(3)-s_mat[0]+1e-12*np.eye(3))
            _rdd=float(np.real(_z0[0,0]+_z0[2,2]-_z0[0,2]-_z0[2,0]))
            dc_audit["R_dd_0p05G"]=round(_rdd,4); dc_audit["R_2_to_13"]=round(_r213,4); dc_audit["ratio_Rdd_R213"]=round(_rdd/max(1e-9,_r213),3)
        meta["dc_laplace_audit"]=dc_audit; print(f"[openEMS {lv}] DC_AUDIT={dc_audit}", flush=True)
        s3p = ld / f"kneel130_dco_ind_2n0_openems_{lv}.s3p"; write_s3p(fg, s_mat, s3p)
        meta.update({"status":"OK","s3p_path":str(s3p),"wall_time_s":round(time.monotonic()-t0,2)})
    except Exception as ex:
        meta.update({"status":"ERROR","error":str(ex),"traceback":traceback.format_exc()[-2000:],"wall_time_s":round(time.monotonic()-t0,2)})
    (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2, default=str)+"\n"); return meta

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", default="em_a08_results/preflight/em_preflight_report.json")
    ap.add_argument("--out", default="em_a08_results/openems"); ap.add_argument("--levels", default="L1_coarse,L2_medium")
    ap.add_argument("--fstart-ghz", type=float, default=0.05); ap.add_argument("--fstop-ghz", type=float, default=35.0); ap.add_argument("--npts", type=int, default=351)
    ap.add_argument("--threads", type=int, default=max(1, min(os.cpu_count() or 1, 4)))
    args = ap.parse_args(); od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    pre = json.loads(Path(args.preflight).read_text(encoding="utf-8")); fg = np.linspace(args.fstart_ghz, args.fstop_ghz, args.npts)
    lvs = [run_level(x.strip(), pre, od, fg, args.threads) for x in args.levels.split(",") if x.strip() in OPENEMS_LEVELS]
    (od/"openems_run_summary.json").write_text(json.dumps({"solver":"openEMS_EC_FDTD","levels":lvs}, indent=2, default=str)+"\n")
    print(json.dumps({x["level"]: x["status"] for x in lvs}, indent=2))
    return 0 if any(x["status"]=="OK" for x in lvs) else 1

if __name__ == "__main__": raise SystemExit(main())
