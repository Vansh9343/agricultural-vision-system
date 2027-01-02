import os
import sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import camera
from camera import Camera, Rejoiner, in_row
from demo import run_demo
from drive import Drive
from live_map import create_app
from motion import Motion
from stem import stem_angle

BOX = (0, 0, 100, 100)


@pytest.fixture
def drive(tmp_path):
    return Drive(str(tmp_path))


def see(drive, plant, angle, times=5, side="left", now=0):
    for _ in range(times):
        drive.observe(plant, side, angle, 0.9, now)


def statuses(drive):
    return [s["status"] for s in drive.snapshot()["spots"]]


def test_stem_angle():
    assert stem_angle([(50, 10), (50, 30), (50, 60), (50, 90)], BOX) == pytest.approx(90)
    assert stem_angle([(90, 10), (70, 30), (40, 60), (10, 90)], BOX) == pytest.approx(135)
    assert stem_angle([(10, 10), (30, 30), (60, 60), (90, 90)], BOX) == pytest.approx(45)


def test_unreadable_stems_give_no_angle():
    bunched = [(56, 53), (54, 51), (53, 47), (51, 46)]
    assert stem_angle(bunched, BOX) is None
    assert stem_angle([(50, 10), (50, 90), (0, 0), (0, 0)], BOX) is None


def test_plants_in_view_together_do_not_share_angles(drive):
    drive.start("camera")
    for _ in range(5):
        drive.observe(1, "left", 90, 0.9, 0)
        drive.observe(2, "left", 140, 0.9, 0)
    assert statuses(drive) == ["upright", "tilted"]


def test_plant_is_counted_once_and_glimpses_are_ignored(drive):
    drive.start("camera")
    see(drive, 1, 90, times=50)
    see(drive, 2, 90, times=2)
    assert drive.snapshot()["checked"] == 1


def test_unreadable_plant_is_unclear_not_upright(drive):
    drive.start("camera")
    see(drive, 1, None)
    snapshot = drive.snapshot()
    assert (snapshot["unclear"], snapshot["needs_attention"]) == (1, 0)


def test_a_few_lucky_angles_do_not_decide_the_result(drive):
    drive.start("camera")
    see(drive, 1, None, times=20)
    see(drive, 1, 150, times=4)
    assert statuses(drive) == ["unclear"]


def test_plant_with_a_new_tracker_id_keeps_its_place():
    rejoiner = Rejoiner()
    assert rejoiner.resolve({1: (100, 0, 140, 100)}, 0) == {1: 1}
    assert rejoiner.resolve({2: (80, 0, 122, 100), 3: (400, 0, 440, 100)}, 0.2) == {2: 1, 3: 3}
    assert rejoiner.resolve({4: (80, 0, 122, 100)}, 5) == {4: 4}  # long gone, so a new plant


def test_two_plants_in_view_are_never_joined():
    rejoiner = Rejoiner()
    rejoiner.resolve({1: (100, 0, 140, 100)}, 0)
    assert rejoiner.resolve({1: (95, 0, 135, 100), 2: (110, 0, 150, 100)}, 0.1) == {1: 1, 2: 2}


def test_empty_spots_need_distance_and_spacing(drive):
    for spacing, expected in ((1.0, ["upright", "empty", "empty", "upright"]), (None, ["upright"] * 2)):
        drive.start("camera", spacing_m=spacing)
        drive.set_position(distance_m=1.0)
        see(drive, 1, 90)
        drive.set_position(distance_m=4.1)
        see(drive, 2, 90)
        assert statuses(drive) == expected
        drive.finish()


def test_removed_spot_does_not_come_back_as_empty(drive):
    drive.start("camera", spacing_m=1.0)
    for metre in (1, 2, 3):
        drive.set_position(distance_m=metre)
        see(drive, metre, 90)
        if metre == 2:
            drive.remove(drive.snapshot()["spots"][-1]["id"])
    assert statuses(drive) == ["upright", "upright"]


def test_rows_are_numbered_separately(drive):
    drive.start("camera", layout="two")
    see(drive, 1, 90, side="left")
    see(drive, 2, 90, side="right")
    see(drive, 3, 90, side="left")
    assert [(s["row"], s["number"]) for s in drive.snapshot()["spots"]] == [
        ("left", 1), ("right", 1), ("left", 2)]


def test_spot_settles_after_the_buggy_passes(drive):
    drive.start("camera")
    see(drive, 1, 90, now=0)
    drive.settle(1)
    assert not drive.snapshot()["spots"][0]["settled"]
    drive.settle(2)
    assert drive.snapshot()["spots"][0]["settled"]


def test_dry_goes_by_most_sightings_and_needs_attention(drive):
    drive.start("camera")
    for plant, dry in ((1, [True] * 4 + [False]), (2, [False] * 4 + [True]), (3, [None] * 5)):
        for d in dry:
            drive.observe(plant, "left", 90, 0.9, 0, d)
    snapshot = drive.snapshot()
    assert [s["health"] for s in snapshot["spots"]] == ["dry", "healthy", None]
    assert (snapshot["dry"], snapshot["needs_attention"]) == (1, 1)
    assert drive.to_csv().splitlines()[1].startswith("one,1,,upright,0,dry")


