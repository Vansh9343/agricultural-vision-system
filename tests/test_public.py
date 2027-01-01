import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from drive import Drive
from live_map import create_app, drive_state
from public import PublicSite


def test_key_is_made_once_and_kept(tmp_path):
    path = str(tmp_path / "data" / "key.txt")
    first = PublicSite("sapling-check.me.workers.dev/", path, dict)
    again = PublicSite("https://sapling-check.me.workers.dev", path, dict)
    assert first.key == again.key and len(first.key) >= 32
    assert first.address == again.address == "https://sapling-check.me.workers.dev"
    with pytest.raises(ValueError):
        PublicSite("ftp://example.com", path, dict)


def test_code_points_to_the_public_site_only_while_connected(tmp_path):
    drive = Drive(str(tmp_path))
    public = PublicSite("https://example.com", str(tmp_path / "key.txt"), dict)
    web = create_app(drive, public=public).test_client()
    assert web.get("/api/watch").get_json()["public"] is False
    public.connected, public.watchers = True, 4
    assert web.get("/api/watch").get_json() == {"address": "https://example.com/map", "public": True}
    assert web.get("/api/drive").get_json()["watchers"] == 4


def test_public_state_never_gives_control(tmp_path):
    assert drive_state(Drive(str(tmp_path)), None)["can_control"] is False


def test_message_while_sending_reaches_the_laptop(tmp_path):
    class Socket:
        messages = ["2", "3"]

        def recv(self):
            if self.messages:
                return self.messages.pop(0)
            raise ConnectionError("closed")

        def close(self): self.closed = True

    site, socket = PublicSite("https://example.com", str(tmp_path / "key.txt"), dict), Socket()
    site._listen(socket)
    assert site.watchers == 3 and socket.closed
