#!/usr/bin/env python3
"""KNEEL-130 Macro #2 EM Preflight Audit (excludes symbol XMLs, gds2palace 0.8.0 probe)."""
from __future__ import annotations
import argparse, hashlib, importlib, importlib.metadata, inspect, json, os, platform, shutil, subprocess, sys, tempfile, traceback
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

L_TM2_DRAW, L_TM2_PIN, L_TM2_TEXT = (134, 0), (134, 2), (134, 25)
L_TV2_DRAW, L_TM1_DRAW, L_IND_DRAW = (133, 0), (126, 0), (27, 0)
L_PORT_P, L_PORT_CT, L_PORT_N, L_SUBGND = (201, 0), (202, 0), (203, 0), (250, 0)
SNAP_UM, SNAP_NM, EXPORT_LAYERS = 0.05, 50, ((134, 0), (126, 0), (133, 0))
EXCLUDED_XML_PARTS = ("libs.ref", "qucs-s", "stdcell", "/sym/", "\\sym\\")

def _is_stackup_candidate(p: Path) -> bool:
    s = str(p).lower(); nm = p.name.lower()
    return (not any(b in s for b in EXCLUDED_XML_PARTS)) and ("sg13g2" in nm or "sg13_" in nm) and nm.endswith(".xml")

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
        hits = [str(p) for p in sorted(ft.glob("*")) if any(k in p.name.lower() for k in ("palace","openems","gds2","snp2le","csx","gmsh","gds"))]
        for pat in ("run_palace","combine_snp","palace","openEMS","snp2le"):
            hits += [str(m) for m in sorted(ft.rglob(pat)) if len(m.parts) <= 7]
        out["em_matches"] = sorted(set(hits))[:60]
        out["extra_xmls"] = sorted(str(p) for p in ft.rglob("*.xml") if _is_stackup_candidate(p))[:40]
    for ex in (Path("/foss/designs"), Path("/opt/venv"), Path("/usr/local/lib")):
        if ex.exists():
            for m in sorted(ex.rglob("*gds2palace*")):
                if len(m.parts) <= 7 and m.is_dir():
                    out["gds2palace_dirs"].append(str(m))
                    out["extra_xmls"] += sorted(str(p) for p in m.rglob("*.xml") if _is_stackup_candidate(p))[:20]
    out["gds2palace_dirs"] = sorted(set(out["gds2palace_dirs"]))[:20]
    out["extra_xmls"] = sorted(set(out["extra_xmls"]))[:40]
    return out

