#!/usr/bin/env python3
"""KNEEL-130 Macro #2 EM Preflight Audit (multi-backend: gdstk/klayout.db/gdspy/klayout-CLI)."""
from __future__ import annotations
import argparse, hashlib, importlib, importlib.metadata, inspect, json, os, platform, shutil, subprocess, sys, tempfile, traceback
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

L_TM2_DRAW, L_TM2_PIN, L_TM2_TEXT = (134, 0), (134, 2), (134, 25)
L_TV2_DRAW, L_TM1_DRAW, L_IND_DRAW = (133, 0), (126, 0), (27, 0)
L_PORT_P, L_PORT_CT, L_PORT_N, L_SUBGND = (201, 0), (202, 0), (203, 0), (250, 0)
SNAP_UM, SNAP_NM, EXPORT_LAYERS = 0.05, 50, ((134, 0), (126, 0), (133, 0))

def run_cmd(cmd: List[str], timeout: int = 15) -> Dict[str, Any]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return {"cmd": " ".join(cmd), "rc": p.returncode, "first_lines": (p.stdout or p.stderr or "").strip().splitlines()[:6], "found": True}
    except FileNotFoundError: return {"cmd": " ".join(cmd), "rc": 127, "first_lines": [], "found": False}
    except Exception as ex: return {"cmd": " ".join(cmd), "rc": -1, "first_lines": [str(ex)], "found": False}

def pkg_version(name: str) -> Optional[str]:
    try: return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError: pass
    try: return str(getattr(importlib.import_module(name.replace("-", "_")), "__version__", "installed"))
    except Exception: return None

def get_system_resources() -> Dict[str, Any]:
    info: Dict[str, Any] = {"platform": platform.platform(), "python_exe": sys.executable, "python": sys.version.split()[0], "cpu_count": os.cpu_count() or 1, "mem_total_gb": None, "mem_avail_gb": None, "disk_free_gb": None}
    try:
        vals = {ln.split()[0][:-1]: int(ln.split()[1]) for ln in Path("/proc/meminfo").read_text().splitlines() if len(ln.split()) >= 2 and ln.split()[0].endswith(":")}
        if "MemTotal" in vals: info["mem_total_gb"] = round(vals["MemTotal"] / (1024*1024), 2)
        if "MemAvailable" in vals: info["mem_avail_gb"] = round(vals["MemAvailable"] / (1024*1024), 2)
    except Exception: pass
    try: info["disk_free_gb"] = round(shutil.disk_usage(Path.cwd()).free / (1024**3), 2)
    except Exception: pass
    return info

def discover_foss_layout() -> Dict[str, Any]:
    out: Dict[str, Any] = {"foss_tools_subdirs": [], "em_matches": [], "gds2palace_dirs": [], "extra_xmls": []}
    ft = Path("/foss/tools")
    if ft.exists():
        out["foss_tools_subdirs"] = sorted(p.name for p in ft.iterdir())[:80]
        hits: List[str] = []
        for p in sorted(ft.glob("*")):
            low = p.name.lower()
            if any(k in low for k in ("palace", "openems", "gds2", "snp2le", "csx", "gmsh", "gds")):
                hits.append(str(p))
                if "gds2palace" in low: out["gds2palace_dirs"].append(str(p))
        for pat in ("run_palace", "combine_snp", "palace", "openEMS", "snp2le"):
            for m in sorted(ft.rglob(pat)):
                if len(m.parts) <= 7: hits.append(str(m))
        out["em_matches"] = sorted(set(hits))[:60]
        out["extra_xmls"] = sorted(str(p) for p in ft.rglob("*.xml") if "SG13" in p.name.upper())[:25]
    for extra in (Path("/foss/designs"), Path("/opt/venv")):
        if extra.exists():
            for m in sorted(extra.glob("*gds2palace*")):
                out["gds2palace_dirs"].append(str(m))
                out["extra_xmls"].extend(sorted(str(p) for p in m.rglob("*.xml") if "SG13" in p.name.upper())[:15])
    out["gds2palace_dirs"] = sorted(set(out["gds2palace_dirs"]))
    out["extra_xmls"] = sorted(set(out["extra_xmls"]))[:30]
    return out

