#!/usr/bin/env python3
"""
KNEEL-130 RF Passive Macro #2: kneel130_dco_ind_2n0 (IHP SG13G2)
Pure KLayout (klayout.db / pya) symmetric 2-turn differential octagonal
LC-DCO tank inductor on TopMetal2 (3 um). Fidelity: ANALYTICAL_WHEELER_PRE_EM.
"""
from __future__ import annotations
import json, math, os, sys
from pathlib import Path

try:
    import klayout.db as db
except ImportError:
    import pya as db  # type: ignore[no-redef]

CELL_NAME = "kneel130_dco_ind_2n0"
DBU_UM = 0.001
SNAP_NM = 50

L_TM2_DRAW = (134, 0)
L_TM2_PIN  = (134, 2)
L_TM2_TEXT = (134, 25)
L_TV2_DRAW = (133, 0)
L_TM1_DRAW = (126, 0)
L_IND_DRAW = (27, 0)

NOFILL_LAYERS = [
    (1, 23), (5, 23), (8, 23), (10, 23), (30, 23),
    (50, 23), (67, 23), (126, 23), (134, 23),
]

TRACE_W = 10_000
TURN_SPACE = 4_000
PITCH = TRACE_W + TURN_SPACE
R0 = 128_000
R1 = R0 - PITCH
A0 = 53_000
P_DIAG = 19_800
A1 = A0 + PITCH - P_DIAG

FEED_Y_END = -172_000
PORT_X = 18_000
PIN_SIZE = 10_000

CROSS_X_INNER = 7_000
VIA_PAD_CX = 25_000
VIA_SIZE = 900          # TV2.a exact 0.90 um
VIA_SPACE = 1_100       # 1.10 um (>= TV2.b 1.06 um, exact 50 nm grid multiple)
VIA_ARRAY_N = 4         # 4x4 = 16 cuts (6.90 um span -> 1.55 um enc >= 0.50 um)
NOFILL_MARGIN = 15_000

MU0 = 4.0 * math.pi * 1e-7
K1_OCT, K2_OCT = 2.25, 3.55
R_SH_TM2_OHM_SQ = 0.0075
F_BLE_HZ = 2.44e9


def snap_nm(val: float) -> int:
    return int(round(val / SNAP_NM) * SNAP_NM)


def snap_region(region: "db.Region") -> "db.Region":
    out = db.Region()
    for poly in region.merged().each():
        hull = [db.Point(snap_nm(p.x), snap_nm(p.y)) for p in poly.each_point_hull()]
        clean_poly = db.Polygon(hull)
        for h_idx in range(poly.holes()):
            hole = [db.Point(snap_nm(p.x), snap_nm(p.y)) for p in poly.each_point_hole(h_idx)]
            clean_poly.insert_hole(hole)
        out.insert(clean_poly)
    return out.merged()


def add_path_to_region(region: "db.Region", pts: list[tuple[int, int]], width: int, cap: int = 0) -> None:
    db_pts = [db.Point(snap_nm(x), snap_nm(y)) for x, y in pts]
    region.insert(db.Path(db_pts, snap_nm(width), cap, cap, False).polygon())


