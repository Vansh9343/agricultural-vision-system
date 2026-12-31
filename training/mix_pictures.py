"""Make practice pictures: your plants cut out and put in front of messy places.

    python training/mix_pictures.py --backgrounds folder/with/any/pictures

A detector trained only on plain walls and floors misses plants in front of
clutter, or with the pot cut off by the picture. The new pictures go in
data/field/images/mixed, which is only ever trained on, never measured on.
Running it again replaces them.
"""

import argparse
import random
import shutil
from pathlib import Path

import cv2
import numpy as np

from field_data import FIELD, MIXED, is_empty_place, is_test, label_path, pictures, read_labels, write_labels

WIDTH, HEIGHT = 1280, 720


def overlaps(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def cut_out(image, box, points):
    """Cut a plant and its pot out. Returns (picture, mask, box, points) or None."""
    height, width = image.shape[:2]
    x1, y1, x2, y2 = box
    tall = y2 - y1
    soil_x, soil_y = points[-1]
    left, right = int(max(0, min(x1, soil_x - .45 * tall) - 8)), int(min(width, max(x2, soil_x + .45 * tall) + 8))
    top, bottom = int(max(0, y1 - 8)), int(min(height, soil_y + tall))
    part = image[top:bottom, left:right]
    # How far each spot is from the plain surroundings, in colour and brightness.
    scale = 200 / max(part.shape[:2])
    small = cv2.resize(cv2.cvtColor(part, cv2.COLOR_BGR2LAB), None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    around = cv2.resize(cv2.medianBlur(small, 71), part.shape[1::-1])
    lab = cv2.cvtColor(part, cv2.COLOR_BGR2LAB).astype(np.int16)
    apart = np.abs(lab - around)
    b, g, r = [part[..., i].astype(np.int16) for i in range(3)]
    green = (np.minimum(g, r + 25) - b > 18) & (g >= r - 22) & (g > 35)
    plant = (green | (apart[..., 0] > 38) | (apart[..., 1] + apart[..., 2] > 13)).astype(np.uint8)
    plant[:, :int(max(0, x1 - left - 6))] = 0
    plant[:, int(x2 - left + 6):] = 0
    soil = int(soil_y - top)
    plant[soil:] = 0
    stem = [(int(x - left), int(y - top)) for x, y in points]
    for a, c in zip(stem, stem[1:]):
        cv2.line(plant, a, c, 1, max(3, int(tall / 40)))
    # The pot is the dark thing the stem stands in.
    dark = (lab[..., 0] < 75).astype(np.uint8)
    dark[:max(0, soil - int(.06 * tall))] = 0
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    count, parts, stats, _ = cv2.connectedComponentsWithStats(dark)
    near = parts[max(0, soil - 5):soil + int(.12 * tall) + 6, max(0, stem[-1][0] - 15):stem[-1][0] + 15]
    near = near[near > 0]
    if not near.size:
        return None
    pot = np.bincount(near).argmax()
    if stats[pot][2] > 1.1 * tall or stats[pot][2] < .15 * tall:
        return None
    pot_mask = np.zeros_like(plant)
    shape = max(cv2.findContours((parts == pot).astype(np.uint8), cv2.RETR_EXTERNAL,
                                 cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea)
    cv2.drawContours(pot_mask, [cv2.convexHull(shape)], -1, 1, -1)
    mask = np.maximum(plant, pot_mask) * 255
    return part, mask, [x1 - left, y1 - top, x2 - left, y2 - top], [[x - left, y - top] for x, y in points]


def load_plants(field):
    plants = []
    for picture in pictures(field):
        place = picture.parent.name
        if place == MIXED or is_test(place) or is_empty_place(place) or not label_path(picture).exists():
            continue
        labels = read_labels(label_path(picture))
        image = None
        for n, plant in enumerate(labels):
            x1, y1, x2, y2 = plant["box"]
            alone = not any(overlaps(plant["box"], other["box"]) for m, other in enumerate(labels) if m != n)
            whole = x1 > .003 and x2 < .997 and y1 > .003 and y2 < .97 and y2 - y1 > .15
            if not (alone and whole and all(plant["points"])):
                continue
            image = cv2.imread(str(picture)) if image is None else image
            height, width = image.shape[:2]
            cut = cut_out(image, [x1 * width, y1 * height, x2 * width, y2 * height],
                          [[x * width, y * height] for x, y in plant["points"]])
            if cut:
                plants.append((*cut, plant["dry"]))
    return plants


def background(path):
    image = cv2.imread(str(path))
    if image is None:
        return None
    height, width = image.shape[:2]
    share = random.uniform(.6, 1)
    w = int(min(width, height * WIDTH / HEIGHT) * share)
    h = int(w * HEIGHT / WIDTH)
    x, y = random.randint(0, width - w), random.randint(0, height - h)
    image = cv2.resize(image[y:y + h, x:x + w], (WIDTH, HEIGHT))
    if random.random() < .5:
        image = image[:, ::-1]
    return np.clip(image * random.uniform(.6, 1.2), 0, 255).astype(np.uint8)


def put(scene, cut, tall):
    """Paste one plant, tall pixels high, into the scene. Returns its label."""
    part, mask, box, points, dry = cut
    scale = tall / (box[3] - box[1])
    turn = cv2.getRotationMatrix2D((0, 0), random.gauss(0, 8), scale)
    if random.random() < .5:
        turn = turn @ np.array([[-1, 0, 0], [0, 1, 0], [0, 0, 1.]])
    move = lambda p: turn[:, :2] @ np.array(p) + turn[:, 2]
    corners = np.array([move(p) for p in ([box[0], box[1]], [box[2], box[1]], [box[0], box[3]], [box[2], box[3]])])
    middle, soil = corners[:, 0].mean(), move(points[-1])[1]
    turn[0, 2] += random.uniform(.02, .98) * WIDTH - middle
    # The soil is often below the picture when the camera is close.
    turn[1, 2] += random.uniform(max(.45, .7 * tall / HEIGHT), 1.12) * HEIGHT - soil
    if scale < .8:
        part = cv2.GaussianBlur(part, (0, 0), .4 / scale)
    moved = cv2.warpAffine(part, turn, (WIDTH, HEIGHT), borderMode=cv2.BORDER_REPLICATE)
    cover = cv2.GaussianBlur(cv2.warpAffine(mask, turn, (WIDTH, HEIGHT)), (3, 3), 0)
    if (cover > 128).sum() < .01 * tall * tall:
        return None
    light = np.clip(moved * np.random.uniform(.94, 1.06, 3) * random.uniform(.65, 1.35), 0, 255)
    share = cover[..., None] / 255
    scene[:] = (scene * (1 - share) + light * share).astype(np.uint8)
    # A slightly turned box is looser than a drawn one, so measure the leaves instead.
    leaves = cv2.warpAffine(mask * (np.arange(len(mask))[:, None] <= points[-1][1]).astype(np.uint8), turn, (WIDTH, HEIGHT)) > 128
    ys, xs = np.nonzero(leaves)
    if len(xs) < 200:
        return None
    x1, x2 = np.percentile(xs, [.3, 99.7])
    y1, y2 = np.percentile(ys, [.2, 100])
    spots = [move(p) for p in points]
    return leaves, {
        "dry": dry, "box": [x1 / WIDTH, y1 / HEIGHT, x2 / WIDTH, y2 / HEIGHT],
        "points": [[x / WIDTH, y / HEIGHT] if 0 <= x < WIDTH and 0 <= y < HEIGHT else None for x, y in spots]}


def make(plants, path):
    scene = background(path)
    if scene is None:
        return None
    sizes = sorted(random.uniform(.25, 1.15) * HEIGHT for _ in range(random.choice([1, 1, 1, 2, 2, 3, 4])))
    placed = []
    for tall in sizes:  # Near plants last, in front of the far ones.
        found = put(scene, random.choice(plants), tall)
        if found:
            leaves = found[0]
            for other in placed:
                other[0] &= ~leaves
            placed.append([leaves, found[1], leaves.sum()])
    labels = [label for leaves, label, size in placed if leaves.sum() > .4 * size]
    if random.random() < .3:
        length = random.choice([5, 9, 13, 17])
        scene = cv2.blur(scene, (length, 1) if random.random() < .7 else (1, length))
    return scene, labels


def main():
    parser = argparse.ArgumentParser(description="Make practice pictures with messy backgrounds")
    parser.add_argument("--backgrounds", type=Path, action="append", default=[],
                        help="folder of pictures without saplings; your no_saplings pictures are always used")
    parser.add_argument("--count", type=int, default=600)
    parser.add_argument("--data", type=Path, default=FIELD)
    args = parser.parse_args()

    random.seed(0)
    np.random.seed(0)
    plants = load_plants(args.data)
    if not plants:
        raise SystemExit("No labelled plants that stand apart from the others yet.")
    own = [p for p in pictures(args.data) if is_empty_place(p.parent.name)]
    given = [p for folder in args.backgrounds for p in sorted(folder.rglob("*"))
             if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    if not own and not given:
        raise SystemExit("No background pictures. Film some clips in a no_saplings folder, or use --backgrounds.")
    images, labels = args.data / "images" / MIXED, args.data / "labels" / MIXED
    for folder in (images, labels):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    made = 0
    while made < args.count:
        group = random.choice([g for g in (own, given, given) if g])
        mixed = make(plants, random.choice(group))
        if mixed is None:
            continue
        picture = images / f"mixed_{made:06d}.jpg"
        cv2.imwrite(str(picture), mixed[0], [cv2.IMWRITE_JPEG_QUALITY, random.randint(60, 95)])
        write_labels(label_path(picture), mixed[1])
        made += 1
    print(f"Cut out {len(plants)} plants and made {made} pictures in {images}.")


if __name__ == "__main__":
    main()