def test_webcam_is_asked_for_a_wide_picture(monkeypatch, drive):
    class Webcam:
        size = {camera.cv2.CAP_PROP_FRAME_WIDTH: 640, camera.cv2.CAP_PROP_FRAME_HEIGHT: 480}
        reads = 0

        def __init__(self, source): pass
        def isOpened(self): return True
        def set(self, name, value): self.size[name] = value
        def release(self): pass

        def read(self):
            self.reads += 1
            return self.reads < 3, np.zeros((self.size[camera.cv2.CAP_PROP_FRAME_HEIGHT],
                                                  self.size[camera.cv2.CAP_PROP_FRAME_WIDTH], 3), np.uint8)

    monkeypatch.setattr(camera.cv2, "VideoCapture", Webcam)
    shapes = []
    cam = Camera("1", "unused.pt", drive)
    cam.process = lambda frame, now: shapes.append(frame.shape)
    cam._run_live()
    assert set(shapes) <= {(720, 1280, 3)}
    assert Webcam.size == {camera.cv2.CAP_PROP_FRAME_WIDTH: 1280,
                           camera.cv2.CAP_PROP_FRAME_HEIGHT: 720,
                           camera.cv2.CAP_PROP_FOURCC: camera.cv2.VideoWriter_fourcc(*"MJPG"),
                           camera.cv2.CAP_PROP_FPS: 30}


def test_demo_drive(drive):
    run_demo(drive, drive.start("demo", spacing_m=1.0), sleep=lambda _: None)
    snapshot = drive.snapshot()
    assert snapshot["state"] == "finished"
    assert (snapshot["checked"], snapshot["needs_attention"]) == (10, 4)
    assert [s["number"] for s in snapshot["spots"] if s["status"] == "empty"] == [6]
    assert drive.to_csv().splitlines()[1].endswith(",demo")


def test_web_api(drive):
    web = create_app(drive).test_client()
    assert web.get("/").status_code == 200
    assert web.post("/api/drive/start", json={}).status_code == 400  # no camera
    assert web.post("/api/position", json={"lat": 200}).status_code == 400
    assert web.post("/api/position", json={"distance_m": "nan"}).status_code == 400
    assert web.post("/api/position", json=[1]).status_code == 400
    drive.start("camera")
    assert web.post("/api/position", json={"distance_m": 2, "lat": 18.5, "lon": 73.8}).status_code == 200
    see(drive, 1, 140)
    spot = web.get("/api/drive").get_json()["spots"][0]
    assert (spot["distance_m"], spot["lat"]) == (2, 18.5)
    assert web.delete(f"/api/spots/{spot['id']}").status_code == 200
    assert web.delete(f"/api/spots/{spot['id']}").status_code == 404


def test_crop_is_named_by_most_sightings(drive):
    drive.start("camera")
    for name in ("chilli", "tomato", "chilli", "chilli"):
        drive.observe(1, "left", 90, 0.9, 0, crop=(name, 0.9))
    for name in ("chilli", "tomato") * 3:
        drive.observe(2, "left", 90, 0.9, 0, crop=(name, 0.9))
    see(drive, 3, 90)
    assert [s["crop"] for s in drive.snapshot()["spots"]] == ["chilli", None, None]
    assert "1,chilli,upright" in drive.to_csv()


def test_a_camera_drive_keeps_clean_pictures_and_sightings(drive, tmp_path):
    cam = Camera("0", "unused.pt", drive)
    drive.start("camera")
    frame = np.zeros((72, 128, 3), np.uint8)
    for n in range(10):
        cam._keep(frame, n / 10, [])
    drive.finish()
    cam._keep(frame, 2, [])
    assert cam.recorder is None
    assert len(list(tmp_path.rglob("*_pictures/*.jpg"))) == 3
    assert len(next(tmp_path.rglob("*_sightings.jsonl")).read_text().splitlines()) == 10


def test_dry_check_only_runs_when_asked(monkeypatch, drive, tmp_path):
    import camera as module
    weights = tmp_path / "dry.pt"
    weights.touch()
    monkeypatch.setattr(module, "HEALTH_PATH", str(weights))
    monkeypatch.setattr(module, "HealthChecker", lambda: "checker")
    monkeypatch.setattr(module, "CropNamer", lambda: None)
    monkeypatch.setitem(sys.modules, "ultralytics", type("U", (), {"YOLO": lambda path: None}))
    for asked in (False, True):
        cam = Camera("0", "unused.pt", drive, asked)
        monkeypatch.setattr(cam, "_run_live", lambda: (_ for _ in ()).throw(SystemExit))
        with pytest.raises(SystemExit):
            cam._run()
        assert (cam.health_checker == "checker") is asked


def test_the_scene_shows_how_far_the_camera_moved():
    scene = cv2.resize(np.random.default_rng(1).integers(0, 255, (40, 90, 3), np.uint8), (1800, 720))
    motion = Motion()
    assert motion.update(scene[:, 300:1580]) == 0
    assert abs(motion.update(scene[:, 200:1480]) - 100) <= 8
    assert motion.apply(None)[0, 2] > 90
    assert motion.apply(None)[0, 2] == 0  # Already passed on
    assert motion.update(np.zeros((720, 1280, 3), np.uint8)) is None


def test_plants_behind_the_row_and_double_boxes_are_left_out():
    # Boxes from real drives on 2 January.
    brinjal, chilli, behind = (195, 290, 646, 720), (667, 285, 915, 720), (51, 356, 259, 548)
    lower_half = (787, 553, 919, 720)
    assert in_row([brinjal, chilli, behind, lower_half], [420, 791, 189, 853], 720) == [
        "row", "row", "behind", "part"]
    row = [(135, 142, 354, 460), (430, 143, 687, 467), (648, 137, 1043, 521)]
    assert in_row([*row, (894, 194, 1139, 409)], [313, 590, 892, 1041], 720) == ["row"] * 3 + ["behind"]
    assert in_row([], [], 720) == []
