#!/usr/bin/env python3
"""KNEEL-130 Macro #2 Primary Solver: gds2palace / AWS Palace (RAM-guarded)."""
from __future__ import annotations
import argparse, csv, importlib, json, os, resource, shutil, subprocess, time, traceback
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np

MESH_LEVELS: Dict[str, Dict[str, Any]] = {
    "L1_coarse": {"order":1,"refined_cellsize":5.0,"max_cellsize":35.0,"cells_per_wavelength":8,"margin":80.0,"air_around":60.0,"conductor_model_pref":["surface"],"min_avail_ram_gb":2.0},
    "L2_medium": {"order":2,"refined_cellsize":3.0,"max_cellsize":25.0,"cells_per_wavelength":10,"margin":100.0,"air_around":80.0,"conductor_model_pref":["solve_inside_skin","solve_inside","surface"],"min_avail_ram_gb":5.5},
    "L3_fine":   {"order":2,"refined_cellsize":2.0,"max_cellsize":18.0,"cells_per_wavelength":12,"margin":120.0,"air_around":100.0,"conductor_model_pref":["solve_inside_skin","solve_inside"],"min_avail_ram_gb":12.0},
}

def get_avail_ram_gb() -> float:
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith("MemAvailable:"): return int(ln.split()[1]) / (1024*1024)
    except Exception: pass
    return 0.0

def find_palace_cmd() -> Optional[List[str]]:
    for bn in ("palace","palace-real","palace-x86_64"):
        p = shutil.which(bn)
        if p: return [p]
    for rt in (Path("/foss/tools/palace"), Path("/foss/tools")):
        if rt.exists():
            for c in rt.rglob("palace*"):
                if c.is_file() and os.access(c, os.X_OK) and c.name in ("palace","palace-real","palace-x86_64"): return [str(c)]
    return None

