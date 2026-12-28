#!/usr/bin/env python3
"""Macro #3 non-freezing PSP103/OSDI readiness smoke probe (UNFROZEN sizing)."""
from __future__ import annotations
import json, os, re, shutil, subprocess
from pathlib import Path
from typing import Any, Dict

def main() -> int:
    od = Path(os.environ.get("KNEEL_M3_OUT","em_a08_results/macro3_psp103_prep")).resolve(); od.mkdir(parents=True, exist_ok=True)
    pr = Path(os.environ.get("PDK_ROOT","/foss/pdks"))/os.environ.get("PDK","ihp-sg13g2")
    md, sd = pr/"libs.tech/ngspice/models", pr/"libs.tech/ngspice"
    rep: Dict[str, Any] = {"macro":"kneel130_rf_ldo_1v2","sizing_frozen":False,"device_selection_frozen":False,"ngspice_path":shutil.which("ngspice"),"libs_present":{n:(md/n).exists() for n in ("cornerMOSlv.lib","cornerMOShv.lib","cornerCAP.lib","cornerRES.lib")},"osdi_files":sorted(str(p) for p in pr.rglob("*.osdi")) if pr.exists() else [],"corner_probes":[],"overall_ready":False}
    if not rep["ngspice_path"] or not all(rep["libs_present"].values()):
        (od/"macro3_psp103_readiness.json").write_text(json.dumps(rep, indent=2)+"\n"); return 1
    env = dict(os.environ)
    if (sd/".spiceinit").exists(): env.setdefault("SPICE_USERINIT_DIR", str(sd))
    ok_all = True
    for c in ("mos_tt","mos_ss","mos_ff"):
        cir = od/f"probe_{c}.cir"
        cir.write_text(f'* PSP103 probe ({c})\n.lib "{md/"cornerMOSlv.lib"}" {c}\n.lib "{md/"cornerMOShv.lib"}" {c}\n.temp 27\nV_DL dl 0 -0.6\nV_GL gl 0 -0.9\nX_LV dl gl 0 0 sg13_lv_pmos W=10u L=0.5u ng=1 m=1\nV_DH dh 0 -0.6\nV_GH gh 0 -1.2\nX_HV dh gh 0 0 sg13_hv_pmos W=10u L=0.5u ng=1 m=1\n.control\nop\nprint i(v_dl) i(v_dh)\nquit\n.endc\n.end\n', encoding="utf-8")
        p = subprocess.run(["ngspice","-b",str(cir)], capture_output=True, text=True, env=env, timeout=45, check=False)
        lg = p.stdout+"\n"+p.stderr; (od/f"probe_{c}.log").write_text(lg, encoding="utf-8")
        il = re.search(r"(?:i\(v_dl\)|v_dl#branch)\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", lg, re.I)
        ih = re.search(r"(?:i\(v_dh\)|v_dh#branch)\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", lg, re.I)
        ok = bool(p.returncode==0 and il and ih); ok_all &= ok
        rep["corner_probes"].append({"corner":c,"rc":p.returncode,"id_lv_uA":round(abs(float(il.group(1)))*1e6,2) if il else None,"id_hv_uA":round(abs(float(ih.group(1)))*1e6,2) if ih else None,"pass":ok})
    rep["overall_ready"] = ok_all; (od/"macro3_psp103_readiness.json").write_text(json.dumps(rep, indent=2)+"\n"); print(json.dumps(rep, indent=2)); return 0 if ok_all else 1

if __name__ == "__main__": raise SystemExit(main())
