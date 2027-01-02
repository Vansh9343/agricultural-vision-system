import os
import sys
from itertools import count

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


def pass_row(row_map, plants, path, tracker_ids, scene=0.6):
    """Move the camera along the path past plants 450 pixels apart, and back if it says
    so. The tracker gives a plant a new number each time it comes into view."""
    camera, names = path[0], {}
    for target in path:
        fast = target < camera  # Swings back with every plant blurred
        while camera != target:
            step = max(-150, min(15, target - camera))
            camera += step
            seen = {} if fast else {k: k * 450 - camera for k in range(len(plants))
                                    if 150 < k * 450 - camera < 1130}
            names = {k: names.get(k) or next(tracker_ids) for k in seen}
            row_map.locate({names[k]: (x, 320) for k, x in seen.items()}, -step * scene,
                           {names[k]: (plants[k], 0.9) for k in seen})
    return [(p, missed) for p, missed in row_map.order({p for s in row_map.stretches for p in s})]


def test_a_second_pass_counts_no_plant_twice():
    row_map = RowMap()
    plants = ["brinjal", "brinjal", "chilli", "tomato", "chilli", "brinjal"]
    found = pass_row(row_map, plants, [-700, 2000, -450, 2000], count(1))
    assert [max(row_map.votes[p]) for p, _ in found] == plants
    assert all(missed == 0 for _, missed in found)


def test_plants_further_along_are_new_even_if_they_look_the_same():
    row_map, ids = RowMap(), count(1)
    for n in range(4):
        for x in range(900, 300, -50):
            row_map.locate({n + 1: (x, 300)}, -30.0, {n + 1: ("tomato", 0.9)})
        for _ in range(20):
            row_map.locate({}, -30.0)
    assert len(row_map.order({1, 2, 3, 4})) == 4


def test_two_boxes_in_one_picture_are_two_plants():
    row_map = RowMap()
    row_map.locate({1: (300, 300), 2: (700, 300)}, 0.0)
    row_map.locate({2: (700, 300)}, 0.0)
    assert row_map.locate({2: (700, 300), 3: (310, 300)}, 0.0) == {2: 2, 3: 1}
    # Number 1 comes back, now on the same plant as number 3.
    assert len(set(row_map.locate({1: (200, 300), 2: (700, 300), 3: (320, 300)}, 0.0).values())) == 3


def test_a_plant_still_being_compared_is_on_the_finished_map(drive):
    def look(plant, x, moved):
        ids = drive.locate({plant: (x, 300)}, moved, {plant: ("tomato", 0.9)})
        drive.observe(ids[plant], "left", 90, 0.9, 0)
        drive.arrange()
    for _ in range(12):
        look(1, 500, 0.0)
    drive.locate({}, -200.0)
    drive.locate({}, -200.0)
    for _ in range(12):
        look(2, 100, 0.0)
    assert len(drive.snapshot()["spots"]) == 1  # It could be the first one again
    drive.finish()
    assert len(drive.snapshot()["spots"]) == 2


def test_a_tracker_that_slides_to_the_next_plant_does_not_mix_them():
    """Few pictures a second: between two pictures the camera passes a whole plant."""
    row_map = RowMap()
    for _ in range(6):
        row_map.locate({1: (300, 300), 2: (700, 300)}, 0.0, {1: ("tomato", .8), 2: ("brinjal", .9)})
    for _ in range(6):  # Number 1 is now on a chilli further left, number 2 on the tomato.
        row_map.locate({1: (320, 300), 2: (720, 300)}, None, {1: ("chilli", .7), 2: ("tomato", .8)})
    found = [p for p, _ in row_map.order({p for p in row_map.stretches[0]})]
    assert sorted(list(row_map.votes[p]) for p in found) == [["brinjal"], ["chilli"], ["tomato"]]


def test_a_plant_glimpsed_once_or_twice_is_dropped(drive):
    for n in range(40):
        seen = {1: 100, 2: 500} | ({3: 900} if n < 3 else {})
        ids = drive.locate({i: (x, 200) for i, x in seen.items()}, 0.0,
                           {i: ("tomato", 0.9) for i in seen})
        for plant in ids.values():
            drive.observe(plant, "left", 90, 0.9, n / 10)
        drive.arrange()
    assert len(drive.snapshot()["spots"]) == 2


def test_one_mix_up_does_not_keep_a_repeated_plant_on_the_map():
    row_map = RowMap()
    for _ in range(30):
        row_map.locate({1: (500, 300)}, 0.0, {1: ("tomato", 0.9)})
    stretch = row_map.stretches[0]
    stretch[2] = [610, 20, 300]
    row_map.votes[2] = {"tomato": 15}
    row_map.together[frozenset((1, 2))] = 3
    row_map.locate({1: (500, 300)}, 0.0, {1: ("tomato", 0.9)})
    assert list(stretch) == [1]