def convert_palace_csv_to_s3p(csv_path: Path, s3p_path: Path, z0: float = 50.0) -> bool:
    if not csv_path.exists(): return False
    lines = [ln.strip() for ln in csv_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(lines) < 2: return False
    rdr = csv.DictReader(lines); hdrs = [h.strip() for h in (rdr.fieldnames or [])]
    rows = [{k.strip(): v.strip() for k, v in r.items() if k is not None} for r in rdr]
    fc = next((h for h in hdrs if "freq" in h.lower()), None)
    if not fc: return False
    fg = np.array([float(r[fc]) for r in rows], dtype=float)
    if "hz" in fc.lower() and "ghz" not in fc.lower() and np.max(fg) > 1e6: fg = fg / 1e9
    s = np.zeros((len(fg), 3, 3), dtype=complex)
    for i in range(1, 4):
        for j in range(1, 4):
            dc = next((h for h in hdrs if f"|S[{i}][{j}]|" in h or f"|S{i}{j}|" in h), None)
            pc = next((h for h in hdrs if f"arg(S[{i}][{j}])" in h or f"arg(S{i}{j})" in h), None)
            rc = next((h for h in hdrs if f"Re(S[{i}][{j}])" in h or f"Re(S{i}{j})" in h), None)
            ic = next((h for h in hdrs if f"Im(S[{i}][{j}])" in h or f"Im(S{i}{j})" in h), None)
            if dc and pc:
                for k, r in enumerate(rows): s[k,i-1,j-1] = (10.0**(float(r[dc])/20.0)) * np.exp(1j*np.deg2rad(float(r[pc])))
            elif rc and ic:
                for k, r in enumerate(rows): s[k,i-1,j-1] = float(r[rc]) + 1j*float(r[ic])
    ord_i = np.argsort(fg); fg, s = fg[ord_i], s[ord_i]
    _, ui = np.unique(np.round(fg, 9), return_index=True); fg, s = fg[ui], s[ui]
    with s3p_path.open("w", encoding="utf-8") as fh:
        fh.write(f"! KNEEL-130 kneel130_dco_ind_2n0 Palace FEM ({csv_path.name})\n# GHz S RI R {z0:.1f}\n")
        for k, f in enumerate(fg): fh.write(f"{f:.8f} " + " ".join(f"{s[k,i,j].real:.8e} {s[k,i,j].imag:.8e}" for i in range(3) for j in range(3)) + "\n")
    return True

def build_gds2palace_model(gds_ports: Path, xml_path: Path, work_dir: Path, cfg: Dict[str, Any], f0: float, f1: float, df: float) -> Dict[str, Any]:
    from gds2palace import simulation_setup, stackup_reader
    import gds2palace.gds_reader as gds_reader
    bmod = None
    for mn in ("gds2palace.palace_model","gds2palace.create_palace_model","gds2palace.simulation"):
        try: bmod = importlib.import_module(mn); break
        except ImportError: pass
    mats, diels, mets = stackup_reader.read_substrate(str(xml_path))
    gdata = gds_reader.read_gds(str(gds_ports), cellname="kneel130_dco_ind_2n0", metals_list=mets, preprocess=True, merge_polygon_size=0.0)
    ports = simulation_setup.all_simulation_ports()
    for pnum, sl in ((1,201),(2,202),(3,203)):
        ports.add_port(simulation_setup.simulation_port(portnumber=pnum, voltage=1.0, port_Z0=50.0, source_layernum=sl, from_layername="SUBGND", to_layername="TopMetal2", direction="z"))
    settings: Dict[str, Any] = {"unit":1e-6,"margin":cfg["margin"],"air_around":cfg["air_around"],"refined_cellsize":cfg["refined_cellsize"],"max_cellsize":cfg["max_cellsize"],"cells_per_wavelength":cfg["cells_per_wavelength"],"fstart":f0*1e9,"fstop":f1*1e9,"fstep":df*1e9,"fdump":2.44e9,"order":cfg["order"],"conductor_model":cfg["conductor_model_pref"][0],"simulation_ports":ports,"no_gui":True,"gmsh_gui":False,"model_basename":"kneel130_dco_ind_2n0","path_to_target":str(work_dir),"adaptive_sweep":True,"adaptive_tol":1e-2,"boundaries":["ABC"]*6,"merge_vias":True,"fill_factor_correction":True}
    bmeta = {"builder":getattr(bmod,"__name__",None),"settings":{k:v for k,v in settings.items() if k!="simulation_ports"}}
    if bmod and hasattr(bmod, "create_palace"): bmod.create_palace(settings=settings, materials_list=mats, dielectrics_list=diels, metals_list=mets, allpolygons=gdata)
    elif hasattr(simulation_setup, "create_palace"): simulation_setup.create_palace(settings=settings, materials_list=mats, dielectrics_list=diels, metals_list=mets, allpolygons=gdata)
    else:
        g2p = importlib.import_module("gds2palace")
        attrs = {"gds2palace":[a for a in dir(g2p) if not a.startswith("_")],"simulation_setup":[a for a in dir(simulation_setup) if not a.startswith("_")],"gds_reader":[a for a in dir(gds_reader) if not a.startswith("_")],"builder":[a for a in dir(bmod) if not a.startswith("_")] if bmod else []}
        (work_dir / "gds2palace_api_probe.json").write_text(json.dumps(attrs, indent=2), encoding="utf-8")
        raise RuntimeError(f"gds2palace API mismatch; dumped {work_dir / 'gds2palace_api_probe.json'}")
    return bmeta

def run_single_level(lv: str, pre: Dict[str, Any], out_root: Path, f0: float, f1: float, df: float, npr: int, tsec: int) -> Dict[str, Any]:
    cfg = MESH_LEVELS[lv]; ld = out_root / lv; ld.mkdir(parents=True, exist_ok=True); av = get_avail_ram_gb()
    meta: Dict[str, Any] = {"solver":"gds2palace_palace","level":lv,"status":"SKIPPED","avail_ram_gb_before":round(av,2),"config":cfg,"freq_ghz":[f0,f1,df]}
    if av > 0 and av < cfg["min_avail_ram_gb"]:
        meta["status"]="SKIPPED_LOW_RAM"; meta["reason"]=f"{av:.2f} GB < {cfg['min_avail_ram_gb']:.2f} GB"
        (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2)+"\n"); return meta
    pcmd = find_palace_cmd()
    if not pcmd: meta["status"]="FAILED_NO_PALACE_BINARY"; (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2)+"\n"); return meta
    xp = pre.get("selected_stackup_xml")
    if not xp: meta["status"]="FAILED_NO_STACKUP_XML"; (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2)+"\n"); return meta
    t0 = time.monotonic()
    try:
        meta["build_meta"] = build_gds2palace_model(Path(pre["geometry_audit"]["em_ports_gds"]), Path(xp), ld, cfg, f0, f1, df)
        cj = next(iter(sorted(ld.rglob("config.json"))), None)
        if not cj: raise FileNotFoundError(f"No config.json in {ld}")
        mpirun = shutil.which("mpirun")
        cmd = ([mpirun,"--allow-run-as-root","-np",str(npr)]+pcmd+[str(cj)]) if (mpirun and npr>1) else (pcmd+[str(cj)])
        meta["exec_cmd"] = cmd; print(f"[Palace {lv}] {' '.join(cmd)}", flush=True)
        with (ld/"palace_solver.log").open("w", encoding="utf-8") as lf:
            p = subprocess.run(cmd, cwd=str(cj.parent), stdout=lf, stderr=subprocess.STDOUT, timeout=tsec, check=False)
        meta["return_code"]=p.returncode; meta["wall_time_s"]=round(time.monotonic()-t0,2); meta["peak_rss_mb"]=round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024.0,1)
        if p.returncode != 0: meta["status"]=f"FAILED_RC_{p.returncode}"
        else:
            s3p = ld / f"kneel130_dco_ind_2n0_palace_{lv}.s3p"; mc = next(iter(sorted(ld.rglob("port-S.csv"))), None)
            if mc and convert_palace_csv_to_s3p(mc, s3p): meta["status"]="OK"; meta["s3p_path"]=str(s3p)
            else:
                es = next(iter(sorted(ld.rglob("*.s3p"))), None)
                if es: shutil.copy2(es, s3p); meta["status"]="OK"; meta["s3p_path"]=str(s3p)
                else: meta["status"]="FAILED_NO_TOUCHSTONE"
    except subprocess.TimeoutExpired: meta["status"]="TIMEOUT"; meta["wall_time_s"]=round(time.monotonic()-t0,2)
    except Exception as ex: meta["status"]="ERROR"; meta["error"]=str(ex); meta["traceback"]=traceback.format_exc()[-2000:]; meta["wall_time_s"]=round(time.monotonic()-t0,2)
    (ld/"mesh_level_meta.json").write_text(json.dumps(meta, indent=2)+"\n"); return meta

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