def inspect_tools() -> Dict[str, Any]:
    foss = discover_foss_layout()
    bins = {"palace":["palace","--help"],"run_palace":["run_palace","--help"],"combine_snp":["combine_snp","--help"],"mpirun":["mpirun","--version"],"openEMS":["openEMS","--version"],"snp2le":["snp2le","--help"],"gmsh":["gmsh","--version"],"ngspice":["ngspice","--version"],"klayout":["klayout","-v"],"openvaf":["openvaf","--version"]}
    bin_rep = {k: (lambda p: dict(run_cmd(c) if p else {"found":False,"rc":127,"first_lines":[]}, path=p))(shutil.which(k)) for k, c in bins.items()}
    py_rep = {k: pkg_version(k) for k in ("gds2palace","gds2openEMS","snp2le","gdstk","gdspy","klayout","gmsh","shapely","numpy","scipy","matplotlib","scikit-rf","openEMS","CSXCAD","gdsfactory")}
    g2p_info: Dict[str, Any] = {"installed": False, "submodules": {}, "stackup_files": [], "signatures": {}}
    try:
        g2p = importlib.import_module("gds2palace"); gd = Path(inspect.getfile(g2p)).resolve().parent
        g2p_info.update({"installed": True, "module_dir": str(gd), "version": str(getattr(g2p,"__version__",pkg_version("gds2palace"))), "top_attrs": [a for a in dir(g2p) if not a.startswith("_")], "stackup_files": sorted(str(p) for p in gd.rglob("*.xml") if _is_stackup_candidate(p))})
        for sub in ("utilities","stackup_reader","simulation_setup","gds_reader","util_utilities","util_stackup_reader","util_simulation_setup","util_gds_reader"):
            obj = getattr(g2p, sub, None)
            if obj is not None:
                g2p_info["submodules"][sub] = [a for a in dir(obj) if not a.startswith("_")]
                for fn in ("read_substrate","read_gds","create_palace","simulation_port","get_stackup_path"):
                    f = getattr(obj, fn, None)
                    if callable(f):
                        try: g2p_info["signatures"][f"{sub}.{fn}"] = str(inspect.signature(f))
                        except Exception: pass
        um = getattr(g2p,"utilities",None) or getattr(g2p,"util_utilities",None)
        if um and hasattr(um,"get_stackup_path"):
            for cx in ("SG13G2_FEM_200um.xml","SG13G2_200um.xml","SG13G2_FEM_300um.xml","SG13G2_300um.xml"):
                try:
                    sp = um.get_stackup_path(cx)
                    if sp and Path(sp).exists(): g2p_info["stackup_files"].append(str(sp))
                except Exception: pass
        g2p_info["stackup_files"] = sorted(set(g2p_info["stackup_files"]))
    except Exception as ex: g2p_info["error"] = str(ex)
    pr = Path(os.environ.get("PDK_ROOT","/foss/pdks")); pd = pr / os.environ.get("PDK","ihp-sg13g2"); td = pd / "libs.tech"
    px = []
    if td.exists():
        for st in (td/"palace", td/"openems", td/"elmer", td):
            if st.exists(): px += [str(p) for p in sorted(st.rglob("*.xml")) if _is_stackup_candidate(p)]
    return {"pythonpath_env":os.environ.get("PYTHONPATH",""),"foss_layout":foss,"binaries":bin_rep,"python_packages":py_rep,"gds2palace_probe":g2p_info,"pdk_root":str(pr),"pdk_dir_exists":pd.exists(),"pdk_xml_candidates":sorted(set(px+foss["extra_xmls"]))[:40],"ngspice_models_exists":(pd/"libs.tech/ngspice/models").exists()}

def select_sg13g2_stackup_xml(t: Dict[str, Any]) -> Optional[Path]:
    raw = t.get("gds2palace_probe",{}).get("stackup_files",[]) + t.get("pdk_xml_candidates",[])
    cands = [c for c in raw if _is_stackup_candidate(Path(c))]
    if not cands: return None
    pri = ("SG13G2_FEM_200um.xml","SG13G2_200um.xml","SG13G2_FEM_300um.xml","SG13G2_300um.xml","SG13G2_FEM_200um_passi3D.xml","SG13G2.xml")
    for pn in pri:
        for c in cands:
            if Path(c).name==pn and all(x not in c.lower() for x in ("legacy","nosub","previous")): return Path(c)
    for pn in pri:
        for c in cands:
            if Path(c).name==pn: return Path(c)
    for kw in ("palace","openems"):
        for c in cands:
            if kw in c.lower() and "nosub" not in c.lower(): return Path(c)
    return Path(cands[0])

def parse_stackup_summary(xp: Optional[Path]) -> Dict[str, Any]:
    if not xp or not xp.exists(): return {"found": False, "path": None, "warning": "No valid SG13G2 stackup XML found."}
    s: Dict[str, Any] = {"found":True,"path":str(xp),"variables":{},"materials":{},"dielectrics":[],"metals":[],"layer_names":[],"xml_preview_lines":xp.read_text(encoding="utf-8",errors="replace").splitlines()[:35]}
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
            elif tag in ("layer","conductor","metal","via"):
                s["metals"].append(dict(el.attrib))
                nm = el.attrib.get("Name") or el.attrib.get("name")
                if nm: s["layer_names"].append(nm)
    except Exception as ex: s["xml_parse_error"] = str(ex)
    note = "Check SG13G2 XML manually for TopMetal2 sigma & thickness."
    for mn, ma in s["materials"].items():
        if "TOPMETAL2" in mn.upper():
            ss = ma.get("Conductivity") or ma.get("conductivity")
            if ss:
                try: sig=float(ss); note=f"Material {mn}: sigma={sig:.3e} S/m -> R_sh(3.0 um)={(1/(sig*3e-6))*1e3:.2f} mOhm/sq (vs 7.5 placeholder!)"
                except ValueError: note=f"Material {mn}: raw Conductivity={ss!r}"
    s["topmetal2_rsh_audit"] = note; return s