def inspect_tools() -> Dict[str, Any]:
    foss = discover_foss_layout()
    bins = {"palace":["palace","--help"],"palace-real":["palace-real","--help"],"run_palace":["run_palace","--help"],"combine_snp":["combine_snp","--help"],"mpirun":["mpirun","--version"],"openEMS":["openEMS","--version"],"snp2le":["snp2le","--help"],"gmsh":["gmsh","--version"],"ngspice":["ngspice","--version"],"klayout":["klayout","-v"],"openvaf":["openvaf","--version"]}
    bin_rep = {k: (lambda p: dict(run_cmd(c) if p else {"found":False,"rc":127,"first_lines":[]}, path=p))(shutil.which(k)) for k, c in bins.items()}
    pkgs = ["gds2palace","gds2openEMS","snp2le","gdstk","gdspy","klayout","gmsh","shapely","numpy","scipy","matplotlib","scikit-rf","openEMS","CSXCAD","gdsfactory"]
    py_rep = {k: pkg_version(k) for k in pkgs}
    g2p_info: Dict[str, Any] = {"installed": False, "submodules": {}, "stackup_files": []}
    try:
        g2p = importlib.import_module("gds2palace"); gd = Path(inspect.getfile(g2p)).resolve().parent
        g2p_info.update({"installed": True, "module_dir": str(gd), "version": str(getattr(g2p, "__version__", pkg_version("gds2palace"))), "top_attrs": [a for a in dir(g2p) if not a.startswith("_")], "stackup_files": sorted(str(p) for p in gd.rglob("*.xml") if "SG13G2" in p.name.upper())})
        for sub in ("utilities","stackup_reader","simulation_setup","gds_reader","palace_model"):
            try: g2p_info["submodules"][sub] = [a for a in dir(importlib.import_module(f"gds2palace.{sub}")) if not a.startswith("_")]
            except Exception as ex: g2p_info["submodules"][sub] = f"IMPORT_ERR: {ex}"
    except Exception as ex:
        g2p_info["error"] = str(ex)
        if foss["gds2palace_dirs"] and Path(foss["gds2palace_dirs"][0]).is_dir():
            sd = Path(foss["gds2palace_dirs"][0]); g2p_info["standalone_dir_files"] = sorted(str(p.relative_to(sd)) for p in sd.rglob("*.py"))[:40]
    pdk_root = Path(os.environ.get("PDK_ROOT", "/foss/pdks")); pdk_dir = pdk_root / os.environ.get("PDK", "ihp-sg13g2")
    pdk_xmls = sorted(set((sorted(str(p) for p in pdk_dir.rglob("*.xml") if "SG13" in p.name.upper())[:20] if pdk_dir.exists() else []) + foss["extra_xmls"]))
    return {"pythonpath_env": os.environ.get("PYTHONPATH",""), "foss_layout": foss, "binaries": bin_rep, "python_packages": py_rep, "gds2palace_probe": g2p_info, "pdk_root": str(pdk_root), "pdk_dir_exists": pdk_dir.exists(), "pdk_xml_candidates": pdk_xmls, "ngspice_models_exists": (pdk_dir/"libs.tech/ngspice/models").exists()}

def select_sg13g2_stackup_xml(t: Dict[str, Any]) -> Optional[Path]:
    cands = t.get("gds2palace_probe",{}).get("stackup_files",[]) + t.get("pdk_xml_candidates",[])
    for pn in ("SG13G2_FEM_200um.xml","SG13G2_FEM_300um.xml","SG13G2_200um.xml","SG13G2_300um.xml","SG13G2.xml"):
        for c in cands:
            if Path(c).name == pn and "legacy" not in c.lower(): return Path(c)
    for pn in ("SG13G2_FEM_200um.xml","SG13G2_FEM_300um.xml","SG13G2_200um.xml","SG13G2_300um.xml","SG13G2.xml"):
        for c in cands:
            if Path(c).name == pn: return Path(c)
    return Path(cands[0]) if cands else None

