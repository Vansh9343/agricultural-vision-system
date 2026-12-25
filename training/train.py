"""Check the labels, then train the detector on them.

    python training/train.py --check     only check the labels
    python training/train.py             check, then train on the NVIDIA GPU
    python training/train.py --resume    carry on after a crash or shutdown

Training starts from models/best1.pt and saves the best result as models/field.pt.
"""

import argparse
import shutil
from pathlib import Path

import yaml

from field_data import (FIELD, NAMES, NEW_MODEL, OLD_MODEL, POINTS, is_empty_place,
                        label_path, pictures, read_labels, split)

NO_GPU = """PyTorch can't see an NVIDIA GPU, so training would take many hours.
On Windows, plain "pip install torch" has no GPU support. Install the GPU version
as shown in training/README.md, or add --cpu to train slowly anyway."""


def load(field):
    """Read every label. Returns ({picture: plants}, number still unlabelled)."""
    labelled, waiting, problems = {}, 0, []
    for picture in pictures(field):
        path = label_path(picture)
        if not path.exists():
            waiting += 1
            continue
        try:
            plants = read_labels(path)
        except ValueError as error:
            problems.append(str(error))
            continue
        for number, plant in enumerate(plants, 1):
            seen = [p for p in plant["points"] if p]
            if len(seen) > 1 and seen[0][1] > seen[-1][1]:
                problems.append(f"{picture}, plant {number}: point 1 is below point 4. "
                                "Point 1 is the top of the stem.")
        if plants and is_empty_place(picture.parent.name):
            problems.append(f"{picture}: has plants, but its folder says no_saplings")
        labelled[picture] = plants
    if problems:
        raise SystemExit("Fix these first:\n  " + "\n  ".join(problems))
    return labelled, waiting


def report(labelled, waiting, parts):
    print(f"{'':10}{'pictures':>10}{'healthy':>10}{'dry':>10}{'no plants':>11}")
    for name, part in parts.items():
        plants = [plant for picture in part for plant in labelled[picture]]
        dry = sum(plant["dry"] for plant in plants)
        empty = sum(not labelled[picture] for picture in part)
        print(f"{name:10}{len(part):>10}{len(plants) - dry:>10}{dry:>10}{empty:>11}")
        if plants and not dry:
            print(f"  Warning: no dry plants in {name}.")
        if not empty:
            print(f"  Warning: no pictures without plants in {name}, so false alarms go unchecked.")
    if waiting:
        print(f"{waiting} pictures are not labelled yet and are left out.")
    if not parts["test"]:
        print("Warning: no labelled test place, so you can't measure real accuracy. "
              'Film one in a folder whose name starts with "test".')


def write_dataset(field, parts):
    """Write the file lists and settings that Ultralytics reads."""
    for name, part in parts.items():
        lines = "".join(f"{p.resolve().as_posix()}\n" for p in part)
        (field / f"{name}.txt").write_text(lines, encoding="utf-8")
    # Ultralytics can miss a corrected label if the file size stays the same.
    for cache in (field / "labels").glob("*.cache"):
        cache.unlink()
    path = field / "dataset.yaml"
    path.write_text(yaml.safe_dump({
        "path": field.resolve().as_posix(),
        "train": "train.txt", "val": "val.txt", "test": "test.txt",
        "names": NAMES,
        "kpt_shape": [POINTS, 3],
        "flip_idx": list(range(POINTS)),  # Mirroring keeps top at the top.
    }, sort_keys=False), encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser(description="Train the sapling detector")
    parser.add_argument("--check", action="store_true", help="check the labels and stop")
    parser.add_argument("--resume", action="store_true", help="carry on with the last training")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--batch", type=int, help="pictures at a time; lower it if memory runs out")
    parser.add_argument("--size", type=int, default=640, help="picture size used for training")
    parser.add_argument("--cpu", action="store_true", help="train without a GPU")
    parser.add_argument("--data", type=Path, default=FIELD)
    parser.add_argument("--out", type=Path, default=NEW_MODEL)
    args = parser.parse_args()

    if not args.resume:
        labelled, waiting = load(args.data)
        parts = dict(zip(("train", "val", "test"), split(labelled)))
        report(labelled, waiting, parts)
        if not any(labelled[p] for p in parts["train"]) or not any(labelled[p] for p in parts["val"]):
            raise SystemExit("Training needs labelled plants from at least two clips outside the test place.")
        if args.check:
            return

    import torch
    from ultralytics import YOLO
    if not torch.cuda.is_available() and not args.cpu:
        raise SystemExit(NO_GPU)

    runs = args.data / "runs"
    if args.resume:
        started = sorted(runs.glob("*/weights/last.pt"), key=lambda p: p.stat().st_mtime)
        model = YOLO(started[-1]) if started else None
        if model is None or model.ckpt["epoch"] < 0:  # Finished runs are marked -1.
            raise SystemExit("There is no unfinished training to resume.")
        model.train(resume=True)
    else:
        model = YOLO(OLD_MODEL)
        model.train(
            data=str(write_dataset(args.data, parts)), epochs=args.epochs, patience=30,
            imgsz=args.size, batch=args.batch or (8 if args.cpu else -1),
            device="cpu" if args.cpu else 0, workers=4,
            project=str(runs.resolve()), name="train",
            degrees=10,  # More leaning plants; the stem points turn with the picture.
            hsv_h=0.01, hsv_s=0.4,  # Gentler than usual: colour tells dry from healthy.
            hsv_v=0.5)  # Bright noon to dull morning
    args.out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(model.trainer.best, args.out)
    print(f"\nSaved {args.out}. Next: python training/test_model.py")


if __name__ == "__main__":
    main()