def _finalize_ports(pb: List[List[float]]) -> Tuple[Dict[str, Dict[str, Any]], List[float]]:
    pd = {"P":{"port":1,"layer":list(L_PORT_P),"box_um":[-23.0,-172.0,-13.0,-162.0]},"CT":{"port":2,"layer":list(L_PORT_CT),"box_um":[-5.0,-172.0,5.0,-162.0]},"N":{"port":3,"layer":list(L_PORT_N),"box_um":[13.0,-172.0,23.0,-162.0]}}
    if len(pb)==3:
        for pn, b in zip(("P","CT","N"), sorted(pb, key=lambda x:x[0])): pd[pn]["box_um"]=b
    return pd, [round(min(p["box_um"][0] for p in pd.values())-7,3),round(min(p["box_um"][1] for p in pd.values())-2,3),round(max(p["box_um"][2] for p in pd.values())+7,3),round(max(p["box_um"][3] for p in pd.values()),3)]

def _audit_klayout_db(gi: Path, go: Path, dj: Path, db: Any, bn: str) -> Dict[str, Any]:
    ly = db.Layout(); ly.read(str(gi)); top = ly.top_cells()[0]; dbu = ly.dbu; bb = top.bbox()
    lcnt: Dict[str,int]={}; off=0; vias=0; pboxes=[]; pins=[]; exp: Dict[str,list]={}
    for li in ly.layer_indices():
        inf = ly.get_info(li); ld = (int(inf.layer),int(inf.datatype)); k = f"{ld[0]}/{ld[1]}"
        for sh in top.shapes(li).each():
            if sh.is_text():
                if ld==L_TM2_TEXT: t=sh.text; pins.append({"label":t.string,"x_um":round(t.x*dbu,3),"y_um":round(t.y*dbu,3)})
                continue
            if not (sh.is_box() or sh.is_polygon() or sh.is_path()): continue
            lcnt[k]=lcnt.get(k,0)+1
            if ld==L_TV2_DRAW: vias+=1
            if ld==L_TM2_PIN: b=sh.bbox(); pboxes.append([round(b.left*dbu,3),round(b.bottom*dbu,3),round(b.right*dbu,3),round(b.top*dbu,3)])
            poly=sh.polygon.resolved_holes()
            if ld in (L_TM2_DRAW,L_TM1_DRAW,L_TV2_DRAW,L_TM2_PIN):
                for pt in poly.each_point_hull():
                    if abs(pt.x%SNAP_NM)!=0 or abs(pt.y%SNAP_NM)!=0: off+=1
            if ld in EXPORT_LAYERS: exp.setdefault(k,[]).append([[round(pt.x*dbu,4),round(pt.y*dbu,4)] for pt in poly.each_point_hull()])
    pins.sort(key=lambda d:d["x_um"]); pboxes.sort(key=lambda b:b[0]); pd,sg=_finalize_ports(pboxes)
    for pi in pd.values(): x0,y0,x1,y1=pi["box_um"]; top.shapes(ly.layer(pi["layer"][0],pi["layer"][1])).insert(db.Box(int(round(x0/dbu)),int(round(y0/dbu)),int(round(x1/dbu)),int(round(y1/dbu))))
    top.shapes(ly.layer(L_SUBGND[0],L_SUBGND[1])).insert(db.Box(int(round(sg[0]/dbu)),int(round(sg[1]/dbu)),int(round(sg[2]/dbu)),int(round(sg[3]/dbu))))
    go.parent.mkdir(parents=True,exist_ok=True); ly.write(str(go)); bbu=[round(bb.left*dbu,4),round(bb.bottom*dbu,4),round(bb.right*dbu,4),round(bb.top*dbu,4)]
    dj.write_text(json.dumps({"bbox_um":bbu,"polygons_by_layer":exp}),encoding="utf-8"); pl={p["label"] for p in pins}
    return {"backend":bn,"input_gds":str(gi),"sha256":hashlib.sha256(gi.read_bytes()).hexdigest(),"size_bytes":gi.stat().st_size,"top_cell":top.name,"bbox_um":bbu,"layer_counts":dict(sorted(lcnt.items())),"topvia2_count":vias,"offgrid_vertices_50nm":off,"pins_detected":pins,"pin_boxes_um":pboxes,"em_ports_gds":str(go),"geom_dump_json":str(dj),"checks":{"has_P_CT_N_labels":{"P","CT","N"}.issubset(pl),"pin_box_count_eq_3":len(pboxes)==3,"topvia2_count_eq_32":vias==32,"grid_50nm_clean":off==0,"ind_recog_present":"27/0" in lcnt,"tm2_nofill_present":"134/23" in lcnt},"port_definition":{"reference_mode":"3-port vertical via ports from local SUBGND (250/0) to TopMetal2 (134/0)","spiral_ground_clearance_um":round(-133.0-sg[3],2),"subgnd_bar_um":sg,"ports":pd}}

