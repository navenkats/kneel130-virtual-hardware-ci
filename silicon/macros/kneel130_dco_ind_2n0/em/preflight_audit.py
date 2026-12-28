#!/usr/bin/env python3
"""KNEEL-130 Macro #2 Track A EM Preflight Audit (A-08 stays OPEN)."""
from __future__ import annotations
import argparse, hashlib, importlib, importlib.metadata, importlib.util, inspect, json, os, platform, shutil, subprocess, sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

L_TM2_DRAW, L_TM2_PIN, L_TM2_TEXT = (134, 0), (134, 2), (134, 25)
L_TV2_DRAW, L_TM1_DRAW, L_IND_DRAW = (133, 0), (126, 0), (27, 0)
L_PORT_P, L_PORT_CT, L_PORT_N, L_SUBGND = (201, 0), (202, 0), (203, 0), (250, 0)
SNAP_UM = 0.05

def run_cmd(cmd: List[str], timeout: int = 15) -> Dict[str, Any]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        out = (p.stdout or p.stderr or "").strip().splitlines()
        return {"cmd": " ".join(cmd), "rc": p.returncode, "first_lines": out[:6], "found": True}
    except FileNotFoundError:
        return {"cmd": " ".join(cmd), "rc": 127, "first_lines": [], "found": False}
    except Exception as exc:
        return {"cmd": " ".join(cmd), "rc": -1, "first_lines": [str(exc)], "found": False}

def pkg_version(name: str) -> Optional[str]:
    try: return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError: pass
    try: return str(getattr(importlib.import_module(name.replace("-", "_")), "__version__", "installed"))
    except Exception: return None

def get_system_resources() -> Dict[str, Any]:
    info: Dict[str, Any] = {"platform": platform.platform(), "python": sys.version.split()[0], "cpu_count": os.cpu_count() or 1, "mem_total_gb": None, "mem_avail_gb": None, "disk_free_gb": None}
    try:
        vals = {ln.split()[0][:-1]: int(ln.split()[1]) for ln in Path("/proc/meminfo").read_text().splitlines() if len(ln.split()) >= 2 and ln.split()[0].endswith(":")}
        if "MemTotal" in vals: info["mem_total_gb"] = round(vals["MemTotal"] / (1024*1024), 2)
        if "MemAvailable" in vals: info["mem_avail_gb"] = round(vals["MemAvailable"] / (1024*1024), 2)
    except Exception: pass
    try: info["disk_free_gb"] = round(shutil.disk_usage(Path.cwd()).free / (1024**3), 2)
    except Exception: pass
    return info

def inspect_tools() -> Dict[str, Any]:
    bins = {"palace":["palace","--help"],"palace-real":["palace-real","--help"],"mpirun":["mpirun","--version"],"openEMS":["openEMS","--version"],"snp2le":["snp2le","--help"],"gmsh":["gmsh","--version"],"ngspice":["ngspice","--version"],"klayout":["klayout","-v"],"openvaf":["openvaf","--version"]}
    bin_rep = {}
    for k, c in bins.items():
        p = shutil.which(k)
        e = run_cmd(c) if p else {"found": False, "rc": 127, "first_lines": []}
        e["path"] = p; bin_rep[k] = e
    pkgs = ["gds2palace","gds2openEMS","snp2le","gdstk","gdspy","gmsh","shapely","numpy","scipy","matplotlib","scikit-rf","openEMS","CSXCAD","klayout"]
    py_rep = {k: pkg_version(k) for k in pkgs}
    g2p_info: Dict[str, Any] = {"installed": False, "submodules": {}, "stackup_files": []}
    try:
        g2p = importlib.import_module("gds2palace")
        gd = Path(inspect.getfile(g2p)).resolve().parent
        g2p_info.update({"installed": True, "module_dir": str(gd), "version": str(getattr(g2p, "__version__", pkg_version("gds2palace"))), "top_attrs": [a for a in dir(g2p) if not a.startswith("_")]})
        for sub in ("utilities","stackup_reader","simulation_setup","gds_reader","palace_model"):
            try: g2p_info["submodules"][sub] = [a for a in dir(importlib.import_module(f"gds2palace.{sub}")) if not a.startswith("_")]
            except Exception as ex: g2p_info["submodules"][sub] = f"IMPORT_ERR: {ex}"
        g2p_info["stackup_files"] = sorted(str(p) for p in gd.rglob("*.xml") if "SG13G2" in p.name.upper())
    except Exception as ex: g2p_info["error"] = str(ex)
    pdk_root = Path(os.environ.get("PDK_ROOT", "/foss/pdks")); pdk_dir = pdk_root / os.environ.get("PDK", "ihp-sg13g2")
    extra_xmls = sorted(str(p) for p in pdk_dir.rglob("*.xml") if "SG13" in p.name.upper())[:20] if pdk_dir.exists() else []
    s_hlp = run_cmd(["snp2le", "--help"], 10)
    if not s_hlp.get("found"): s_hlp = run_cmd([sys.executable, "-m", "snp2le", "--help"], 10)
    return {"binaries": bin_rep, "python_packages": py_rep, "gds2palace_probe": g2p_info, "pdk_root": str(pdk_root), "pdk_dir_exists": pdk_dir.exists(), "pdk_xml_candidates": extra_xmls, "ngspice_models_dir": str(pdk_dir / "libs.tech/ngspice/models"), "ngspice_models_exists": (pdk_dir / "libs.tech/ngspice/models").exists(), "snp2le_help_rc": s_hlp.get("rc")}

