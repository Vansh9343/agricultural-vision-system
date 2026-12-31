import os
import sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from camera import Camera
from drive import Drive
from live_map import create_app


@pytest.fixture
def drive(tmp_path):
    return Drive(str(tmp_path))


def test_people_on_the_wifi_can_watch_but_not_control(drive):
    web = create_app(drive, key="secret").test_client()
    phone = {"environ_base": {"REMOTE_ADDR": "192.168.1.20"}, "base_url": "http://192.168.1.5:5000"}
    assert web.get("/api/drive", **phone).get_json()["can_control"] is False
    drive.start("camera")
    for _ in range(5):
        drive.observe(1, "left", 140, 0.9, 0)
    for call, path in ((web.post, "/api/drive/start"), (web.post, "/api/drive/finish"),
                       (web.post, "/api/position"), (web.delete, "/api/spots/1")):
        assert call(path, json={"demo": True}, **phone).status_code == 403
        assert call(path, json={"demo": True}, headers={"X-Key": "wrong"}, **phone).status_code == 403
    assert (drive.state, drive.snapshot()["checked"]) == ("driving", 1)
    assert web.post("/api/drive/finish", headers={"X-Key": "secret"}, **phone).status_code == 200


def test_a_tunnel_on_the_laptop_does_not_give_control(drive):
    web = create_app(drive).test_client()
    assert web.get("/api/drive").get_json()["can_control"] is True
    for tunnel in ({"base_url": "https://map.example.com"},
                   {"headers": {"X-Forwarded-For": "203.0.113.9"}}):
        assert web.get("/api/drive", **tunnel).get_json()["can_control"] is False
        assert web.post("/api/drive/finish", **tunnel).status_code == 403


def test_watchers_get_a_small_picture(drive):
    camera = Camera("0", "unused.pt", drive)
    camera.jpeg = b"old"
    stream = camera.stream(watching=True)
    camera.new_jpeg.wait = lambda timeout: None
    next(stream)
    assert camera.watchers == 1
    camera.publish(np.zeros((720, 1280, 3), np.uint8))
    picture = next(stream).split(b"\r\n\r\n", 1)[1]
    assert cv2.imdecode(np.frombuffer(picture, np.uint8), 1).shape == (360, 640, 3)
    stream.close()
    assert camera.watchers == 0