def audit_and_annotate_gds(gi: Path, go: Path, dj: Path) -> Dict[str, Any]:
    if not gi.exists(): raise FileNotFoundError(f"GDSII not found: {gi}")
    import klayout.db as db; return _audit_klayout_db(gi, go, dj, db, "klayout.db")

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--gds", default="silicon/gds/kneel130_dco_ind_2n0.gds"); ap.add_argument("--out", default="em_a08_results/preflight"); args = ap.parse_args()
    od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    res, tools = get_system_resources(), inspect_tools(); xp = select_sg13g2_stackup_xml(tools); stk = parse_stackup_summary(xp)
    gm, gerr = None, None
    try: gm = audit_and_annotate_gds(Path(args.gds).resolve(), od/"kneel130_dco_ind_2n0_em_ports.gds", od/"em_geom_dump.json")
    except Exception as ex: gerr = f"{ex}\n{traceback.format_exc()[-800:]}"
    ok = bool(gm and all(gm["checks"].values()))
    rep = {"assumption_id":"A-08","status":"OPEN_PREFLIGHT","resources":res,"tools":tools,"selected_stackup_xml":str(xp) if xp else None,"stackup_summary":stk,"geometry_audit":gm,"geometry_error":gerr,"all_geometry_checks_passed":ok}
    (od/"em_preflight_report.json").write_text(json.dumps(rep, indent=2)+"\n", encoding="utf-8")
    ls = ["### Macro #2 EM Preflight Audit (`A-08` — Status: `OPEN`)", f"- **Host:** `{res['cpu_count']}` vCPU | `{res['mem_total_gb']} GB` RAM (`{res['mem_avail_gb']} GB` avail) | `python={res['python_exe']}` (`{res['python']}`)", f"- **GDSII (`{gm['backend']}`):** `{gm['top_cell']}` ({gm['size_bytes']} B, `TopVia2`={gm['topvia2_count']}/32, offgrid={gm['offgrid_vertices_50nm']}, SUBGND clearance=`{gm['port_definition']['spiral_ground_clearance_um']} um`)" if gm else f"- **GDSII ERROR:** `{gerr}`", f"- **Stackup XML:** `{stk.get('path')}` | {stk.get('topmetal2_rsh_audit')}", f"- **XML Layers:** `{stk.get('layer_names',[])[:24]}`", f"- **gds2palace:** `{tools['gds2palace_probe'].get('version')}` | sigs=`{list(tools['gds2palace_probe'].get('signatures',{}).keys())}`", "", "| Tool / Package | Status / Version |", "| :--- | :--- |"]
    for bn, bi in tools["binaries"].items(): ls.append(f"| `{bn}` | `{(bi['first_lines'][0] if bi['first_lines'] else ('found' if bi['found'] else 'MISSING'))[:64]}` |")
    for pn, pv in tools["python_packages"].items(): ls.append(f"| `py:{pn}` | `{pv or 'MISSING'}` |")
    md = "\n".join(ls)+"\n"; (od/"em_preflight_summary.md").write_text(md, encoding="utf-8"); print(md); return 0 if ok else 1

if __name__ == "__main__": raise SystemExit(main())