def parse_stackup_summary(xp: Optional[Path]) -> Dict[str, Any]:
    if not xp or not xp.exists(): return {"found": False, "path": None, "warning": "No SG13G2 XML found."}
    s: Dict[str, Any] = {"found": True, "path": str(xp), "variables": {}, "materials": {}, "dielectrics": [], "metals": []}
    try:
        for el in ET.parse(xp).getroot().iter():
            tag = el.tag.split("}")[-1].lower()
            if tag == "variable":
                nm = el.attrib.get("Name") or el.attrib.get("name")
                if nm: s["variables"][nm] = el.attrib.get("Value") or el.attrib.get("value")
            elif tag == "material":
                nm = el.attrib.get("Name") or el.attrib.get("name")
                if nm: s["materials"][nm] = dict(el.attrib)
            elif tag == "dielectric": s["dielectrics"].append(dict(el.attrib))
            elif tag == "layer": s["metals"].append(dict(el.attrib))
    except Exception as ex: s["xml_parse_error"] = str(ex)
    note = "Check SG13G2 XML manually for TopMetal2 sigma & thickness."
    for mn, ma in s["materials"].items():
        if "TOPMETAL2" in mn.upper():
            ss = ma.get("Conductivity") or ma.get("conductivity")
            if ss:
                try:
                    sig = float(ss); note = f"Material {mn}: sigma={sig:.3e} S/m -> R_sh(3.0 um)={(1/(sig*3e-6))*1e3:.2f} mOhm/sq (vs 7.5 placeholder!)"
                except ValueError: pass
    s["topmetal2_rsh_audit"] = note; return s

def _finalize_ports(pboxes: List[List[float]]) -> Tuple[Dict[str, Dict[str, Any]], List[float]]:
    pd = {"P":{"port":1,"layer":list(L_PORT_P),"box_um":[-23.0,-172.0,-13.0,-162.0]},"CT":{"port":2,"layer":list(L_PORT_CT),"box_um":[-5.0,-172.0,5.0,-162.0]},"N":{"port":3,"layer":list(L_PORT_N),"box_um":[13.0,-172.0,23.0,-162.0]}}
    if len(pboxes) == 3:
        for pn, pb in zip(("P","CT","N"), sorted(pboxes, key=lambda b: b[0])): pd[pn]["box_um"] = pb
    sg = [round(min(p["box_um"][0] for p in pd.values())-7.0,3), round(min(p["box_um"][1] for p in pd.values())-2.0,3), round(max(p["box_um"][2] for p in pd.values())+7.0,3), round(max(p["box_um"][3] for p in pd.values()),3)]
    return pd, sg

def _audit_klayout_db(gds_in: Path, gds_out: Path, dump_json: Path, db: Any, bname: str) -> Dict[str, Any]:
    ly = db.Layout(); ly.read(str(gds_in)); top = ly.top_cells()[0]; dbu = ly.dbu; bb = top.bbox()
    lcnt: Dict[str, int] = {}; offgrid = 0; vias = 0; pboxes: List[List[float]] = []; pins: List[Dict[str, Any]] = []; exp: Dict[str, List[List[List[float]]]] = {}
    for li in ly.layer_indices():
        info = ly.get_info(li); ld = (int(info.layer), int(info.datatype)); key = f"{ld[0]}/{ld[1]}"
        for sh in top.shapes(li).each():
            if sh.is_text():
                if ld == L_TM2_TEXT: t = sh.text; pins.append({"label":t.string,"x_um":round(t.x*dbu,3),"y_um":round(t.y*dbu,3)})
                continue
            if not (sh.is_box() or sh.is_polygon() or sh.is_path()): continue
            lcnt[key] = lcnt.get(key, 0) + 1
            if ld == L_TV2_DRAW: vias += 1
            if ld == L_TM2_PIN: pb = sh.bbox(); pboxes.append([round(pb.left*dbu,3),round(pb.bottom*dbu,3),round(pb.right*dbu,3),round(pb.top*dbu,3)])
            poly = sh.polygon.resolved_holes()
            if ld in (L_TM2_DRAW, L_TM1_DRAW, L_TV2_DRAW, L_TM2_PIN):
                for pt in poly.each_point_hull():
                    if abs(pt.x % SNAP_NM) != 0 or abs(pt.y % SNAP_NM) != 0: offgrid += 1
            if ld in EXPORT_LAYERS: exp.setdefault(key, []).append([[round(pt.x*dbu,4),round(pt.y*dbu,4)] for pt in poly.each_point_hull()])
    pins.sort(key=lambda d: d["x_um"]); pboxes.sort(key=lambda b: b[0]); pdefs, sg = _finalize_ports(pboxes)
    for pi in pdefs.values():
        x0,y0,x1,y1 = pi["box_um"]; top.shapes(ly.layer(pi["layer"][0], pi["layer"][1])).insert(db.Box(int(round(x0/dbu)),int(round(y0/dbu)),int(round(x1/dbu)),int(round(y1/dbu))))
    top.shapes(ly.layer(L_SUBGND[0], L_SUBGND[1])).insert(db.Box(int(round(sg[0]/dbu)),int(round(sg[1]/dbu)),int(round(sg[2]/dbu)),int(round(sg[3]/dbu))))
    gds_out.parent.mkdir(parents=True, exist_ok=True); ly.write(str(gds_out))
    bbu = [round(bb.left*dbu,4),round(bb.bottom*dbu,4),round(bb.right*dbu,4),round(bb.top*dbu,4)]
    dump_json.write_text(json.dumps({"bbox_um": bbu, "polygons_by_layer": exp}), encoding="utf-8")
    pl = {p["label"] for p in pins}
    return {"backend":bname,"input_gds":str(gds_in),"sha256":hashlib.sha256(gds_in.read_bytes()).hexdigest(),"size_bytes":gds_in.stat().st_size,"top_cell":top.name,"bbox_um":bbu,"layer_counts":dict(sorted(lcnt.items())),"topvia2_count":vias,"offgrid_vertices_50nm":offgrid,"pins_detected":pins,"pin_boxes_um":pboxes,"em_ports_gds":str(gds_out),"geom_dump_json":str(dump_json),"checks":{"has_P_CT_N_labels":{"P","CT","N"}.issubset(pl),"pin_box_count_eq_3":len(pboxes)==3,"topvia2_count_eq_32":vias==32,"grid_50nm_clean":offgrid==0,"ind_recog_present":"27/0" in lcnt,"tm2_nofill_present":"134/23" in lcnt},"port_definition":{"reference_mode":"3-port vertical via ports from local SUBGND (250/0) to TopMetal2 (134/0)","spiral_ground_clearance_um":round(-133.0-sg[3],2),"subgnd_bar_um":sg,"ports":pdefs}}