def path_length_nm(pts: list[tuple[int, int]]) -> float:
    return sum(math.hypot(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(pts, pts[1:]))


def parse_out_dir() -> Path:
    if "--out" in sys.argv:
        idx = sys.argv.index("--out")
        if idx + 1 < len(sys.argv):
            return Path(sys.argv[idx + 1]).resolve()
    env_out = os.environ.get("KNEEL_IND_OUT")
    if env_out:
        return Path(env_out).resolve()
    return Path(__file__).resolve().parent / "build"

def build_inductor(out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    ly = db.Layout()
    ly.dbu = DBU_UM
    top = ly.create_cell(CELL_NAME)
    tm2_reg, tm1_reg, tv2_reg = db.Region(), db.Region(), db.Region()

    outer_left_and_overpass = [
        (-PORT_X, FEED_Y_END), (-PORT_X, -R0), (-A0, -R0), (-R0, -A0),
        (-R0, A0), (-A0, R0), (-CROSS_X_INNER, R0), (CROSS_X_INNER, R1),
        (A1, R1), (R1, A1), (R1, -A1), (A1, -R1),
        (-A1, -R1), (-R1, -A1), (-R1, A1), (-A1, R1), (-VIA_PAD_CX, R1),
    ]
    add_path_to_region(tm2_reg, outer_left_and_overpass, TRACE_W, cap=0)
    tm2_reg.insert(db.Box(-VIA_PAD_CX - 5_000, R1 - 5_000, -VIA_PAD_CX + 5_000, R1 + 5_000))

    outer_right_and_n_feed = [
        (PORT_X, FEED_Y_END), (PORT_X, -R0), (A0, -R0), (R0, -A0),
        (R0, A0), (A0, R0), (VIA_PAD_CX, R0),
    ]
    add_path_to_region(tm2_reg, outer_right_and_n_feed, TRACE_W, cap=0)
    tm2_reg.insert(db.Box(VIA_PAD_CX - 5_000, R0 - 5_000, VIA_PAD_CX + 5_000, R0 + 5_000))

    add_path_to_region(tm2_reg, [(0, -R1), (0, FEED_Y_END)], TRACE_W, cap=0)

    tm1_underpass = [
        (VIA_PAD_CX, R0), (CROSS_X_INNER, R0), (-CROSS_X_INNER, R1), (-VIA_PAD_CX, R1),
    ]
    add_path_to_region(tm1_reg, tm1_underpass, TRACE_W, cap=0)
    tm1_reg.insert(db.Box(VIA_PAD_CX - 5_000, R0 - 5_000, VIA_PAD_CX + 5_000, R0 + 5_000))
    tm1_reg.insert(db.Box(-VIA_PAD_CX - 5_000, R1 - 5_000, -VIA_PAD_CX + 5_000, R1 + 5_000))

    # Dual 4x4 TopVia2 arrays (16 cuts per pad, 1.10 um space, 1.55 um enclosure)
    pitch_v = VIA_SIZE + VIA_SPACE
    span_v = VIA_ARRAY_N * VIA_SIZE + (VIA_ARRAY_N - 1) * VIA_SPACE
    for pad_cx, pad_cy in ((VIA_PAD_CX, R0), (-VIA_PAD_CX, R1)):
        x0, y0 = pad_cx - span_v // 2, pad_cy - span_v // 2
        for ix in range(VIA_ARRAY_N):
            for iy in range(VIA_ARRAY_N):
                vx0, vy0 = snap_nm(x0 + ix * pitch_v), snap_nm(y0 + iy * pitch_v)
                tv2_reg.insert(db.Box(vx0, vy0, vx0 + VIA_SIZE, vy0 + VIA_SIZE))

    top.shapes(ly.layer(*L_TM2_DRAW)).insert(snap_region(tm2_reg))
    top.shapes(ly.layer(*L_TM1_DRAW)).insert(snap_region(tm1_reg))
    top.shapes(ly.layer(*L_TV2_DRAW)).insert(tv2_reg.merged())

    l_pin, l_txt = ly.layer(*L_TM2_PIN), ly.layer(*L_TM2_TEXT)
    for name, px in (("P", -PORT_X), ("CT", 0), ("N", PORT_X)):
        top.shapes(l_pin).insert(db.Box(px - PIN_SIZE // 2, FEED_Y_END, px + PIN_SIZE // 2, FEED_Y_END + PIN_SIZE))
        top.shapes(l_txt).insert(db.Text(name, db.Trans(px, FEED_Y_END + PIN_SIZE // 2)))

    ko_half = R0 + TRACE_W // 2 + NOFILL_MARGIN
    ko_box = db.Box(-ko_half, -ko_half, ko_half, ko_half)
    top.shapes(ly.layer(*L_IND_DRAW)).insert(ko_box)
    for lnum, dtype in NOFILL_LAYERS:
        top.shapes(ly.layer(lnum, dtype)).insert(ko_box)

    gds_path = out_dir / f"{CELL_NAME}.gds"
    ly.write(str(gds_path))

    d_out_um = (2 * R0 + TRACE_W) / 1000.0
    d_in_um = (2 * R1 - TRACE_W) / 1000.0
    d_avg_m = 0.5 * (d_out_um + d_in_um) * 1e-6
    rho = (d_out_um - d_in_um) / (d_out_um + d_in_um)
    l_wheeler_nH = (K1_OCT * MU0 * 4.0 * d_avg_m / (1.0 + K2_OCT * rho)) * 1e9
    total_len_um = (path_length_nm(outer_left_and_overpass) + path_length_nm(outer_right_and_n_feed) + path_length_nm(tm1_underpass)) / 1000.0
    r_dc_ohm = (total_len_um / (TRACE_W / 1000.0)) * R_SH_TM2_OHM_SQ
    q_dc_upper = (2.0 * math.pi * F_BLE_HZ * l_wheeler_nH * 1e-9) / r_dc_ohm

    params = {
        "cell_name": CELL_NAME, "process": "ihp-sg13g2",
        "model_fidelity": "ANALYTICAL_WHEELER_PRE_EM",
        "em_extraction_required": "OpenEMS / gds2palace (solve_inside_skin, 0.05-10 GHz)",
        "topology": "symmetric_2turn_octagonal_differential_with_ct", "turns": 2,
        "trace_width_um": TRACE_W / 1000.0, "turn_space_um": TURN_SPACE / 1000.0,
        "d_out_um": d_out_um, "d_in_um": d_in_um,
        "keepout_box_um": [-(ko_half / 1000.0), -(ko_half / 1000.0), ko_half / 1000.0, ko_half / 1000.0],
        "via_array": f"{VIA_ARRAY_N}x{VIA_ARRAY_N} TopVia2 per pad (32 cuts, {VIA_SPACE/1000.0:.2f} um space)",
        "analytical_L_wheeler_nH": round(l_wheeler_nH, 3),
        "total_series_len_um": round(total_len_um, 1),
        "analytical_R_dc_ohm": round(r_dc_ohm, 3),
        "analytical_Q_dc_upper_bound_2p44GHz": round(q_dc_upper, 1),
        "gds_path": str(gds_path),
    }
    (out_dir / "inductor_params.json").write_text(json.dumps(params, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(params, indent=2))
    return params


if __name__ == "__main__":
    build_inductor(parse_out_dir())
