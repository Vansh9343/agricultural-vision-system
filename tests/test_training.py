import os
import sys

import cv2
import numpy as np
import pytest

HERE = os.path.dirname(__file__)
sys.path[:0] = [os.path.join(HERE, "..", "training"), os.path.join(HERE, "..", "backend")]

import train
from field_data import label_path, pictures, read_labels, split, write_labels
from frames import extract
from label import create_app
from test_model import match

PLANT = {"dry": True, "box": [0.2, 0.1, 0.6, 0.9],
         "points": [[0.4, 0.2], [0.4, 0.4], None, [0.4, 0.8]]}


def add(field, place, name, plants):
    picture = field / "images" / place / name
    picture.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(picture), np.zeros((36, 64, 3), np.uint8))
    if plants is not None:
        write_labels(label_path(picture), plants)
    return picture


def test_labels_survive_saving_and_loading(tmp_path):
    path = tmp_path / "a.txt"
    write_labels(path, [PLANT])
    [plant] = read_labels(path)
    assert plant["dry"] and plant["points"] == PLANT["points"]
    assert plant["box"] == pytest.approx(PLANT["box"])


def test_clips_never_cross_between_train_and_val_and_test_places_stay_out(tmp_path):
    for clip in range(8):
        for n in range(5):
            add(tmp_path, "terrace", f"clip{clip}_{n:06d}.jpg", [PLANT])
            add(tmp_path, "test_college", f"clip{clip}_{n:06d}.jpg", [PLANT])
            add(tmp_path, "no_saplings", f"clip{clip}_{n:06d}.jpg", [])
    labelled, _ = train.load(tmp_path)
    parts = split(labelled)
    clips = [{(p.parent.name, p.stem.split("_")[0]) for p in part} for part in parts]
    assert not clips[0] & clips[1]
    assert {place for place, _ in clips[2]} == {"test_college"}
    assert {place for place, _ in clips[1]} == {"terrace", "no_saplings"}
    assert sum(map(len, parts)) == 120


def test_unlabelled_pictures_are_left_out_and_bad_labels_are_named(tmp_path):
    add(tmp_path, "terrace", "a_000001.jpg", None)
    assert train.load(tmp_path) == ({}, 1)
    upside_down = {**PLANT, "points": PLANT["points"][::-1]}
    add(tmp_path, "terrace", "b_000001.jpg", [upside_down])
    with pytest.raises(SystemExit, match="b_000001.jpg, plant 1: point 1 is below"):
        train.load(tmp_path)


def test_each_found_plant_matches_one_real_plant():
    real = [{"box": [0, 0, 10, 10]}, {"box": [20, 0, 30, 10]}]
    found = [{"box": [0, 0, 10, 8]}, {"box": [0, 0, 10, 10]}, {"box": [50, 0, 60, 10]}]
    assert match(real, found) == [(0, 1)]


def test_the_sharpest_frame_is_kept(tmp_path):
    clip = tmp_path / "row1.avi"
    noise = np.random.default_rng(0).integers(0, 255, (360, 640, 3), np.uint8)
    video = cv2.VideoWriter(str(clip), cv2.VideoWriter_fourcc(*"MJPG"), 10, (640, 360))
    for n in range(10):
        video.write(noise if n in (3, 7) else cv2.blur(noise, (15, 15)))
    video.release()
    assert [p.name for p in extract(clip, tmp_path, 0.5)] == ["row1_000003.jpg", "row1_000007.jpg"]


def test_label_page_saves_and_refuses_unknown_pictures(tmp_path):
    picture = add(tmp_path, "terrace", "a_000001.jpg", None)
    client = create_app(tmp_path).test_client()
    assert client.get("/api/labels/terrace/a_000001.jpg").json == {"done": False, "plants": []}
    assert client.put("/api/labels/terrace/a_000001.jpg", json={"plants": [PLANT]}).status_code == 200
    assert read_labels(label_path(picture))[0]["dry"]
    assert client.get("/picture/../../secret.jpg").status_code in (400, 404)
    assert client.put("/api/labels/x/y.jpg", json={"plants": []}).status_code == 400
    assert len(pictures(tmp_path)) == 1


def test_ready_labels_never_replace_your_own(tmp_path):
    from add_labels import add_labels, rename_place

    source, field = tmp_path / "ready", tmp_path / "field"
    for name in ("clip_000000", "clip_000021", "gone_000000"):
        write_labels(source / f"{name}.txt", [])
    mine = add(field, "test_place2", "clip_000000.jpg", [PLANT])
    new = add(field, "test_place2", "clip_000021.jpg", None)
    rename_place(field, "test_place2", "platform")
    mine, new = (field / "images" / "platform" / p.name for p in (mine, new))

    assert add_labels(field, source) == (1, 1, 1)
    assert len(read_labels(label_path(mine))) == 1
    assert label_path(new).exists()


def test_mixed_pictures_are_only_trained_on(tmp_path):
    labelled = {add(tmp_path, "hall", f"clip{c}_{n}.jpg", [PLANT]): [PLANT] for c in range(6) for n in range(3)}
    mixed = {add(tmp_path, "mixed", f"mixed_{n}.jpg", [PLANT]): [PLANT] for n in range(20)}
    train_part, val, _ = split({**labelled, **mixed})
    assert set(mixed) <= set(train_part) and val and not set(mixed) & set(val)
    assert val == split(labelled)[1]