def _audit_klayout_cli(gds_in: Path, gds_out: Path, dump_json: Path, audit_json: Path) -> Dict[str, Any]:
    kb = shutil.which("klayout")
    if not kb: raise RuntimeError("klayout CLI missing")
    code = '''import hashlib, json, os
from pathlib import Path
import pya as db
gi, go, dj, aj = Path(os.environ["K130_GI"]), Path(os.environ["K130_GO"]), Path(os.environ["K130_DJ"]), Path(os.environ["K130_AJ"])
ly = db.Layout(); ly.read(str(gi)); top = ly.top_cells()[0]; dbu = ly.dbu; bb = top.bbox()
lcnt, off, vias, pboxes, pins, exp = {}, 0, 0, [], [], {}
for li in ly.layer_indices():
    inf = ly.get_info(li); ld = (int(inf.layer), int(inf.datatype)); k = f"{ld[0]}/{ld[1]}"
    for sh in top.shapes(li).each():
        if sh.is_text():
            if ld == (134,25): t=sh.text; pins.append({"label":t.string,"x_um":round(t.x*dbu,3),"y_um":round(t.y*dbu,3)})
            continue
        if not (sh.is_box() or sh.is_polygon() or sh.is_path()): continue
        lcnt[k] = lcnt.get(k,0)+1
        if ld == (133,0): vias += 1
        if ld == (134,2): b=sh.bbox(); pboxes.append([round(b.left*dbu,3),round(b.bottom*dbu,3),round(b.right*dbu,3),round(b.top*dbu,3)])
        poly = sh.polygon.resolved_holes()
        if ld in ((134,0),(126,0),(133,0),(134,2)):
            for pt in poly.each_point_hull():
                if abs(pt.x % 50) != 0 or abs(pt.y % 50) != 0: off += 1
        if ld in ((134,0),(126,0),(133,0)): exp.setdefault(k,[]).append([[round(pt.x*dbu,4),round(pt.y*dbu,4)] for pt in poly.each_point_hull()])
pins.sort(key=lambda d: d["x_um"]); pboxes.sort(key=lambda b: b[0])
pd = {"P":{"port":1,"layer":[201,0],"box_um":[-23.0,-172.0,-13.0,-162.0]},"CT":{"port":2,"layer":[202,0],"box_um":[-5.0,-172.0,5.0,-162.0]},"N":{"port":3,"layer":[203,0],"box_um":[13.0,-172.0,23.0,-162.0]}}
if len(pboxes)==3:
    for pn, pb in zip(("P","CT","N"), pboxes): pd[pn]["box_um"] = pb
sg = [round(min(p["box_um"][0] for p in pd.values())-7.0,3),round(min(p["box_um"][1] for p in pd.values())-2.0,3),round(max(p["box_um"][2] for p in pd.values())+7.0,3),round(max(p["box_um"][3] for p in pd.values()),3)]
for pi in pd.values():
    x0,y0,x1,y1 = pi["box_um"]; top.shapes(ly.layer(pi["layer"][0],pi["layer"][1])).insert(db.Box(int(round(x0/dbu)),int(round(y0/dbu)),int(round(x1/dbu)),int(round(y1/dbu))))
top.shapes(ly.layer(250,0)).insert(db.Box(int(round(sg[0]/dbu)),int(round(sg[1]/dbu)),int(round(sg[2]/dbu)),int(round(sg[3]/dbu))))
go.parent.mkdir(parents=True, exist_ok=True); ly.write(str(go))
bbu = [round(bb.left*dbu,4),round(bb.bottom*dbu,4),round(bb.right*dbu,4),round(bb.top*dbu,4)]
dj.write_text(json.dumps({"bbox_um":bbu,"polygons_by_layer":exp}), encoding="utf-8")
pl = {p["label"] for p in pins}
aj.write_text(json.dumps({"backend":"klayout_cli_pya","input_gds":str(gi),"sha256":hashlib.sha256(gi.read_bytes()).hexdigest(),"size_bytes":gi.stat().st_size,"top_cell":top.name,"bbox_um":bbu,"layer_counts":dict(sorted(lcnt.items())),"topvia2_count":vias,"offgrid_vertices_50nm":off,"pins_detected":pins,"pin_boxes_um":pboxes,"em_ports_gds":str(go),"geom_dump_json":str(dj),"checks":{"has_P_CT_N_labels":{"P","CT","N"}.issubset(pl),"pin_box_count_eq_3":len(pboxes)==3,"topvia2_count_eq_32":vias==32,"grid_50nm_clean":off==0,"ind_recog_present":"27/0" in lcnt,"tm2_nofill_present":"134/23" in lcnt},"port_definition":{"reference_mode":"3-port vertical via ports from local SUBGND (250/0) to TopMetal2 (134/0)","spiral_ground_clearance_um":round(-133.0-sg[3],2),"subgnd_bar_um":sg,"ports":pd}}, indent=2), encoding="utf-8")
'''
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tf:
        tf.write(code); tp = tf.name
    try:
        env = dict(os.environ, K130_GI=str(gds_in), K130_GO=str(gds_out), K130_DJ=str(dump_json), K130_AJ=str(audit_json))
        p = subprocess.run([kb,"-b","-zz","-r",tp], capture_output=True, text=True, env=env, timeout=60, check=False)
        if p.returncode != 0 or not audit_json.exists(): raise RuntimeError(f"klayout CLI rc={p.returncode}: {p.stdout} {p.stderr}")
        return json.loads(audit_json.read_text(encoding="utf-8"))
    finally:
        try: os.unlink(tp)
        except OSError: pass

