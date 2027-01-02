"""Keep clean pictures and every sighting of a drive.

They show afterwards why a result was wrong, and the pictures can be labelled and
trained on. They stay on this computer, in data/drives.
"""

import json
import os

import cv2

PICTURE_SECONDS = 0.4
MAX_PICTURES = 1000  # About 7 minutes and 200 MB for one drive


class Recorder:
    def __init__(self, path):
        self.folder = path + "_pictures"
        os.makedirs(self.folder, exist_ok=True)
        self.log = open(path + "_sightings.jsonl", "w", encoding="utf-8")
        self.next_picture = None
        self.saved = 0

    def add(self, frame, now, sightings, moved=None, work_ms=None):
        """frame must be clean, before anything is drawn on it. moved is how
        far the scene shifted since the last picture, if known, and work_ms
        how long that one took to check."""
        name = None
        if self.saved < MAX_PICTURES and (self.next_picture is None or now >= self.next_picture):
            name = f"{os.path.basename(self.folder)[:-9]}_{self.saved:06d}.jpg"
            cv2.imwrite(os.path.join(self.folder, name), frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
            self.next_picture = now + PICTURE_SECONDS
            self.saved += 1
        self.log.write(json.dumps({"t": round(now, 3), "picture": name,
                                   "moved": moved, "work_ms": work_ms, "plants": sightings}) + "\n")

    def close(self):
        self.log.close()
