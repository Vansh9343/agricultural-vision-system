"""Put the ready-made labels next to your pictures.

    python training/add_labels.py

Labels you saved yourself are kept. It also renames the first test place to
"platform", because those clips show the same places as the training clips.
The crop of each plant is listed in training/labels/crops/crops.txt.
"""

import shutil
from pathlib import Path

from field_data import FIELD, label_path, pictures

LABELS = Path(__file__).resolve().parent / "labels"


def rename_place(field, old, new):
    folders = [(field / kind / old, field / kind / new) for kind in ("clips", "images", "labels")]
    folders = [(a, b) for a, b in folders if a.exists()]
    taken = [str(b) for _, b in folders if b.exists()]
    if taken:
        raise SystemExit(f"Can't rename {old}, because this already exists: {', '.join(taken)}")
    for a, b in folders:
        a.rename(b)


def add_labels(field, source=LABELS):
    """Returns how many labels were added, already there, and without a picture."""
    ready = {path.stem: path for path in source.glob("*.txt")}
    added = kept = 0
    for picture in pictures(field):
        path = ready.pop(picture.stem, None)
        if path is None:
            continue
        target = label_path(picture)
        if target.exists():
            kept += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, target)
        added += 1
    return added, kept, len(ready)


if __name__ == "__main__":
    # The 30 December clips only. A test place filmed later keeps its name.
    if any((FIELD / "images" / "test_place2").glob("WIN_20261230_17_54_16_Pro_*")):
        rename_place(FIELD, "test_place2", "platform")
    added, kept, missing = add_labels(FIELD)
    print(f"Added {added} labels. Kept {kept} that were already there.")
    if missing:
        print(f"{missing} labels have no matching picture and were left out.")
