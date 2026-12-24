"""Measure a model on the test places, which training never saw.

    python training/test_model.py                          old model against new
    python training/test_model.py --model models/field.pt  one model
    python training/test_model.py --protractor             check lean against a protractor

It uses the live map's own limits, so the numbers match what the demo will do.
For --protractor, put photos of one plant each in data/field/protractor/ and end
each name with the lean you measured: plant07_25.jpg leans 25 degrees.
"""

import argparse
import re
import statistics
import sys
import time
from pathlib import Path

from field_data import (FIELD, NEW_MODEL, OLD_MODEL, ROOT, is_test, label_path, pictures,
                        read_labels)

sys.path.insert(0, str(ROOT / "backend"))
from camera import CONFIDENCE, IOU
from stem import is_upright, stem_angle

MATCH = 0.5  # Boxes must overlap this much to be the same plant
CLOSE_DEGREES = 5


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1])
    return w * h / (area - w * h)


def match(real, found):
    """Pair up plants, best overlap first. Returns [(real index, found index)]."""
    options = sorted(((overlap(r["box"], f["box"]), i, j) for i, r in enumerate(real)
                      for j, f in enumerate(found)), reverse=True)
    pairs, used_real, used_found = [], set(), set()
    for score, i, j in options:
        if score >= MATCH and i not in used_real and j not in used_found:
            pairs.append((i, j))
            used_real.add(i)
            used_found.add(j)
    return pairs


def cut_off(box, width):
    """The live map ignores plants at the side edges, so they are not scored."""
    return box[0] <= 2 or box[2] >= width - 2


def detect(model, picture):
    """Returns (plants, picture width, picture height, seconds taken)."""
    start = time.perf_counter()
    result = model.predict(str(picture), conf=CONFIDENCE, iou=IOU, agnostic_nms=True,
                           verbose=False)[0]
    seconds = time.perf_counter() - start
    height, width = result.orig_shape
    plants = [{"kind": result.names[int(kind)], "box": box, "confidence": confidence,
               "angle": stem_angle(points, box)}
              for kind, box, confidence, points in zip(
                  result.boxes.cls.tolist(), result.boxes.xyxy.tolist(),
                  result.boxes.conf.tolist(), result.keypoints.xy.tolist())]
    return plants, width, height, seconds


def real_plants(picture, width, height):
    plants = []
    for plant in read_labels(label_path(picture)):
        x1, y1, x2, y2 = plant["box"]
        box = [x1 * width, y1 * height, x2 * width, y2 * height]
        points = [(p[0] * width, p[1] * height) if p else (0, 0) for p in plant["points"]]
        plants.append({"kind": "dry" if plant["dry"] else "healthy", "box": box,
                       "angle": stem_angle(points, box)})
    return plants


def share(part, whole):
    return f"{part} of {whole} ({100 * part / whole:.0f}%)" if whole else "nothing to check"


def test(model, test_pictures):
    total = found_count = false_alarms = alarm_pictures = 0
    health = {"healthy": [], "dry": []}
    errors, same_verdict, unreadable, times = [], 0, 0, []
    for picture in test_pictures:
        found, width, height, seconds = detect(model, picture)
        times.append(seconds)
        real = real_plants(picture, width, height)
        pairs = match(real, found)
        paired_real, paired_found = {i for i, _ in pairs}, {j for _, j in pairs}
        whole = {i for i, r in enumerate(real) if not cut_off(r["box"], width)}
        total += len(whole)
        found_count += len(paired_real & whole)
        alarms = sum(j not in paired_found and not cut_off(f["box"], width)
                     for j, f in enumerate(found))
        false_alarms += alarms
        alarm_pictures += alarms > 0
        for i, j in pairs:
            if i not in whole:
                continue
            health[real[i]["kind"]].append(found[j]["kind"] == real[i]["kind"])
            if real[i]["angle"] is None or cut_off(found[j]["box"], width):
                continue
            if found[j]["angle"] is None:
                unreadable += 1
                continue
            errors.append(abs(found[j]["angle"] - real[i]["angle"]))
            same_verdict += is_upright(found[j]["angle"]) == is_upright(real[i]["angle"])

    print(f"  Saplings found:          {share(found_count, total)}")
    print(f"  False alarms:            {false_alarms}, in {share(alarm_pictures, len(test_pictures))} pictures")
    if "dry" in model.names.values():
        print(f"  Healthy called healthy:  {share(sum(health['healthy']), len(health['healthy']))}")
        print(f"  Dry called dry:          {share(sum(health['dry']), len(health['dry']))}")
    else:
        print("  Healthy or dry:          this model can't tell")
    print(f"  Upright or tilted right: {share(same_verdict, len(errors))}")
    print(f"  Stem unreadable:         {share(unreadable, unreadable + len(errors))}")
    if errors:
        print(f"  Lean against your labels: typically {statistics.median(errors):.1f} degrees off")
    speed = statistics.median(times)
    print(f"  Speed on this computer:  {1000 * speed:.0f} ms a picture, about {1 / speed:.0f} a second")


def test_protractor(model, folder):
    errors, missed = [], []
    for picture in sorted(folder.glob("*")):
        lean = re.search(r"_(\d+(?:\.\d+)?)$", picture.stem)
        if picture.suffix.lower() not in (".jpg", ".jpeg", ".png") or not lean:
            continue
        plants = detect(model, picture)[0]
        best = max(plants, key=lambda p: p["confidence"], default=None)
        if best is None or best["angle"] is None:
            missed.append(picture.name)
            continue
        measured = abs(best["angle"] - 90)
        errors.append(abs(measured - float(lean[1])))
        print(f"  {picture.name}: protractor {float(lean[1]):.0f}, model {measured:.0f}")
    if missed:
        print(f"  No plant or no readable stem: {', '.join(missed)}")
    if errors:
        close = sum(e <= CLOSE_DEGREES for e in errors)
        print(f"  Average {statistics.mean(errors):.1f} degrees off, worst {max(errors):.1f}, "
              f"within {CLOSE_DEGREES} degrees: {share(close, len(errors))}")
    elif not missed:
        print(f"  No photos named like plant07_25.jpg in {folder}")


def main():
    parser = argparse.ArgumentParser(description="Measure a model on pictures it never saw")
    parser.add_argument("--model", type=Path, action="append", help="default: old and new")
    parser.add_argument("--protractor", action="store_true")
    parser.add_argument("--data", type=Path, default=FIELD)
    args = parser.parse_args()

    test_pictures = [p for p in pictures(args.data)
                     if is_test(p.parent.name) and label_path(p).exists()]
    if not test_pictures and not args.protractor:
        raise SystemExit('No labelled test pictures. Film a place in a folder whose name starts with "test".')

    from ultralytics import YOLO
    for path in args.model or [p for p in (OLD_MODEL, NEW_MODEL) if p.exists()]:
        model = YOLO(path)
        print(f"\n{path.name}")
        if args.protractor:
            test_protractor(model, args.data / "protractor")
        else:
            detect(model, test_pictures[0])  # The first picture is always slow.
            test(model, test_pictures)


if __name__ == "__main__":
    main()
