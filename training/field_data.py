"""Where the field footage lives, and how its labels are read and split.

data/field/clips/<place>/      your videos
data/field/images/<place>/     still pictures taken from them
data/field/labels/<place>/     one text file per labelled picture

A place whose name starts with "test" is never trained on. A place with
"no_saplings" in its name holds pictures without any plants.
"""

import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELD = ROOT / "data" / "field"
OLD_MODEL = ROOT / "models" / "best1.pt"
NEW_MODEL = ROOT / "models" / "field.pt"

NAMES = {0: "healthy", 1: "dry"}
POINTS = 4  # Along the stem, top to bottom
COLUMNS = 5 + POINTS * 3  # class, box centre and size, then x, y, visible per point
VAL_SHARE = 0.15
MIXED = "mixed"  # Made by mix_pictures.py: trained on, but never measured on.


def is_test(place):
    return place.lower().startswith("test")


def is_empty_place(place):
    return "no_saplings" in place.lower()


def pictures(field):
    return sorted(p for p in (field / "images").glob("*/*")
                  if p.suffix.lower() in (".jpg", ".jpeg", ".png"))


def label_path(picture):
    place = picture.parent
    return place.parent.parent / "labels" / place.name / (picture.stem + ".txt")


def read_labels(path):
    """Plants in one picture, with every number as a share of its width or height."""
    plants = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            values = [float(v) for v in line.split()]
        except ValueError:
            raise ValueError(f"{path}, line {number}: not a number") from None
        if len(values) != COLUMNS:
            raise ValueError(f"{path}, line {number}: {len(values)} numbers, expected {COLUMNS}")
        if values[0] not in NAMES or not all(0 <= v <= 1 for v in values[1:5]):
            raise ValueError(f"{path}, line {number}: wrong class or a box outside the picture")
        x, y, w, h = values[1:5]
        points = [values[i:i + 3] for i in range(5, COLUMNS, 3)]
        plants.append({
            "dry": values[0] == 1,
            "box": [x - w / 2, y - h / 2, x + w / 2, y + h / 2],
            "points": [[px, py] if visible else None for px, py, visible in points],
        })
    return plants


def write_labels(path, plants):
    lines = []
    for plant in plants:
        x1, y1, x2, y2 = (min(1.0, max(0.0, float(v))) for v in plant["box"])
        x1, x2, y1, y2 = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
        row = [(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1]
        if len(plant["points"]) != POINTS:
            raise ValueError(f"A plant needs {POINTS} stem points.")
        for point in plant["points"]:
            row += [0, 0, 0] if point is None else [
                *(min(1.0, max(0.0, float(v))) for v in point), 2]
        lines.append(" ".join([str(int(bool(plant["dry"])))] + [f"{v:.6g}" for v in row]))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(line + "\n" for line in lines))


def clip_of(picture):
    """frames.py names pictures <clip>_<frame number>."""
    return picture.parent.name, picture.stem.rpartition("_")[0] or picture.stem


def split(labelled):
    """Split {picture: plants} into train, val and test lists.

    Pictures from one clip look alike, so a clip never lands in both train and
    val. Otherwise the scores during training would look far too good.
    """
    test = [p for p in labelled if is_test(p.parent.name)]
    mixed = [p for p in labelled if p.parent.name == MIXED]
    clips = {}
    for picture in labelled:
        if not is_test(picture.parent.name) and picture.parent.name != MIXED:
            clips.setdefault(clip_of(picture), []).append(picture)

    train, val = [], []
    with_plants = [c for c in sorted(clips) if any(labelled[p] for p in clips[c])]
    without = [c for c in sorted(clips) if c not in with_plants]
    for group in (with_plants, without):
        random.Random(0).shuffle(group)
        wanted = VAL_SHARE * sum(len(clips[c]) for c in group)
        taken = 0
        for i, clip in enumerate(group):
            to_val = taken < wanted and i < len(group) - 1
            (val if to_val else train).extend(clips[clip])
            taken += len(clips[clip]) if to_val else 0
    return sorted(train + mixed), sorted(val), sorted(test)
