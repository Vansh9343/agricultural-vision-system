"""Send the live map and camera to the public site, so anyone can watch from anywhere."""

import json
import os
import secrets
import threading
import time
from urllib.parse import urlsplit

PICTURE_SECONDS = 1 / 5
REPEAT_SECONDS = 3  # Lets watchers notice when the laptop has gone
RETRY_SECONDS = 3


class PublicSite:
    def __init__(self, address, key_path, state, camera=None):
        """state() returns the map as a dict, the same as /api/drive gives a watcher."""
        parts = urlsplit(address if "://" in address else "https://" + address)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError(f"{address} is not a web address.")
        self.address = f"{parts.scheme}://{parts.netloc}"
        self.key = self._key(key_path)
        self.state = state
        self.camera = camera
        self.connected = False
        self.watchers = 0

    @staticmethod
    def _key(path):
        """The public site belongs to the first key it sees, so keep this file."""
        try:
            with open(path) as f:
                return f.read().strip()
        except FileNotFoundError:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            key = secrets.token_urlsafe(32)
            with open(path, "w") as f:
                f.write(key)
            return key

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        from websocket import WebSocketBadStatusException, create_connection
        said = None
        while True:
            socket = None
            try:
                socket = create_connection("ws" + self.address[4:] + "/push", timeout=10,
                                           header={"X-Key": self.key})
                self.connected, said = True, None
                print(f"Public site connected: {self.address}")
                threading.Thread(target=self._listen, args=(socket,), daemon=True).start()
                self._send(socket)
            except WebSocketBadStatusException as error:
                problem = ("it belongs to another laptop's key" if error.status_code == 403
                           else f"it answered {error.status_code}")
            except Exception as error:  # No internet, or it dropped. The local map carries on.
                problem = str(error) or type(error).__name__
            if socket:
                socket.close()
            self.connected, self.watchers = False, 0
            if problem != said:
                said = problem
                print(f"Public site not connected: {problem}. Trying again.")
            time.sleep(RETRY_SECONDS)

    def _listen(self, socket):
        socket_open = True
        while socket_open:
            try:
                self.watchers = int(socket.recv() or 0)
            except Exception as error:
                # recv also times out when nobody joins or leaves, which is fine.
                socket_open = "timed out" in str(error)
        socket.close()

    def _send(self, socket):
        text, text_at, picture, picture_at = None, 0, None, 0
        while True:
            now = time.monotonic()
            latest = json.dumps(self.state())
            if latest != text or now - text_at > REPEAT_SECONDS:
                socket.send(latest)
                text, text_at = latest, now
            jpeg = self.camera and self.camera.watch_jpeg
            if self.watchers and jpeg and jpeg is not picture and now - picture_at > PICTURE_SECONDS:
                socket.send_binary(jpeg)
                picture, picture_at = jpeg, now
            time.sleep(0.05)