def select_sg13g2_stackup_xml(tool_report: Dict[str, Any]) -> Optional[Path]:
    cands = tool_report.get("gds2palace_probe", {}).get("stackup_files", []) + tool_report.get("pdk_xml_candidates", [])
    if not cands: return None
    for pn in ("SG13G2_FEM_200um.xml","SG13G2_FEM_300um.xml","SG13G2_200um.xml","SG13G2_300um.xml","SG13G2.xml"):
        for c in cands:
            if Path(c).name == pn and "legacy" not in c.lower(): return Path(c)
    for pn in ("SG13G2_FEM_200um.xml","SG13G2_FEM_300um.xml","SG13G2_200um.xml","SG13G2_300um.xml","SG13G2.xml"):
        for c in cands:
            if Path(c).name == pn: return Path(c)
    return Path(cands[0])

def parse_stackup_summary(xml_path: Optional[Path]) -> Dict[str, Any]:
    if not xml_path or not xml_path.exists(): return {"found": False, "path": None, "warning": "No SG13G2 XML found."}
    s: Dict[str, Any] = {"found": True, "path": str(xml_path), "variables": {}, "materials": {}, "dielectrics": [], "metals": []}
    try:
        for el in ET.parse(xml_path).getroot().iter():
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
                    sig = float(ss); rsh = (1.0 / (sig * 3.0e-6)) * 1e3
                    note = f"Material {mn}: sigma={sig:.3e} S/m -> R_sh(3.0 um)={rsh:.2f} mOhm/sq (vs 7.5 placeholder!)"
                except ValueError: pass
    s["topmetal2_rsh_audit"] = note; return s

def audit_and_annotate_gds(gds_in: Path, gds_out: Path) -> Dict[str, Any]:
    if not gds_in.exists(): raise FileNotFoundError(f"Committed GDSII not found: {gds_in}")
    if importlib.util.find_spec("gdstk") is None: raise RuntimeError("gdstk Python package required.")
    import gdstk
    lib = gdstk.read_gds(str(gds_in)); top = lib.top_level()[0]
    bb = top.bounding_box(); offgrid = 0; lcnt: Dict[str, int] = {}; vias = 0; pboxes: List[List[float]] = []
    for poly in top.polygons:
        k = f"{poly.layer}/{poly.datatype}"; lcnt[k] = lcnt.get(k, 0) + 1
        if (poly.layer, poly.datatype) == L_TV2_DRAW: vias += 1
        if (poly.layer, poly.datatype) == L_TM2_PIN:
            pb = poly.bounding_box(); pboxes.append([round(pb[0][0],3), round(pb[0][1],3), round(pb[1][0],3), round(pb[1][1],3)])
        if (poly.layer, poly.datatype) in (L_TM2_DRAW, L_TM1_DRAW, L_TV2_DRAW, L_TM2_PIN):
            for vx, vy in poly.points:
                if abs(vx/SNAP_UM - round(vx/SNAP_UM)) > 1e-3 or abs(vy/SNAP_UM - round(vy/SNAP_UM)) > 1e-3: offgrid += 1
    pins = sorted([{"label": lb.text, "x_um": round(lb.origin[0],3), "y_um": round(lb.origin[1],3)} for lb in top.labels], key=lambda d: d["x_um"])
    pboxes = sorted(pboxes, key=lambda b: b[0])
    pdefs = {"P":{"port":1,"layer":L_PORT_P,"box_um":[-23.0,-172.0,-13.0,-162.0]},"CT":{"port":2,"layer":L_PORT_CT,"box_um":[-5.0,-172.0,5.0,-162.0]},"N":{"port":3,"layer":L_PORT_N,"box_um":[13.0,-172.0,23.0,-162.0]}}
    if len(pboxes) == 3:
        for pn, pb in zip(("P","CT","N"), pboxes): pdefs[pn]["box_um"] = pb
    for pi in pdefs.values():
        x0,y0,x1,y1 = pi["box_um"]; top.add(gdstk.rectangle((x0,y0),(x1,y1), layer=pi["layer"][0], datatype=pi["layer"][1]))
    sg = [round(min(p["box_um"][0] for p in pdefs.values())-7.0,3), round(min(p["box_um"][1] for p in pdefs.values())-2.0,3), round(max(p["box_um"][2] for p in pdefs.values())+7.0,3), round(max(p["box_um"][3] for p in pdefs.values()),3)]
    top.add(gdstk.rectangle((sg[0],sg[1]),(sg[2],sg[3]), layer=L_SUBGND[0], datatype=L_SUBGND[1]))
    gds_out.parent.mkdir(parents=True, exist_ok=True); lib.write_gds(str(gds_out))
    plabs = {p["label"] for p in pins}
    chks = {"has_P_CT_N_labels":{"P","CT","N"}.issubset(plabs),"pin_box_count_eq_3":len(pboxes)==3,"topvia2_count_eq_32":vias==32,"grid_50nm_clean":offgrid==0,"ind_recog_present":"27/0" in lcnt,"tm2_nofill_present":"134/23" in lcnt}
    return {"input_gds":str(gds_in),"sha256":hashlib.sha256(gds_in.read_bytes()).hexdigest(),"size_bytes":gds_in.stat().st_size,"top_cell":top.name,"bbox_um":[round(bb[0][0],4),round(bb[0][1],4),round(bb[1][0],4),round(bb[1][1],4)] if bb else None,"layer_counts":dict(sorted(lcnt.items())),"topvia2_count":vias,"offgrid_vertices_50nm":offgrid,"pins_detected":pins,"pin_boxes_um":pboxes,"em_ports_gds":str(gds_out),"checks":chks,"port_definition":{"reference_mode":"3-port vertical via ports from local SUBGND (250/0) to TopMetal2 (134/0)","spiral_ground_clearance_um":round(-133.0-sg[3],2),"subgnd_bar_um":sg,"ports":{k:{"port":v["port"],"layer":list(v["layer"]),"box_um":v["box_um"]} for k,v in pdefs.items()}}}

