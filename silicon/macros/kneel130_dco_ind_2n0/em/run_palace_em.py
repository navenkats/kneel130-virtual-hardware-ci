#!/usr/bin/env python3
"""KNEEL-130 Macro #2 Primary Solver: gds2palace 0.8.0 / AWS Palace."""
from __future__ import annotations
import argparse, csv, inspect, json, os, resource, shutil, subprocess, time, traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np

MESH_LEVELS: Dict[str, Dict[str, Any]] = {
    "L1_coarse": {"order":1,"refined_cellsize":5.0,"max_cellsize":35.0,"cells_per_wavelength":8,"margin":80.0,"air_around":60.0,"conductor_model_pref":["surface"],"min_avail_ram_gb":2.0},
    "L2_medium": {"order":2,"refined_cellsize":3.0,"max_cellsize":25.0,"cells_per_wavelength":10,"margin":100.0,"air_around":80.0,"conductor_model_pref":["solve_inside_skin","solve_inside","surface"],"min_avail_ram_gb":7.0},
    "L2_tight":  {"order":2,"refined_cellsize":2.5,"max_cellsize":22.0,"cells_per_wavelength":12,"margin":120.0,"air_around":100.0,"conductor_model_pref":["solve_inside_skin","solve_inside","surface"],"min_avail_ram_gb":7.0,"adaptive_tol":0.01},
    "L3_fine":   {"order":2,"refined_cellsize":2.0,"max_cellsize":18.0,"cells_per_wavelength":12,"margin":120.0,"air_around":100.0,"conductor_model_pref":["solve_inside_skin","solve_inside"],"min_avail_ram_gb":24.0},
}

def get_avail_ram_gb() -> float:
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"): return int(ln.split()[1])/(1024*1024)
    except Exception: pass
    return 0.0

def find_palace_cmd() -> Optional[List[str]]:
    for cand in (Path("/foss/tools/palace/bin/palace-x86_64.bin"), Path("/foss/tools/palace/bin/palace-real")):
        if cand.is_file() and os.access(cand, os.X_OK): return [str(cand)]
    for root in (Path("/foss/tools/palace"), Path("/foss/tools")):
        if root.exists():
            for c in sorted(root.rglob("palace-x86_64.bin")):
                if c.is_file() and os.access(c, os.X_OK): return [str(c)]
    for bn in ("palace-x86_64.bin","palace-real","palace-x86_64","palace"):
        p = shutil.which(bn)
        if p: return [p]
    return None


