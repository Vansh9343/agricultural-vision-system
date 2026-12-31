"""Work out how far one sapling leans from the model's four stem keypoints."""

import math

# 90 degrees is upright. Same limits as combined.py.
ANGLE_MIN = 60
ANGLE_MAX = 120

# Keypoints run from the top of the stem to the bottom. The lowest part counts
# most, because leaves and wind move the top.
SEGMENT_WEIGHTS = (0.2, 0.3, 0.5)

# The model sometimes finds a plant but bunches its keypoints into a few pixels.
# An angle from those is noise, so the stem must span this share of the box.
MIN_STEM_SHARE = 0.25


def stem_angle(keypoints, box):
    """Return the stem angle in degrees (90 is upright), or None if unreadable.

    keypoints: four (x, y) pairs, top to bottom; (0, 0) means not found.
    box: (x1, y1, x2, y2) of the same plant.
    """
    if len(keypoints) < 4:
        return None
    points = [(float(x), float(y)) for x, y in keypoints[:4]]
    found = [p for p in points if p != (0.0, 0.0) and all(map(math.isfinite, p))]
    if len(found) < 3:
        return None

    box_size = max(box[2] - box[0], box[3] - box[1])
    if math.dist(found[0], found[-1]) < MIN_STEM_SHARE * box_size:
        return None

    total = weight_sum = 0.0
    for top, bottom, weight in zip(points, points[1:], SEGMENT_WEIGHTS):
        if top not in found or bottom not in found or top == bottom:
            continue
        angle = abs(math.degrees(math.atan2(top[1] - bottom[1], bottom[0] - top[0])))
        total += angle * weight
        weight_sum += weight
    return total / weight_sum if weight_sum else None


def is_upright(angle):
    return ANGLE_MIN <= angle <= ANGLE_MAX
