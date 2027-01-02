"""Run a saved camera drive through the map again, to see what it would count now.

    python training/replay_drive.py data/drives/drive_20270102_154858_camera_sightings.jsonl

Drives from before 2 January evening didn't save how the camera moved. That is measured
from their saved pictures, so only the sightings that have a picture are used.
"""

import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

import cv2

from camera import RowFilter
from drive import Drive
from motion import Motion
from stem import stem_angle

WIDTH, HEIGHT = 1280, 720


def replay(lines, pictures, show=print):
    drive = Drive(tempfile.mkdtemp())
    drive.start("camera")
    motion, row_filter, shown = Motion(), RowFilter(), None
    for line in lines:
        frame = json.loads(line)
        if "moved" in frame:
            moved = frame["moved"]
        elif frame["picture"]:
            moved = motion.update(cv2.imread(os.path.join(pictures, frame["picture"])))
        else:
            continue
        plants = frame["plants"]
        soils = [p["stem"][-1][0] or (p["box"][0] + p["box"][2]) / 2 for p in plants]
        keep = row_filter.keep([p["id"] for p in plants], [p["box"] for p in plants], soils, HEIGHT)
        whole = {p["id"]: (p, soil) for p, soil, kept in zip(plants, soils, keep)
                 if kept and p["box"][0] > 2 and p["box"][2] < WIDTH - 2}
        places = drive.locate({i: (soil, p["box"][2] - p["box"][0]) for i, (p, soil) in whole.items()},
                              moved, {i: p["crop"] for i, (p, _) in whole.items() if p["crop"]})
        for i, (p, _) in whole.items():
            drive.observe(places[i], "left", stem_angle(p["stem"], p["box"]), p["confidence"],
                          frame["t"], crop=p["crop"])
        drive.arrange()
        drive.settle(frame["t"])
        row = [f"{spot['crop'] or 'no name'} {spot['status']}" for spot in drive.snapshot()["spots"]]
        if row != shown:
            show(f"{frame['t']:.1f} s: {len(row)}: {', '.join(row)}")
            shown = row
    drive.finish()
    return drive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sightings")
    path = parser.parse_args().sightings
    with open(path, encoding="utf-8") as file:
        finished = replay(file, path.replace("_sightings.jsonl", "_pictures"))
    print("Finished:", len(finished.snapshot()["spots"]))
