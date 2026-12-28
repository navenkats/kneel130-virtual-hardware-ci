#!/usr/bin/env bash
set -euo pipefail
IMAGE="${IIC_IMAGE:-hpretl/iic-osic-tools:2026.10}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
mkdir -p "${ROOT}/em_a08_results"
docker run --rm -v "${ROOT}:/work" -w /work -e PDK_ROOT=/foss/pdks -e PDK=ihp-sg13g2 "${IMAGE}" bash -lc '
  set -euo pipefail
  python3 silicon/macros/kneel130_dco_ind_2n0/em/preflight_audit.py --gds silicon/gds/kneel130_dco_ind_2n0.gds --out em_a08_results/preflight
  KNEEL_M3_OUT=em_a08_results/macro3_psp103_prep python3 silicon/macros/kneel130_rf_ldo_1v2/spice/run_rf_ldo_psp103_check.py || true
  python3 silicon/macros/kneel130_dco_ind_2n0/em/run_palace_em.py --levels L1_coarse,L2_medium,L3_fine --fstart-ghz 0.05 --fstop-ghz 35.0 --fstep-ghz 0.20 --timeout-sec 7200 || true
  python3 silicon/macros/kneel130_dco_ind_2n0/em/run_openems_em.py --levels L1_coarse,L2_medium --fstart-ghz 0.05 --fstop-ghz 35.0 --npts 351 || true
  python3 silicon/macros/kneel130_dco_ind_2n0/em/extract_and_validate.py
  python3 silicon/macros/kneel130_dco_ind_2n0/em/recalc_dco_mim_and_sim.py
'
