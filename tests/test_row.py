import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from drive import Drive
from row import RowMap

VIEW = 1000


def drive_past(row, seen=lambda plant, frame: True, step=20, start=-200, frames=150):
    """Slide the camera along plants at the given places, and return the row map."""
    row_map = RowMap()
    for frame in range(frames):
        camera = start + step * frame
        row_map.locate({n: (x - camera, 100) for n, x in enumerate(row)
                        if 50 < x - camera < VIEW - 50 and seen(n, frame)})
    return row_map


def test_missed_spot_is_found_in_an_uneven_row():
    row = [0, 330, 610, 1230, 1500, 1840]  # one missed near 920
    assert drive_past(row).order(set(range(6))) == [(0, 0), (1, 0), (2, 0), (3, 1), (4, 0), (5, 0)]


def test_full_uneven_row_has_no_missed_spots():
    row = [0, 330, 610, 960, 1210, 1560]
    assert {missed for _, missed in drive_past(row).order(set(range(6)))} == {0}


def test_driving_the_other_way_turns_the_order_round():
    row = [0, 300, 600, 1200]
    order = drive_past(row, step=-20, start=1100, frames=90).order(set(range(4)))
    assert order == [(3, 0), (2, 1), (1, 0), (0, 0)]


def test_plant_the_model_flickers_on_is_not_a_missed_spot():
    row = [0, 300, 600, 900]
    order = drive_past(row, seen=lambda plant, frame: plant != 2 or frame % 4 == 0).order(set(range(4)))
    assert order == [(0, 0), (1, 0), (2, 0), (3, 0)]


def test_new_tracker_id_in_the_same_place_is_the_same_plant():
    row_map = RowMap()
    row_map.locate({1: (100, 100), 2: (400, 100)})
    row_map.locate({1: (80, 100)})
    assert row_map.locate({1: (60, 100), 7: (362, 100)}) == {1: 1, 7: 2}


def test_no_guess_when_plants_are_never_seen_together():
    assert {m for _, m in drive_past([0, 300, 600, 2400, 2700], frames=200).order(set(range(5)))} == {0}


def test_two_plants_alone_cannot_show_a_gap():
    assert drive_past([0, 800]).order({0, 1}) == [(0, 0), (1, 0)]


@pytest.fixture
def drive(tmp_path):
    drive = Drive(str(tmp_path))
    drive.start("camera")
    return drive


def look(drive, places, times=12):
    for _ in range(times):
        for plant in drive.locate({n: (x, 100) for n, x in places.items()}).values():
            drive.observe(plant, "left", 90, 0.9, 0)
        drive.arrange()


def statuses(drive):
    return [s["status"] for s in drive.snapshot()["spots"]]


def test_missed_spot_shows_on_the_map_and_stays_removed(drive):
    look(drive, {1: 700, 2: 400, 3: 100, 4: 1300})  # listed out of order on purpose
    assert statuses(drive) == ["upright"] * 3 + ["empty", "upright"]
    assert drive.snapshot()["needs_attention"] == 1
    drive.remove(drive.snapshot()["spots"][3]["id"])
    look(drive, {1: 700, 2: 400, 3: 100, 4: 1300})
    assert statuses(drive) == ["upright"] * 4


def test_missed_spot_goes_away_when_a_plant_is_found_there(drive):
    look(drive, {1: 100, 2: 400, 4: 1000, 5: 1300})
    assert statuses(drive) == ["upright", "upright", "empty", "upright", "upright"]
    look(drive, {1: 100, 2: 400, 3: 700, 4: 1000, 5: 1300})
    assert statuses(drive) == ["upright"] * 5


def test_plant_that_comes_back_is_listed_once():
    row_map = RowMap()
    row_map.locate({1: (100, 100), 2: (400, 100)})
    row_map.locate({5: (300, 100)})  # nothing links this view to the first one
    row_map.locate({2: (380, 100)})
    row_map.locate({2: (360, 100)})
    assert row_map.order({1, 2, 5}) == [(1, 0), (2, 0), (5, 0)]


def test_views_joined_later_become_one_row():
    row_map = RowMap()
    row_map.locate({1: (100, 100), 2: (400, 100)})
    for _ in range(10):
        row_map.locate({})
    row_map.locate({8: (100, 100), 9: (400, 100)})  # really plants 2 and 3, after a jump
    row_map.locate({2: (90, 100), 9: (390, 100)})
    row_map.locate({2: (80, 100), 9: (380, 100)})
    assert row_map.same == {8: 2} or row_map.same == {2: 8}
    assert [plant for plant, _ in row_map.order({1, 2, 8, 9})] in ([1, 2, 9], [1, 8, 9])
    assert len(row_map.stretches) == 1


def test_all_plants_renamed_at_once_are_not_counted_again():
    row_map = RowMap()
    row_map.locate({1: (100, 100), 2: (400, 100)})
    assert row_map.locate({5: (90, 100), 6: (390, 100)}) == {5: 1, 6: 2}


def test_scattered_plants_are_not_a_row_with_gaps():
    row_map = RowMap()
    row_map.locate({n: (x, 100) for n, x in enumerate([100, 130, 160, 600, 1000])})
    assert {missed for _, missed in row_map.order(set(range(5)))} == {0}
