"""Unit tests for ModelStore.async_recompute_transform_for_map."""

from __future__ import annotations

import math

import pytest


def _baked_dims(deg: float, bsx: float, bsy: float,
                ow: int = 1600, oh: int = 1200) -> tuple[int, int]:
    """The canvas the client allocates for a baked rotate+stretch."""
    rad = math.radians(deg)
    ca, sa = abs(math.cos(rad)), abs(math.sin(rad))
    return (math.ceil(ow * bsx * ca + oh * bsy * sa),
            math.ceil(ow * bsx * sa + oh * bsy * ca))


@pytest.mark.parametrize("deg,bsx,bsy,leans", [(30, 1.5, 1.0, True),
                                              (90, 1.0, 1.4, False),
                                              (-22.5, 0.8, 1.35, True)])
def test_the_control_what_the_refusal_was_protecting(deg, bsx, bsy, leans) -> None:
    """Why the refusal was right until σ existed, and where it was never right.

    A turn baked with an anisotropic stretch leans the map's two axes apart,
    and dropping that lean — which is all a five-field record could have
    stored — moves the far corner of an 80 x 60 m map by metres. Refusing
    beat writing a straightened record, so the branch was correct for the
    record it was written against.

    A QUARTER turn is the exception and always was: it swaps the two axes and
    leaves them square, so five fields held it exactly. The blanket refusal
    dropped that one too.
    """
    from padspan_engine import fabric_truth

    nw, nh = _baked_dims(deg, bsx, bsy)
    o, ex, ey = (
        _client_inverse(fx, fy, 1600, 1200, deg, nw, nh, bsx, bsy)
        for fx, fy in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))
    )
    composed = fabric_truth.placement_from_columns(
        (o[0] * 80.0, o[1] * 60.0),
        ((ex[0] - o[0]) * 80.0, (ex[1] - o[1]) * 60.0),
        ((ey[0] - o[0]) * 80.0, (ey[1] - o[1]) * 60.0))
    assert (abs(composed["shear_rad"]) > 0.02) is leans, (
        f"the bake leans {math.degrees(composed['shear_rad']):.2f}°"
    )
    five = {k: v for k, v in composed.items() if k != "shear_rad"}
    assert (fabric_truth.placement_disagreement_m(composed, five) > 1.0) is leans


def _client_inverse(fx, fy, ow, oh, deg, nw, nh, sx=1.0, sy=1.0):
    """Where a NEW image fraction came from in the OLD image — the inverse of
    `_client_rot_frac`, which is what the composition has to solve."""
    rad = math.radians(deg)
    px, py = fx * nw - nw / 2, fy * nh - nh / 2
    rx = px * math.cos(rad) + py * math.sin(rad)
    ry = py * math.cos(rad) - px * math.sin(rad)
    return ((rx / sx + ow / 2) / ow, (ry / sy + oh / 2) / oh)
