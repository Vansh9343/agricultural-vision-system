"""One drive past the plants: which spots were seen, and how each one is doing."""

import csv
import io
import json
import math
import os
import statistics
import threading
from datetime import datetime

from row import RowMap
from stem import is_upright

# A plant must be seen in this many frames before it goes on the map.
MIN_SIGHTINGS = 3
# A plant that left the picture after fewer sightings than this was a mistake.
GLIMPSES = 5
# A missed spot is only marked between plants seen this often, because a plant the
# model picks up late would look like a gap at first.
GAP_SIGHTINGS = 10
# A crop is named once it has at least this share of the votes.
CROP_SHARE = 0.6
# A plant's result is settled once it has been out of view for this long.
SETTLE_SECONDS = 1.5

NEEDS_ATTENTION = ("tilted", "empty")
CSV_FIELDS = ("row", "number", "crop", "status", "lean_degrees", "health", "confidence",
              "distance_m", "lat", "lon", "seen_at", "source")


class Drive:
    """Thread-safe: the camera thread writes while web requests read."""

    def __init__(self, save_dir):
        self.save_dir = save_dir
        self.lock = threading.RLock()
        self.run = 0  # Goes up with every drive, so old threads can tell they are stale.
        self.state = "idle"  # idle, driving or finished
        self.source = None  # camera, video or demo
        self.layout = "one"  # one row, or "two" for a row on each side
        self.spacing_m = None
        self.started_at = None
        self._clear()

    def _clear(self):
        self.plants = {}  # tracker id -> everything seen of that plant
        self.spots = []
        self.next_id = 1
        self.row_map = RowMap()
        self.glimpsed = set()  # spots of plants seen too briefly to be real
        self.hidden = set()  # spots that may be plants already counted
        self.gap_spots = {}  # (plant before, plant after, which one) -> empty spot
        self.removed_gaps = set()
        self.last_distance = {}  # row -> where its latest plant was seen
        self.position = {"distance_m": None, "lat": None, "lon": None}

    def start(self, source, layout="one", spacing_m=None):
        with self.lock:
            if self.state == "driving":
                raise ValueError("A drive is already running. Finish it first.")
            self._clear()
            self.run += 1
            self.state = "driving"
            self.source = source
            self.layout = layout
            self.spacing_m = spacing_m
            self.started_at = datetime.now()
            return self.run

    def finish(self, run=None):
        with self.lock:
            if self.state != "driving" or run not in (None, self.run):
                return
            for spot in self.spots:
                spot["settled"] = True
            self.hidden = set()
            self.state = "finished"
            self._save()

    def set_position(self, distance_m=None, lat=None, lon=None):
        """Latest reading from a wheel sensor or GPS, if the buggy has one."""
        with self.lock:
            self.position = {"distance_m": distance_m, "lat": lat, "lon": lon}

    def observe(self, plant_id, side, angle, confidence, now, dry=None, crop=None):
        """Record one sighting.

        angle is None when the stem could not be read, and dry is None when the
        model can't tell healthy from dry. crop is (name, confidence), if known.
        """
        with self.lock:
            if self.state != "driving":
                return
            plant = self.plants.setdefault(
                plant_id, {"sightings": 0, "angles": [], "dry": [], "crops": {},
                           "confidence": 0.0, "spot": None})
            plant["sightings"] += 1
            plant["last_seen"] = now
            plant["confidence"] = max(plant["confidence"], confidence)
            if angle is not None:
                plant["angles"].append(angle)
            if dry is not None:
                plant["dry"].append(dry)
            if crop:
                name, sure = crop
                plant["crops"][name] = plant["crops"].get(name, 0) + sure
            if plant["sightings"] < MIN_SIGHTINGS:
                return
            if plant["spot"] is None:
                plant["spot"] = self._add_plant_spot(side)
            spot = plant["spot"]
            spot["settled"] = False
            spot["confidence"] = round(plant["confidence"], 2)
            if plant["dry"]:
                # One odd frame must not decide, so go with most of the sightings.
                mostly_dry = sum(plant["dry"]) * 2 > len(plant["dry"])
                spot["health"] = "dry" if mostly_dry else "healthy"
            if plant["crops"]:
                name = max(plant["crops"], key=plant["crops"].get)
                share = plant["crops"][name] / sum(plant["crops"].values())
                spot["crop"] = name if share >= CROP_SHARE else None
            # A stem that is only readable now and then gives a chance angle, so
            # most sightings must agree that it can be read.
            readable = len(plant["angles"])
            if readable >= MIN_SIGHTINGS and readable * 2 >= plant["sightings"]:
                angle = statistics.median(plant["angles"])
                spot["angle"] = round(angle, 1)
                spot["status"] = "upright" if is_upright(angle) else "tilted"
            else:
                spot["angle"] = None
                spot["status"] = "unclear"

    def locate(self, seen, moved=None, crops=None):
        """Tell which plants are in view. seen: {tracker id: (x, width)} in pixels.
        See RowMap.locate for the rest."""
        with self.lock:
            if self.state != "driving" or self.layout != "one":
                return {i: i for i in seen}
            return self.row_map.locate(seen, moved, crops)

    def arrange(self):
        """Put the row in planting order and mark gaps where plants are missing."""
        with self.lock:
            if self.state != "driving" or self.layout != "one":
                return
            if self.spacing_m and self.position["distance_m"] is not None:
                return  # Real distance is better, and _add_empty_spots uses it.
            self.hidden = {self.plants[p]["spot"]["id"] for p in self.row_map.pending()
                           if p in self.plants and self.plants[p]["spot"]}
            latest = max((plant["last_seen"] for plant in self.plants.values()), default=0)
            self.glimpsed = {
                plant["spot"]["id"] for plant in self.plants.values()
                if plant["spot"] and plant["sightings"] < GLIMPSES
                and latest - plant["last_seen"] > SETTLE_SECONDS}
            listed = {p for p, plant in self.plants.items()
                      if plant["spot"] and plant["spot"]["id"] not in self.glimpsed}
            sure = {p for p in listed if self.plants[p]["sightings"] >= GAP_SIGHTINGS}
            shown = {spot["id"] for spot in self.spots}
            spots, before = [], None
            for plant, missed in self.row_map.order(listed, sure):
                for n in range(missed):
                    key = (before, plant, n)
                    if key not in self.gap_spots:
                        self.gap_spots[key] = self._new_spot("one", "empty", settled=True)
                    if key not in self.removed_gaps:
                        spots.append(self.gap_spots[key])
                if self.plants[plant]["spot"]["id"] in shown:
                    spots.append(self.plants[plant]["spot"])
                before = plant
            placed = {spot["id"] for spot in spots}
            placed |= {self.plants[p]["spot"]["id"] for p in self.row_map.same
                       if p in self.plants and self.plants[p]["spot"]}
            self.spots = spots + [s for s in self.spots
                                  if s["id"] not in placed and s["status"] != "empty"]

    def settle(self, now):
        """Settle the plants the buggy has passed."""
        with self.lock:
            if self.state != "driving":
                return
            changed = False
            for plant in self.plants.values():
                spot = plant["spot"]
                if spot and not spot["settled"] and now - plant["last_seen"] > SETTLE_SECONDS:
                    spot["settled"] = changed = True
            if changed:
                self._save()

    def remove(self, spot_id):
        with self.lock:
            kept = [s for s in self.spots if s["id"] != spot_id]
            if len(kept) == len(self.spots):
                return False
            self.spots = kept
            self.removed_gaps.update(k for k, s in self.gap_spots.items() if s["id"] == spot_id)
            self._save()
            return True

    def _add_plant_spot(self, side):
        row = side if self.layout == "two" else "one"
        self._add_empty_spots(row)
        return self._add_spot(row, "unclear", **self.position)

    def _add_empty_spots(self, row):
        """A gap of two or more planting distances means plants are missing."""
        here = self.position["distance_m"]
        # Kept apart from the spots, so removing one doesn't look like a gap.
        last = self.last_distance.get(row)
        if here is None:
            return
        self.last_distance[row] = here
        if last is None or not self.spacing_m:
            return
        missing = round((here - last) / self.spacing_m) - 1
        for n in range(1, missing + 1):
            at = round(last + n * (here - last) / (missing + 1), 2)
            self._add_spot(row, "empty", distance_m=at, settled=True)

    def _add_spot(self, *args, **details):
        spot = self._new_spot(*args, **details)
        self.spots.append(spot)
        return spot

    def _new_spot(self, row, status, distance_m=None, lat=None, lon=None, settled=False):
        spot = {"id": self.next_id, "row": row, "status": status, "angle": None, "health": None,
                "crop": None,
                "confidence": None, "distance_m": distance_m, "lat": lat, "lon": lon,
                "seen_at": datetime.now().isoformat(timespec="seconds"), "settled": settled}
        self.next_id += 1
        return spot

    def snapshot(self):
        with self.lock:
            counts = {}
            spots = []
            for spot in self.spots:
                if spot["id"] in self.hidden | self.glimpsed:
                    continue
                counts[spot["row"]] = counts.get(spot["row"], 0) + 1
                spots.append({**spot, "number": counts[spot["row"]]})
            status = [s["status"] for s in spots]
            return {
                "state": self.state,
                "source": self.source,
                "layout": self.layout,
                "started_at": self.started_at and self.started_at.isoformat(timespec="seconds"),
                "distance_m": self.position["distance_m"],
                "checked": len(spots),
                "needs_attention": sum(
                    s["status"] in NEEDS_ATTENTION or s["health"] == "dry" for s in spots),
                "dry": sum(s["health"] == "dry" for s in spots),
                "unclear": status.count("unclear"),
                "spots": spots,
            }

    def to_csv(self):
        snapshot = self.snapshot()
        out = io.StringIO()
        writer = csv.DictWriter(out, CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for spot in snapshot["spots"]:
            lean = None if spot["angle"] is None else round(abs(spot["angle"] - 90), 1)
            writer.writerow({**spot, "lean_degrees": lean, "source": snapshot["source"]})
        return out.getvalue()

    def path(self):
        """Where this drive is saved, without the file ending."""
        return os.path.join(self.save_dir, f"drive_{self.started_at:%Y%m%d_%H%M%S}_{self.source}")

    def _save(self):
        """Keep the drive on disk, so a crash or flat battery doesn't lose it."""
        os.makedirs(self.save_dir, exist_ok=True)
        path = self.path() + ".json"
        with open(path + ".tmp", "w") as f:
            json.dump(self.snapshot(), f, indent=2)
        os.replace(path + ".tmp", path)


def number_or_none(value, name, low=-math.inf, high=math.inf):
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if not low <= number <= high or math.isinf(number):
        raise ValueError(f"{name} must be a number in range.")
    return number
