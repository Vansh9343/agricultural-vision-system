"""A made-up drive for showing the map without a camera. Always marked as demo data."""

import time

SPACING_M = 1.0
SPEED_M_S = 0.7
STEP_SECONDS = 0.1
# Stem angle at each planting spot, 90 is upright. None is a spot with no plant.
PLANTS = (88, 94, 85, 134, 91, None, 97, 86, 47, 92)
CROPS = ("tomato", "brinjal", "chilli")
DRY = (7,)  # Planting spots with a dry plant


def run_demo(drive, run, sleep=time.sleep):
    distance = 0.0
    now = 0.0
    end = len(PLANTS) * SPACING_M
    while distance < end and drive.run == run and drive.state == "driving":
        drive.set_position(distance_m=round(distance, 2))
        spot = int(distance / SPACING_M)
        in_view = 0.2 < distance / SPACING_M - spot < 0.8
        if in_view and PLANTS[spot] is not None:
            wobble = (int(now / STEP_SECONDS) % 3 - 1) * 1.5
            drive.observe(spot, "left", PLANTS[spot] + wobble, 0.9, now, dry=spot in DRY,
                          crop=(CROPS[spot % len(CROPS)], 1.0))
        drive.settle(now)
        sleep(STEP_SECONDS)
        now += STEP_SECONDS
        distance += SPEED_M_S * STEP_SECONDS
    drive.finish(run)
