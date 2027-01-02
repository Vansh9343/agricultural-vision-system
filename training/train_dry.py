"""Train the healthy or dry check from a folder of online plant pictures.

    python training/train_dry.py data/online/houseplants

The pictures must be in folders with "healthy" and "wilted" (or "dry") in the name.
Your own pictures are only read, to count how many of your healthy plants it would
wrongly call dry. Nothing in data/field changes. Saves models/dry.pt.
"""

import argparse
import random
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

from field_data import FIELD, MIXED, ROOT, is_empty_place, label_path, pictures, read_labels

sys.path.insert(0, str(ROOT / "backend"))
from health import MODEL_PATH, SIZE, HealthChecker

WORK = ROOT / "data" / "online" / "dry_training"
VAL_SHARE = 0.2


def load(path):
    # cv2.imread can't open every Windows path, and returns None for a broken file.
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def fingerprint(image):
    """Nearly the same number for copies of one picture, whatever their size."""
    small = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    return sum(1 << i for i, bit in enumerate((small[:, 1:] > small[:, :-1]).ravel()) if bit)


def collect(source):
    """Returns {"healthy": [picture], "dry": [picture]} without copies."""
    found, prints = {"healthy": [], "dry": []}, []
    for path in sorted(source.rglob("*")):
        folder = path.parent.name.lower()
        kind = "dry" if "wilt" in folder or "dry" in folder else "healthy" if "healthy" in folder else None
        if kind is None or path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
            continue
        image = load(path)
        if image is None or min(image.shape[:2]) < 100:
            continue
        mark = fingerprint(image)
        # A copy in both training and checking would make the score look too good.
        if any((mark ^ other).bit_count() <= 4 for other in prints):
            continue
        prints.append(mark)
        found[kind].append(image)
    return found


def prepare(found, work):
    shutil.rmtree(work, ignore_errors=True)
    for kind, images in found.items():
        random.Random(0).shuffle(images)
        cut = round(len(images) * VAL_SHARE)
        for part, some in (("val", images[:cut]), ("train", images[cut:])):
            folder = work / part / kind
            folder.mkdir(parents=True)
            for n, image in enumerate(some):
                scale = 512 / max(image.shape[:2])
                if scale < 1:
                    image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(folder / f"{n:04d}.jpg"), image)


def measure(checker, work, field):
    """Print how it does on online pictures left out, and on your own plants."""
    scores = {}
    for kind in ("healthy", "dry"):
        images = [load(p) for p in sorted((work / "val" / kind).glob("*.jpg"))]
        scores[f"online {kind}"] = [checker.dryness(i, [[0, 0, i.shape[1], i.shape[0]]])[0] for i in images]
    for picture in pictures(field):
        place = picture.parent.name
        if place == MIXED or is_empty_place(place) or not label_path(picture).exists():
            continue
        plants = read_labels(label_path(picture))
        image = load(picture)
        if image is None or not plants:
            continue
        height, width = image.shape[:2]
        boxes = [[b * s for b, s in zip(p["box"], (width, height, width, height))] for p in plants]
        for plant, score in zip(plants, checker.dryness(image, boxes)):
            scores.setdefault(f"yours {'dry' if plant['dry'] else 'healthy'}, {place}", []).append(score)
    limits = (.5, .6, .7, .8, .9, .95)
    print(f"\n{'Called dry, by limit':32}{'plants':>8}" + "".join(f"{v:>8}" for v in limits))
    for name, values in scores.items():
        print(f"{name:32}{len(values):>8}" + "".join(f"{np.mean(np.array(values) >= v):>8.0%}" for v in limits))


def main():
    parser = argparse.ArgumentParser(description="Train the healthy or dry check")
    parser.add_argument("source", type=Path)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--cpu", action="store_true", help="train without a GPU")
    parser.add_argument("--data", type=Path, default=FIELD, help="your own pictures, only read")
    parser.add_argument("--work", type=Path, default=WORK)
    parser.add_argument("--out", type=Path, default=Path(MODEL_PATH))
    args = parser.parse_args()

    found = collect(args.source)
    print({kind: len(images) for kind, images in found.items()})
    if min(map(len, found.values())) < 20:
        raise SystemExit("Too few pictures. Use folders with healthy and wilted in their names.")
    prepare(found, args.work)

    from ultralytics import YOLO
    model = YOLO("yolov8s-cls.pt")
    model.train(data=str(args.work.resolve()), epochs=args.epochs, patience=15, imgsz=SIZE, batch=32,
                device="cpu" if args.cpu else 0, workers=2, project=str(args.work.resolve() / "runs"), name="dry",
                # Strong changes, because online photos look different from your camera.
                degrees=15, scale=0.5, hsv_h=0.02, hsv_s=0.6, hsv_v=0.5, erasing=0.3)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(model.trainer.best, args.out)
    print(f"Saved {args.out}")
    measure(HealthChecker(str(args.out)), args.work, args.data)


if __name__ == "__main__":
    main()
