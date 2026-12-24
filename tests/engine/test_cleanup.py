"""The Cleanup card (cleanup.py, vacuum_findings.cleanup_points; the owner, 2026-12-11: "If one calibration the existed
before comes up very bad 4 times add it to a list called cleanup, and add a button that allows a review of suspected bad
points in old fabric", "This needs to be done on a seperate card and very carefully. Put safeguards in place").

A made-up house: five receivers, the owner's points across it, the robot's spots. One point was saved with the readings
of a spot 6 m away: the robot's spots there keep matching it. It is listed after four strikes, with where the robot's
readings say it belongs; a receiver re-powered since the points were taken is named instead of the points it spoils
(radio first). Every change: a backup first, an Undo that puts it back exactly; no backup, no change.
"""

from __future__ import annotations
from padspan_engine import vacuum_findings as vf


def test_a_reading_that_became_a_calibration_point_is_one_spot_not_two():
    """The slider's new points are the Beacon program's own readings: the fabric's test and this card counted such a
    spot twice."""
    pts = [{"id": "cp1", "label": "[robot] bo_1 Kitchen (tag 0.1 m above the floor)", "x_m": 2.0, "y_m": 2.0, "floor_id": "main"},
           {"id": "cp2", "label": "by hand", "x_m": 5.0, "y_m": 5.0, "floor_id": "main"}]
    reads = [{"id": "beacon:a", "outing": "bo_1", "x_m": 2.1, "y_m": 2.0, "floor_id": "main"},      # that point
             {"id": "beacon:b", "outing": "bo_1", "x_m": 6.0, "y_m": 2.0, "floor_id": "main"},      # the same clean, elsewhere
             {"id": "beacon:c", "outing": "bo_2", "x_m": 2.0, "y_m": 2.0, "floor_id": "main"},      # another clean's reading
             {"id": "beacon:d", "outing": "", "x_m": 5.0, "y_m": 5.0, "floor_id": "main"}]
    assert [r["id"] for r in vf.readings_beside(pts, reads)] == ["beacon:b", "beacon:c", "beacon:d"]
    assert vf.readings_beside([], reads) == reads