def convert_palace_csv_to_s3p(csv_path: Path, s3p_path: Path, z0: float = 50.0) -> bool:
    if not csv_path.exists(): return False
    lines = [ln.strip() for ln in csv_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(lines)<2: return False
    rdr = csv.DictReader(lines); hdrs = [h.strip() for h in (rdr.fieldnames or [])]
    rows = [{k.strip(): v.strip() for k,v in r.items() if k is not None} for r in rdr]
    fc = next((h for h in hdrs if "freq" in h.lower()), None)
    if not fc: return False
    fg = np.array([float(r[fc]) for r in rows], dtype=float)
    if "hz" in fc.lower() and "ghz" not in fc.lower() and np.max(fg)>1e6: fg = fg/1e9
    s = np.zeros((len(fg),3,3), dtype=complex); matched = 0
    for i in range(1,4):
        for j in range(1,4):
            dc = next((h for h in hdrs if f"|S[{i}][{j}]|" in h or f"|S{i}{j}|" in h), None)
            pc = next((h for h in hdrs if f"arg(S[{i}][{j}])" in h or f"arg(S{i}{j})" in h), None)
            rc = next((h for h in hdrs if f"Re(S[{i}][{j}])" in h or f"Re(S{i}{j})" in h), None)
            ic = next((h for h in hdrs if f"Im(S[{i}][{j}])" in h or f"Im(S{i}{j})" in h), None)
            if dc and pc:
                matched += 1
                for k,r in enumerate(rows): s[k,i-1,j-1] = (10.0**(float(r[dc])/20.0))*np.exp(1j*np.deg2rad(float(r[pc])))
            elif rc and ic:
                matched += 1
                for k,r in enumerate(rows): s[k,i-1,j-1] = float(r[rc]) + 1j*float(r[ic])
    if matched == 0: return False
    ord_i = np.argsort(fg); fg, s = fg[ord_i], s[ord_i]
    _, ui = np.unique(np.round(fg,9), return_index=True); fg, s = fg[ui], s[ui]
    with s3p_path.open("w", encoding="utf-8") as fh:
        fh.write(f"! KNEEL-130 kneel130_dco_ind_2n0 Palace FEM ({csv_path.name}, cols={matched}/9)\n# GHz S RI R {z0:.1f}\n")
        for k,f in enumerate(fg): fh.write(f"{f:.8f} " + " ".join(f"{s[k,i,j].real:.8e} {s[k,i,j].imag:.8e}" for i in range(3) for j in range(3)) + "\n")
    return True

def _resolve_g2p():
    import gds2palace
    def _p(*ns):
        for n in ns:
            o = getattr(gds2palace, n, None)
            if o is not None: return o
        raise ImportError(f"Missing {ns} in gds2palace: {dir(gds2palace)}")
    return _p("stackup_reader","util_stackup_reader"), _p("gds_reader","util_gds_reader"), _p("simulation_setup","util_simulation_setup")

def build_gds2palace_model(gp: Path, xp: Path, wd: Path, cfg: Dict[str,Any], f0: float, f1: float, df: float) -> Dict[str,Any]:
    os.environ.setdefault("QT_QPA_PLATFORM","offscreen"); os.environ.pop("DISPLAY", None)
    sr, gr, ss = _resolve_g2p()
    xc, gc = wd/xp.name, wd/gp.name; shutil.copy2(xp, xc); shutil.copy2(gp, gc)
    sigs = {lb: str(inspect.signature(fn)) for lb,fn in (("read_substrate",getattr(sr,"read_substrate",None)),("read_gds",getattr(gr,"read_gds",None)),("simulation_port",getattr(ss,"simulation_port",None)),("create_palace",getattr(ss,"create_palace",None))) if callable(fn)}
    mats, diels, mets = sr.read_substrate(str(xc))
    mnames = [m.name for m in getattr(mets,"metals",[])] if hasattr(mets,"metals") else []
    ref_l = "SUBGND" if ("SUBGND" in mnames or not mnames) else next((n for n in ("SUBGND","GND","SUB","Substrate") if n in mnames), mnames[0])
    top_l = "TopMetal2" if ("TopMetal2" in mnames or not mnames) else mnames[-1]
    ports = ss.all_simulation_ports(); pp = set(inspect.signature(ss.simulation_port).parameters.keys())
    for pnum, sl in ((1,201),(2,202),(3,203)):
        kw = {k:v for k,v in {"portnumber":pnum,"voltage":1.0,"port_Z0":50.0,"source_layernum":sl,"from_layername":ref_l,"to_layername":top_l,"direction":"z"}.items() if k in pp}
        ports.add_port(ss.simulation_port(**kw))
    ln = list(mets.getlayernumbers()) if hasattr(mets,"getlayernumbers") else []
    for pl in list(getattr(ports,"portlayers",[201,202,203])) + [210]:
        if pl not in ln: ln.append(pl)
    rp = inspect.signature(gr.read_gds).parameters
    rkw = {k:v for k,v in (("layernumbers",ln),("purposelist",[0]),("metals_list",mets),("preprocess",True),("merge_polygon_size",0.0),("cellname","kneel130_dco_ind_2n0")) if k in rp}
    polys = gr.read_gds(str(gc), **rkw) if "layernumbers" in rp else gr.read_gds(str(gc), ln, **{k:v for k,v in rkw.items() if k!="layernumbers"})
    exc = ports.all_active_excitations() if hasattr(ports,"all_active_excitations") else [1,2,3]
    settings: Dict[str,Any] = {"unit":1e-6,"margin":cfg["margin"],"air_around":cfg["air_around"],"refined_cellsize":cfg["refined_cellsize"],"max_cellsize":cfg["max_cellsize"],"cells_per_wavelength":cfg["cells_per_wavelength"],"fstart":f0*1e9,"fstop":f1*1e9,"fstep":df*1e9,"fdump":2.44e9,"order":cfg["order"],"conductor_model":cfg["conductor_model_pref"][0],"simulation_ports":ports,"materials_list":mats,"dielectrics_list":diels,"metals_list":mets,"allpolygons":polys,"sim_path":str(wd),"path_to_target":str(wd),"model_basename":"kneel130_dco_ind_2n0","no_gui":True,"gmsh_gui":False,"adaptive_sweep":True,"adaptive_tol":1e-2,"boundaries":["ABC"]*6,"merge_vias":True,"fill_factor_correction":True,"preprocess_gds":True,"merge_polygon_size":0.0}
    cp = ss.create_palace; cpar = list(inspect.signature(cp).parameters.keys())
    ret = cp(settings) if len(cpar)==1 else cp(exc, settings)
    ch = str(ret[0]) if (isinstance(ret,tuple) and ret) else (str(ret) if isinstance(ret,(str,Path)) else None)
    return {"api_signatures":sigs,"stackup_xml_used":str(xc),"metal_names_in_xml":mnames,"port_ref_layer":ref_l,"port_top_layer":top_l,"gds_layers_read":list(ln),"create_palace_return":str(ret),"config_hint":ch}

def run_single_level(lv: str, pre: Dict[str,Any], od: Path, f0: float, f1: float, df: float, npr: int, tsec: int) -> Dict[str,Any]:
    cfg = MESH_LEVELS[lv]; ld = od/lv; ld.mkdir(parents=True, exist_ok=True); av = get_avail_ram_gb()
    meta: Dict[str,Any] = {"solver":"gds2palace_palace","level":lv,"status":"SKIPPED","avail_ram_gb_before":round(av,2),"config":cfg,"freq_ghz":[f0,f1,df]}
    if av>0 and av<cfg["min_avail_ram_gb"]:
        meta["status"]="SKIPPED_LOW_RAM"; meta["reason"]=f"{av:.2f} GB < {cfg['min_avail_ram_gb']:.2f} GB"
        (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2, default=str)+"\n"); print(f"[Palace {lv}] SKIPPED_LOW_RAM", flush=True); return meta
    pcmd = find_palace_cmd(); xp = pre.get("selected_stackup_xml")
    if not pcmd or not xp:
        meta["status"]="FAILED_NO_PALACE_OR_XML"; (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2, default=str)+"\n"); return meta
    t0 = time.monotonic()
    try:
        bm = build_gds2palace_model(Path(pre["geometry_audit"]["em_ports_gds"]), Path(xp), ld, cfg, f0, f1, df); meta["build_meta"] = bm
        cj = Path(bm["config_hint"]) if (bm.get("config_hint") and Path(bm["config_hint"]).exists()) else next(iter(sorted(ld.rglob("config.json"))), None)
        if not cj: raise FileNotFoundError(f"No config.json in {ld}")
        _cj = json.loads(cj.read_text(encoding="utf-8"))
        if "adaptive_tol" in cfg and isinstance(_cj.get("Solver", {}).get("Driven"), dict):
            _cj["Solver"]["Driven"]["AdaptiveTol"] = float(cfg["adaptive_tol"])
            cj.write_text(json.dumps(_cj, indent=4) + "\n", encoding="utf-8")
            meta["adaptive_tol_applied"] = float(cfg["adaptive_tol"])
        _ms = []
        for _m in _cj.get("Domains", {}).get("Materials", []):
            _c = _m.get("Conductivity", 0.0)
            _mx = max(float(x) for x in _c) if isinstance(_c, list) else float(_c)
            _ms.append({"attrs": _m.get("Attributes"), "eps": _m.get("Permittivity"), "max_sigma": _mx})
        _ll = any(x["max_sigma"] >= 1e8 for x in _ms) or any(float(b.get("Conductivity", 0.0)) >= 1e8 for b in _cj.get("Boundaries", {}).get("Conductivity", []))
        meta["subgnd_lowloss_present"] = _ll; meta["config_materials_summary"] = _ms
        print(f"[Palace {lv}] SUBGND/LOWLOSS(>=1e8)={_ll} | mats={_ms}", flush=True)
        run_env = dict(os.environ, OMPI_ALLOW_RUN_AS_ROOT="1", OMPI_ALLOW_RUN_AS_ROOT_CONFIRM="1", OMP_NUM_THREADS="1")
        pl = [d for d in ("/foss/tools/palace/lib", "/foss/tools/palace/lib64") if Path(d).is_dir()]
        if pl: run_env["LD_LIBRARY_PATH"] = ":".join(pl + ([run_env["LD_LIBRARY_PATH"]] if run_env.get("LD_LIBRARY_PATH") else []))
        hdr = Path(pcmd[0]).read_bytes()[:64] if Path(pcmd[0]).is_file() else b""
        is_wrap = (Path(pcmd[0]).name == "palace") or hdr.startswith(b"#!")
        mp = shutil.which("mpirun"); eff_np = min(npr, 2) if lv != "L3_fine" else npr
        cmd = [pcmd[0], "-np", str(eff_np), str(cj)] if is_wrap else (([mp,"--allow-run-as-root","--oversubscribe","-np",str(eff_np)]+pcmd+[str(cj)]) if (mp and eff_np>1) else (pcmd+[str(cj)]))
        meta["exec_cmd"] = cmd; meta["is_wrapper"] = is_wrap; print(f"[Palace {lv}] " + " ".join(cmd), flush=True)
        with (ld/"palace_solver.log").open("w", encoding="utf-8") as lf:
            p = subprocess.run(cmd, cwd=str(cj.parent), env=run_env, stdout=lf, stderr=subprocess.STDOUT, timeout=tsec, check=False)
        if p.returncode != 0 and not is_wrap:
            _t0 = (ld/"palace_solver.log").read_text(encoding="utf-8", errors="replace") if (ld/"palace_solver.log").exists() else ""
            if p.returncode == 127 or "shared libraries" in _t0:
                w = "/foss/tools/palace/bin/palace"
                if Path(w).is_file() and os.access(w, os.X_OK):
                    fb = [w, str(cj)]; meta["fallback_cmd"] = fb; print(f"[Palace {lv} FB] " + " ".join(fb), flush=True)
                    with (ld/"palace_solver.log").open("a", encoding="utf-8") as lf:
                        lf.write("\n=== FALLBACK WRAPPER ===\n"); p = subprocess.run(fb, cwd=str(cj.parent), env=run_env, stdout=lf, stderr=subprocess.STDOUT, timeout=tsec, check=False)
        meta["return_code"]=p.returncode; meta["wall_time_s"]=round(time.monotonic()-t0,2); meta["peak_rss_mb"]=round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024.0,1)
        if p.returncode != 0:
            meta["status"] = f"FAILED_RC_{p.returncode}"
            _lg = (ld/"palace_solver.log").read_text(encoding="utf-8", errors="replace") if (ld/"palace_solver.log").exists() else ""
            meta["solver_log_tail"] = _lg[-2500:]; print(f"[Palace {lv} FAIL rc={p.returncode}]\n{_lg[-1500:]}", flush=True)
        else:
            cb = shutil.which("combine_snp")
            if cb:
                cp = subprocess.run([cb], cwd=str(ld), capture_output=True, text=True, timeout=60, check=False)
                (ld/"combine_snp.log").write_text(cp.stdout+"\n"+cp.stderr, encoding="utf-8")
            s3p = ld/f"kneel130_dco_ind_2n0_palace_{lv}.s3p"
            ex = next((q for q in sorted(ld.rglob("*.s3p")) if q.resolve()!=s3p.resolve()), None)
            if ex: shutil.copy2(ex, s3p); meta["status"]="OK"; meta["s3p_path"]=str(s3p)
            else:
                mc = next(iter(sorted(ld.rglob("port-S.csv"))), None)
                if mc and convert_palace_csv_to_s3p(mc, s3p): meta["status"]="OK"; meta["s3p_path"]=str(s3p)
                else:
                    meta["status"]="FAILED_NO_TOUCHSTONE"
                    if mc and mc.exists(): meta["csv_headers"] = mc.read_text(encoding="utf-8", errors="replace").splitlines()[:5]
    except subprocess.TimeoutExpired: meta["status"]="TIMEOUT"; meta["wall_time_s"]=round(time.monotonic()-t0,2)
    except Exception as ex: meta["status"]="ERROR"; meta["error"]=str(ex); meta["traceback"]=traceback.format_exc()[-2500:]; meta["wall_time_s"]=round(time.monotonic()-t0,2)
    (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2, default=str)+"\n"); return meta

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", default="em_a08_results/preflight/em_preflight_report.json")
    ap.add_argument("--out", default="em_a08_results/palace"); ap.add_argument("--levels", default="L1_coarse,L2_medium,L3_fine")
    ap.add_argument("--fstart-ghz", type=float, default=0.05); ap.add_argument("--fstop-ghz", type=float, default=35.0); ap.add_argument("--fstep-ghz", type=float, default=0.25)
    ap.add_argument("--np", type=int, default=max(1, min(os.cpu_count() or 1, 4))); ap.add_argument("--timeout-sec", type=int, default=1800)
    args = ap.parse_args(); od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    pre = json.loads(Path(args.preflight).read_text(encoding="utf-8"))
    lvs = [run_single_level(x.strip(), pre, od, args.fstart_ghz, args.fstop_ghz, args.fstep_ghz, args.np, args.timeout_sec) for x in args.levels.split(",") if x.strip() in MESH_LEVELS]
    (od/"palace_run_summary.json").write_text(json.dumps({"solver":"gds2palace_palace","levels":lvs}, indent=2)+"\n")
    print(json.dumps({x["level"]: x["status"] for x in lvs}, indent=2))
    return 0 if any(x["status"]=="OK" for x in lvs) else 1

if __name__ == "__main__": raise SystemExit(main())