def main() -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--gds", default="silicon/gds/kneel130_dco_ind_2n0.gds"); ap.add_argument("--out", default="em_a08_results/preflight"); args = ap.parse_args()
    od = Path(args.out).resolve(); od.mkdir(parents=True, exist_ok=True)
    res, tools = get_system_resources(), inspect_tools()
    xp = select_sg13g2_stackup_xml(tools); stk = parse_stackup_summary(xp)
    gm = audit_and_annotate_gds(Path(args.gds).resolve(), od / "kneel130_dco_ind_2n0_em_ports.gds")
    rep = {"assumption_id":"A-08","status":"OPEN_PREFLIGHT","resources":res,"tools":tools,"selected_stackup_xml":str(xp) if xp else None,"stackup_summary":stk,"geometry_audit":gm,"rsh_discrepancy_flag":{"placeholder_mOhm_sq":7.5,"ihp_typical_mOhm_sq":11.0},"all_geometry_checks_passed":all(gm["checks"].values())}
    (od / "em_preflight_report.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    ls = ["### Macro #2 EM Preflight Audit (`A-08` — Status: `OPEN`)", f"- **Host:** `{res['cpu_count']}` vCPU | `{res['mem_total_gb']} GB` RAM (`{res['mem_avail_gb']} GB` avail) | `{res['disk_free_gb']} GB` free", f"- **GDSII:** `{gm['top_cell']}` ({gm['size_bytes']} B, `TopVia2`={gm['topvia2_count']}/32, offgrid={gm['offgrid_vertices_50nm']}, SUBGND clearance=`{gm['port_definition']['spiral_ground_clearance_um']} um`)", f"- **Stackup XML:** `{stk.get('path')}` | {stk.get('topmetal2_rsh_audit')}", "- **Discrepancy Flagged:** `7.5 mOhm/sq` placeholder (`1.251 ohm`) vs `11.0 mOhm/sq` SG13G2 typical (`~1.83 ohm` DC pre-skin).", "", "| Tool / Package | Status / Version |", "| :--- | :--- |"]
    for bn, bi in tools["binaries"].items(): ls.append(f"| `{bn}` | `{(bi['first_lines'][0] if bi['first_lines'] else ('found' if bi['found'] else 'MISSING'))[:64]}` |")
    for pn, pv in tools["python_packages"].items(): ls.append(f"| `py:{pn}` | `{pv or 'MISSING'}` |")
    md = "\n".join(ls) + "\n"; (od / "em_preflight_summary.md").write_text(md, encoding="utf-8"); print(md)
    return 0 if rep["all_geometry_checks_passed"] else 1

if __name__ == "__main__": raise SystemExit(main())
