"""A calibration point with no resolvable floor must not be assumed to be on the datum.

The 3D path-loss fit (issue #54) adds the scanner↔point vertical offset to the
horizontal distance before fitting. The point's elevation comes from its floor,
so a point whose floor_id is blank used to fall back to elevation 0 — the
ground. On a multi-storey install that is wrong by a whole storey, and it feeds
metres of phantom vertical range into that scanner's path-loss fit, biasing
both n and rssi_1m in a way no user could see or report.

Blanks are not hypothetical: auto-calibration injects points from beacon pins,
and a pin whose floor is unknown arrives blank (presence_coordinator's
_inject_beacon_calibration). So this is fixed at both ends — filled in on
capture when the building leaves no choice, and dropped to a 2D distance in the
fit when it is still unknown.
"""

from __future__ import annotations

import math


_SAMPLES = ((5.0, -65.0), (10.0, -75.0), (15.0, -81.0))


def _ols_for_offset(dz: float) -> tuple[float, float]:
    """Hand-compute the (n, rssi_1m) the store should produce for this dz.

    Independent of the implementation — an OLS of RSSI on log10(slant range),
    written out longhand, so the test pins the arithmetic and not just a
    difference between two runs.
    """
    pairs = [(math.log10(math.sqrt(d * d + dz * dz)), r) for d, r in _SAMPLES]
    n = len(pairs)
    sx = sum(p[0] for p in pairs)
    sy = sum(p[1] for p in pairs)
    sxx = sum(p[0] ** 2 for p in pairs)
    sxy = sum(p[0] * p[1] for p in pairs)
    b = (n * sxy - sx * sy) / (n * sxx - sx ** 2)
    return round(max(0.5, min(8.0, -b / 10.0)), 3), round((sy - b * sx) / n, 1)


# Scanner: upper floor base 3.0 + 2.4 m mounting = 5.4 m absolute.
# Walker on the upper floor: 3.0 + 1.0 carry height = 4.0 m.
_TRUE_DZ = 5.4 - 4.0        # 1.4 m — the real vertical offset
_DATUM_DZ = 5.4 - 1.0       # 4.4 m — what assuming the ground floor invented


def test_the_datum_assumption_was_worth_fixing():
    """Guard the premise: the old bug moved n by a material amount.

    If this ever stops being true the whole fix is noise, and the test should
    say so rather than quietly passing.
    """
    n_true, _ = _ols_for_offset(_TRUE_DZ)
    n_datum, _ = _ols_for_offset(_DATUM_DZ)
    assert abs(n_datum - n_true) / n_true > 0.05
