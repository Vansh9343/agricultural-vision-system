"""Turn your clips into still pictures to label.

    python training/frames.py

Reads data/field/clips/<place>/ and keeps the sharpest picture from every half
second. Clips that were already done are skipped, so run it again after filming.
"""

import argparse
from pathlib import Path

import cv2

from field_data import FIELD, is_empty_place, label_path, write_labels

VIDEO = (".mp4", ".mov", ".avi", ".mkv", ".m4v")


def sharpness(frame):
    small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (640, 360))
    return cv2.Laplacian(small, cv2.CV_64F).var()


def extract(clip, folder, seconds):
    """Save the sharpest frame of each stretch of the clip. Returns how many."""
    capture = cv2.VideoCapture(str(clip))
    fps = capture.get(cv2.CAP_PROP_FPS) or 30
    stretch = max(1, round(fps * seconds))
    saved, number, best = [], 0, None

    def save():
        path = folder / f"{clip.stem}_{best[1]:06d}.jpg"
        if not cv2.imwrite(str(path), best[2], [cv2.IMWRITE_JPEG_QUALITY, 95]):
            raise SystemExit(f"Could not save {path}")
        saved.append(path)

    while True:
        ok, frame = capture.read()
        if not ok:
            break
        score = sharpness(frame)
        if best is None or score > best[0]:
            best = (score, number, frame)
        number += 1
        if number % stretch == 0:
            save()
            best = None
    if best:
        save()
    capture.release()
    return saved


def main():
    parser = argparse.ArgumentParser(description="Turn clips into pictures to label")
    parser.add_argument("--every", type=float, default=0.5, help="seconds between pictures")
    parser.add_argument("--data", type=Path, default=FIELD)
    args = parser.parse_args()

    clips = sorted(p for p in (args.data / "clips").glob("*/*") if p.suffix.lower() in VIDEO)
    if not clips:
        raise SystemExit(f"No clips yet. Put them in {args.data / 'clips'}, one folder per place.")
    total = 0
    for clip in clips:
        place = clip.parent.name
        folder = args.data / "images" / place
        folder.mkdir(parents=True, exist_ok=True)
        if any(p.stem.rpartition("_")[0] == clip.stem for p in folder.iterdir()):
            print(f"{place}/{clip.name}: already done")
            continue
        saved = extract(clip, folder, args.every)
        if is_empty_place(place):
            for picture in saved:  # Nothing to mark, so these count as labelled.
                write_labels(label_path(picture), [])
        total += len(saved)
        print(f"{place}/{clip.name}: {len(saved)} pictures" if saved
              else f"{place}/{clip.name}: could not be read. Convert it to MP4 (H.264).")
    print(f"{total} new pictures. Next: python training/label.py")


if __name__ == "__main__":
    main()