def audit_and_annotate_gds(gi: Path, go: Path, dj: Path, aj: Path) -> Dict[str, Any]:
    if not gi.exists(): raise FileNotFoundError(f"GDSII not found: {gi}")
    errs = []
    try:
        import gdstk
        lib = gdstk.read_gds(str(gi)); top = lib.top_level()[0]; bb = top.bounding_box()
        off=0; lcnt: Dict[str,int]={}; vias=0; pboxes=[]; exp: Dict[str,list]={}
        for poly in top.polygons:
            ld=(int(poly.layer),int(poly.datatype)); k=f"{ld[0]}/{ld[1]}"; lcnt[k]=lcnt.get(k,0)+1
            if ld==L_TV2_DRAW: vias+=1
            if ld==L_TM2_PIN: pb=poly.bounding_box(); pboxes.append([round(pb[0][0],3),round(pb[0][1],3),round(pb[1][0],3),round(pb[1][1],3)])
            if ld in (L_TM2_DRAW,L_TM1_DRAW,L_TV2_DRAW,L_TM2_PIN):
                for vx,vy in poly.points:
                    if abs(vx/SNAP_UM-round(vx/SNAP_UM))>1e-3 or abs(vy/SNAP_UM-round(vy/SNAP_UM))>1e-3: off+=1
            if ld in EXPORT_LAYERS: exp.setdefault(k,[]).append([[round(float(x),4),round(float(y),4)] for x,y in poly.points])
        pins=sorted([{"label":lb.text,"x_um":round(lb.origin[0],3),"y_um":round(lb.origin[1],3)} for lb in top.labels], key=lambda d:d["x_um"])
        pboxes.sort(key=lambda b:b[0]); pd,sg=_finalize_ports(pboxes)
        for pi in pd.values(): x0,y0,x1,y1=pi["box_um"]; top.add(gdstk.rectangle((x0,y0),(x1,y1),layer=pi["layer"][0],datatype=pi["layer"][1]))
        top.add(gdstk.rectangle((sg[0],sg[1]),(sg[2],sg[3]),layer=L_SUBGND[0],datatype=L_SUBGND[1]))
        go.parent.mkdir(parents=True,exist_ok=True); lib.write_gds(str(go)); bbu=[round(bb[0][0],4),round(bb[0][1],4),round(bb[1][0],4),round(bb[1][1],4)]
        dj.write_text(json.dumps({"bbox_um":bbu,"polygons_by_layer":exp}), encoding="utf-8"); pl={p["label"] for p in pins}
        return {"backend":"gdstk","input_gds":str(gi),"sha256":hashlib.sha256(gi.read_bytes()).hexdigest(),"size_bytes":gi.stat().st_size,"top_cell":top.name,"bbox_um":bbu,"layer_counts":dict(sorted(lcnt.items())),"topvia2_count":vias,"offgrid_vertices_50nm":off,"pins_detected":pins,"pin_boxes_um":pboxes,"em_ports_gds":str(go),"geom_dump_json":str(dj),"checks":{"has_P_CT_N_labels":{"P","CT","N"}.issubset(pl),"pin_box_count_eq_3":len(pboxes)==3,"topvia2_count_eq_32":vias==32,"grid_50nm_clean":off==0,"ind_recog_present":"27/0" in lcnt,"tm2_nofill_present":"134/23" in lcnt},"port_definition":{"reference_mode":"3-port vertical via ports from local SUBGND (250/0) to TopMetal2 (134/0)","spiral_ground_clearance_um":round(-133.0-sg[3],2),"subgnd_bar_um":sg,"ports":pd}}
    except Exception as ex: errs.append(f"gdstk:{ex}")
    try:
        import klayout.db as db; return _audit_klayout_db(gi, go, dj, db, "klayout.db")
    except Exception as ex: errs.append(f"klayout.db:{ex}")
    try:
        import gdspy
        lib=gdspy.GdsLibrary(infile=str(gi)); top=lib.top_level()[0]; bb=top.get_bounding_box()
        off=0; lcnt={}; vias=0; pboxes=[]; exp={}
        for ld,plist in top.get_polygons(by_spec=True).items():
            k=f"{ld[0]}/{ld[1]}"; lcnt[k]=len(plist)
            if ld==L_TV2_DRAW: vias=len(plist)
            for pts in plist:
                if ld==L_TM2_PIN: pboxes.append([round(float(pts[:,0].min()),3),round(float(pts[:,1].min()),3),round(float(pts[:,0].max()),3),round(float(pts[:,1].max()),3)])
                if ld in (L_TM2_DRAW,L_TM1_DRAW,L_TV2_DRAW,L_TM2_PIN):
                    for vx,vy in pts:
                        if abs(vx/SNAP_UM-round(vx/SNAP_UM))>1e-3 or abs(vy/SNAP_UM-round(vy/SNAP_UM))>1e-3: off+=1
                if ld in EXPORT_LAYERS: exp.setdefault(k,[]).append([[round(float(x),4),round(float(y),4)] for x,y in pts])
        pins=sorted([{"label":lb.text,"x_um":round(float(lb.position[0]),3),"y_um":round(float(lb.position[1]),3)} for lb in top.labels], key=lambda d:d["x_um"])
        pboxes.sort(key=lambda b:b[0]); pd,sg=_finalize_ports(pboxes)
        for pi in pd.values(): x0,y0,x1,y1=pi["box_um"]; top.add(gdspy.Rectangle((x0,y0),(x1,y1),layer=pi["layer"][0],datatype=pi["layer"][1]))
        top.add(gdspy.Rectangle((sg[0],sg[1]),(sg[2],sg[3]),layer=L_SUBGND[0],datatype=L_SUBGND[1]))
        go.parent.mkdir(parents=True,exist_ok=True); lib.write_gds(str(go)); bbu=[round(float(bb[0][0]),4),round(float(bb[0][1]),4),round(float(bb[1][0]),4),round(float(bb[1][1]),4)]
        dj.write_text(json.dumps({"bbox_um":bbu,"polygons_by_layer":exp}), encoding="utf-8"); pl={p["label"] for p in pins}
        return {"backend":"gdspy","input_gds":str(gi),"sha256":hashlib.sha256(gi.read_bytes()).hexdigest(),"size_bytes":gi.stat().st_size,"top_cell":top.name,"bbox_um":bbu,"layer_counts":dict(sorted(lcnt.items())),"topvia2_count":vias,"offgrid_vertices_50nm":off,"pins_detected":pins,"pin_boxes_um":pboxes,"em_ports_gds":str(go),"geom_dump_json":str(dj),"checks":{"has_P_CT_N_labels":{"P","CT","N"}.issubset(pl),"pin_box_count_eq_3":len(pboxes)==3,"topvia2_count_eq_32":vias==32,"grid_50nm_clean":off==0,"ind_recog_present":"27/0" in lcnt,"tm2_nofill_present":"134/23" in lcnt},"port_definition":{"reference_mode":"3-port vertical via ports from local SUBGND (250/0) to TopMetal2 (134/0)","spiral_ground_clearance_um":round(-133.0-sg[3],2),"subgnd_bar_um":sg,"ports":pd}}
    except Exception as ex: errs.append(f"gdspy:{ex}")
    try: return _audit_klayout_cli(gi, go, dj, aj)
    except Exception as ex: errs.append(f"klayout_cli:{ex}")
    raise RuntimeError("All GDS backends failed: " + " | ".join(errs))

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--gds", default="silicon/gds/kneel130_dco_ind_2n0.gds"); ap.add_argument("--out", default="em_a08_results/preflight"); args = ap.parse_args()
    od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    res, tools = get_system_resources(), inspect_tools(); xp = select_sg13g2_stackup_xml(tools); stk = parse_stackup_summary(xp)
    gm, gerr = None, None
    try: gm = audit_and_annotate_gds(Path(args.gds).resolve(), od/"kneel130_dco_ind_2n0_em_ports.gds", od/"em_geom_dump.json", od/"klayout_cli_audit.json")
    except Exception as ex: gerr = f"{ex}\n{traceback.format_exc()[-800:]}"
    ok = bool(gm and all(gm["checks"].values()))
    rep = {"assumption_id":"A-08","status":"OPEN_PREFLIGHT","resources":res,"tools":tools,"selected_stackup_xml":str(xp) if xp else None,"stackup_summary":stk,"geometry_audit":gm,"geometry_error":gerr,"all_geometry_checks_passed":ok}
    (od/"em_preflight_report.json").write_text(json.dumps(rep, indent=2)+"\n", encoding="utf-8")
    ls = ["### Macro #2 EM Preflight Audit (`A-08` — Status: `OPEN`)", f"- **Host:** `{res['cpu_count']}` vCPU | `{res['mem_total_gb']} GB` RAM | `python={res['python_exe']}` (`{res['python']}`)"]
    ls.append(f"- **GDSII (`{gm['backend']}`):** `{gm['top_cell']}` ({gm['size_bytes']} B, `TopVia2`={gm['topvia2_count']}/32, offgrid={gm['offgrid_vertices_50nm']}, SUBGND clearance=`{gm['port_definition']['spiral_ground_clearance_um']} um`)" if gm else f"- **GDSII Audit ERROR:** `{gerr}`")
    ls += [f"- **Stackup XML:** `{stk.get('path')}` | {stk.get('topmetal2_rsh_audit')}", f"- **`gds2palace` dirs:** `{tools['foss_layout']['gds2palace_dirs']}`", "", "| Tool / Package | Status / Version |", "| :--- | :--- |"]
    for bn, bi in tools["binaries"].items(): ls.append(f"| `{bn}` | `{(bi['first_lines'][0] if bi['first_lines'] else ('found' if bi['found'] else 'MISSING'))[:64]}` |")
    for pn, pv in tools["python_packages"].items(): ls.append(f"| `py:{pn}` | `{pv or 'MISSING'}` |")
    md = "\n".join(ls) + "\n"; (od/"em_preflight_summary.md").write_text(md, encoding="utf-8"); print(md)
    return 0 if ok else 1

if __name__ == "__main__": raise SystemExit(main())
