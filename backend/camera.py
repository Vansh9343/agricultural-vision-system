"""Read the camera, find saplings, follow each one, and report it to the drive."""

import math
import os
import threading
import time

# Without this, Windows can take minutes to open a webcam. Must be set before cv2 loads.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
import cv2
import numpy as np

from crops import MODEL_PATH as CROPS_PATH, CropNamer
from health import DRY_FROM, MODEL_PATH as HEALTH_PATH, HealthChecker
from motion import PLANT_SPEED, Motion
from recorder import Recorder
from stem import is_upright, stem_angle

CONFIDENCE = 0.5  # Needed for a plant's first sighting to count
KEEP_CONFIDENCE = 0.25  # Enough for a plant that was already found, so its box doesn't flicker
# Weaker sightings still help follow a plant. Without them, a plant whose
# confidence flickers around 0.5 is lost and then counted twice.
FOLLOW_CONFIDENCE = 0.1
IOU = 0.45
REJOIN_SECONDS = 0.5
TRACKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracker.yaml")
# A plant this much shorter than the ones beside it, and standing this much higher in
# the picture, is behind the row and not part of it.
BEHIND_HEIGHT, BEHIND_RISE = 0.6, 0.1
BEHIND_MEMORY = 0.6
INSIDE = 0.8  # A box with this much of it inside another may be the same plant twice
RETRY_SECONDS = 2
SPEED_FRAMES = 150  # Report the speed once, after this many pictures
# People watching on phones share one Wi-Fi, so they get a smaller, slower picture.
WATCH_WIDTH = 640
WATCH_SECONDS = 1 / 8

# The same colours as the page, as BGR. Orange means the plant needs help.
SKY, EARTH, ORANGE = (174, 220, 255), (10, 20, 72), (0, 90, 255)
FONT = cv2.FONT_HERSHEY_SIMPLEX


class LatestFrame:
    """Keep only the newest camera frame, so slow detection never falls behind."""

    def __init__(self, capture):
        self.capture = capture
        self.condition = threading.Condition()
        self.frame = None
        self.ended = False
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while not self.ended:
            ok, frame = self.capture.read()
            with self.condition:
                self.frame = frame if ok else None
                self.ended = self.ended or not ok
                self.condition.notify_all()
        self.capture.release()

    def read(self):
        with self.condition:
            self.condition.wait_for(lambda: self.frame is not None or self.ended, timeout=5)
            frame, self.frame = self.frame, None
            return frame

    def close(self):
        self.ended = True


class Rejoiner:
    """Give a plant its old id back when the tracker drops it and starts a new one."""

    def __init__(self):
        self.plants = {}  # id -> (last seen, centre x, centre y, width)
        self.alias = {}

    def resolve(self, boxes, now, moved=0.0):
        """boxes: {tracker id: box} for one frame. Returns {tracker id: plant id}.
        moved is how far the scene shifted in the picture since the last frame."""
        shift = (moved or 0.0) * PLANT_SPEED
        self.plants = {p: (seen, x + shift, y, w) for p, (seen, x, y, w) in self.plants.items()}
        taken = {self.alias[i] for i in boxes if i in self.alias}
        for i, (x1, y1, x2, y2) in boxes.items():
            x, y, width = (x1 + x2) / 2, (y1 + y2) / 2, x2 - x1
            if i not in self.alias:
                near = [(math.dist((x, y), (px, py)), plant)
                        for plant, (seen, px, py, pw) in self.plants.items()
                        if plant not in taken and now - seen <= REJOIN_SECONDS
                        and math.dist((x, y), (px, py)) < max(width, pw)]
                self.alias[i] = min(near)[1] if near else i
                taken.add(self.alias[i])
            self.plants[self.alias[i]] = (now, x, y, width)
        return {i: self.alias[i] for i in boxes}


def in_row(boxes, soils, height):
    """What each box is: "row" for a plant of the row, "behind" for a plant standing
    behind it, or "part" for a second box on a plant. soils: where each stem meets the
    soil."""
    def size(box):
        return (box[2] - box[0]) * (box[3] - box[1])

    def part_of(box, soil, other, other_soil):
        across = min(box[2], other[2]) - max(box[0], other[0])
        down = min(box[3], other[3]) - max(box[1], other[1])
        return (size(box) < size(other) and across > 0 and down > 0
                and across * down > INSIDE * size(box)
                and abs(soil - other_soil) < (other[2] - other[0]) / 2)
    order = [n for n in sorted(range(len(boxes)), key=lambda n: soils[n])
             if not any(part_of(boxes[n], soils[n], boxes[m], soils[m])
                        for m in range(len(boxes)) if m != n)]
    kinds = ["part"] * len(boxes)
    for at, n in enumerate(order):
        beside = [boxes[m] for m in order[max(0, at - 1):at] + order[at + 1:at + 2]]
        box = boxes[n]
        # Every plant beside it is much taller and stands closer to the camera.
        behind = beside and all(box[3] < other[3] - BEHIND_RISE * height for other in beside) and (
            box[3] - box[1] < BEHIND_HEIGHT * max(other[3] - other[1] for other in beside))
        kinds[n] = "behind" if behind else "row"
    return kinds


class RowFilter:
    """Remembers which plants stood behind the row, for the odd picture where a plant
    looks like part of it."""

    def __init__(self):
        self.behind = {}  # tracker id -> above zero if it was mostly behind lately

    def keep(self, ids, boxes, soils, height):
        """Which of these boxes are plants of the row: [True or False]."""
        kept = []
        for i, kind in zip(ids, in_row(boxes, soils, height)):
            if kind != "part":
                self.behind[i] = self.behind.get(i, 0) * BEHIND_MEMORY + (1 if kind == "behind" else -1)
            kept.append(kind == "row" and self.behind[i] <= 0)
        return kept


class Camera:
    def __init__(self, source, model_path, drive, knows_dry=False):
        self.is_file = os.path.isfile(source)
        self.source = int(source) if source.isdigit() else source
        self.model_path = model_path
        self.drive = drive
        self.model = None
        self.knows_dry = knows_dry
        self.recorder = None
        self.crop_namer = None
        self.health_checker = None
        self.tracked_run = None
        self.motion = Motion()
        self.work_ms = None  # time spent on the latest picture
        self.rejoiner = Rejoiner()
        self.row_filter = RowFilter()
        self.found = set()  # plants sighted with full confidence
        self.status = "starting"  # starting, ready, live or error
        self.message = "Loading the detection model"
        self.jpeg = None
        self.watch_jpeg = None
        self.watchers = 0
        self.public = False  # Also sent to the public site
        self.new_jpeg = threading.Condition()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        # Fields have no internet, so stop Ultralytics trying to phone home.
        os.environ.setdefault("YOLO_OFFLINE", "true")
        try:
            from ultralytics import YOLO
            self.model = YOLO(self.model_path)
        except Exception as error:
            self._set("error", f"The detection model did not load: {error}")
            return
        try:
            self.crop_namer = CropNamer()
        except Exception as error:  # The map still works without crop names.
            print(f"No crop names, because {CROPS_PATH} did not load: {error}")
        if self.knows_dry and os.path.exists(HEALTH_PATH):
            try:
                self.health_checker = HealthChecker()
            except Exception as error:
                print(f"No healthy or dry, because {HEALTH_PATH} did not load: {error}")
        while True:
            try:
                self._run_video() if self.is_file else self._run_live()
            except Exception as error:
                self._set("error", f"Detection stopped: {error}")
            time.sleep(RETRY_SECONDS)

    def _set(self, status, message=""):
        if (status, message) != (self.status, self.message) and message:
            print(message)
        self.status, self.message = status, message

    def _run_live(self):
        self._set("starting", "Opening the camera. This can take a few minutes.")
        capture = cv2.VideoCapture(self.source)
        if not capture.isOpened():
            self._set("error", f"Camera {self.source} did not open. Check the cable, "
                               "and close other apps that use the camera.")
            return
        if isinstance(self.source, int):
            # Webcams start at 640x480, which is less sharp and a different shape
            # from the training clips. One that can't do this keeps its own size.
            # Uncompressed, a USB webcam sends only about 10 of these a second.
            capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            capture.set(cv2.CAP_PROP_FPS, 30)
        frames = LatestFrame(capture)
        count, since = 0, None
        try:
            while (frame := frames.read()) is not None:
                self.process(frame, time.monotonic())
                self._set("live")
                # The first picture is slow, so start counting after it.
                since = since or time.monotonic()
                count += 1
                if count == SPEED_FRAMES:
                    speed = (count - 1) / (time.monotonic() - since)
                    print(f"Checking {speed:.0f} pictures a second "
                          f"at {frame.shape[1]}x{frame.shape[0]}.")
        finally:
            frames.close()
        self._set("error", "The camera stopped sending pictures. Trying to reconnect.")

    def _run_video(self):
        """Play a recorded drive from the start each time a drive begins."""
        self._set("ready", "Video loaded. Start a drive to play it.")
        while self.drive.state != "driving" or self.drive.source != "video":
            time.sleep(0.1)
        run = self.drive.run
        capture = cv2.VideoCapture(self.source)
        fps = capture.get(cv2.CAP_PROP_FPS) or 30
        count = 0
        try:
            while self.drive.run == run and self.drive.state == "driving":
                ok, frame = capture.read()
                if not ok:
                    break
                self.process(frame, count / fps)
                self._set("live")
                count += 1
        finally:
            capture.release()
            self.drive.finish(run)
        if not count:
            raise RuntimeError("the video file could not be read")

    def process(self, frame, now):
        if self.tracked_run != self.drive.run:
            for tracker in getattr(self.model.predictor, "trackers", []):
                tracker.reset()
            self.tracked_run = self.drive.run
            self.rejoiner = Rejoiner()
            self.row_filter = RowFilter()
            self.found = set()
            self._record(None)
        started = time.perf_counter()
        moved = self.motion.update(frame)
        for tracker in getattr(self.model.predictor, "trackers", []):
            tracker.gmc = self.motion
        result = self.model.track(frame, persist=True, tracker=TRACKER,
                                  conf=FOLLOW_CONFIDENCE, iou=IOU,
                                  agnostic_nms=True,  # One plant can't be healthy and dry at once
                                  verbose=False)[0]
        height, width = frame.shape[:2]
        # The demo simulates its own plants, so real sightings must stay out of it.
        recording = self.drive.source != "demo"
        if result.boxes.id is None:
            self._keep(frame, now, [], moved)
            self.drive.locate({}, moved)  # Tells the row map that a frame passed without plants
        else:
            ids, boxes = result.boxes.id.int().tolist(), result.boxes.xyxy.tolist()
            plant_ids = self.rejoiner.resolve(dict(zip(ids, boxes)), now, moved)
            # The separate check is better at this than the detector, if there is one.
            knows_dry = self.knows_dry and not self.health_checker and "dry" in result.names.values()
            sightings = []
            for track_id, box, confidence, keypoints, kind in zip(
                    ids, boxes, result.boxes.conf.tolist(), result.keypoints.xy.tolist(),
                    result.boxes.cls.tolist()):
                plant = plant_ids[track_id]
                if confidence >= CONFIDENCE:
                    self.found.add(plant)
                if plant in self.found and confidence >= KEEP_CONFIDENCE:
                    # A plant cut off by the side of the picture gives a wrong angle.
                    cut_off = box[0] <= 2 or box[2] >= width - 2
                    sightings.append((plant, box, confidence, keypoints, kind, cut_off))
            soils = [keypoints[-1][0] or (box[0] + box[2]) / 2
                     for _, box, _, keypoints, *_ in sightings]
            wanted = self.row_filter.keep(
                [s[0] for s in sightings], [s[1] for s in sightings], soils, height)
            sightings = [s for s, keep in zip(sightings, wanted) if keep]
            crops, dryness = {}, {}
            whole = {plant: box for plant, box, *_, cut_off in sightings if not cut_off}
            if self.crop_namer:
                crops = dict(zip(whole, self.crop_namer.name(frame, list(whole.values()))))
            if self.health_checker:
                dryness = dict(zip(whole, self.health_checker.dryness(frame, list(whole.values()))))
            places = {}
            if recording:
                places = self.drive.locate({
                    # A leaning plant still stands where its stem meets the soil.
                    plant: (keypoints[-1][0] or (box[0] + box[2]) / 2, box[2] - box[0])
                    for plant, box, _, keypoints, _, cut_off in sightings if not cut_off},
                    moved, crops)
            self._keep(frame, now, [
                {"id": plant, "place": places.get(plant), "box": [round(v) for v in box],
                 "confidence": round(confidence, 3), "stem": [[round(v) for v in p] for p in keypoints],
                 "crop": crops.get(plant), "dryness": dryness.get(plant)} for plant, box, confidence, keypoints, *_ in sightings], moved)
            for plant, box, confidence, keypoints, kind, cut_off in sightings:
                angle = None if cut_off else stem_angle(keypoints, box)
                dry = result.names[int(kind)] == "dry" if knows_dry else None
                if plant in dryness:
                    dry = dryness[plant] >= DRY_FROM
                side = "left" if (box[0] + box[2]) / 2 < width / 2 else "right"
                if recording and not cut_off:
                    self.drive.observe(places[plant], side, angle, confidence, now, dry,
                                       crops.get(plant))
                self._draw(frame, box, keypoints, angle, dry, crops.get(plant))
        if recording:
            self.drive.arrange()
            self.drive.settle(now)
        self.publish(frame)
        self.work_ms = round((time.perf_counter() - started) * 1000)

    def _record(self, recorder):
        if self.recorder:
            self.recorder.close()
        self.recorder = recorder

    def _keep(self, frame, now, sightings, moved=None):
        """Save what the camera saw. A full disk must not stop the drive."""
        if self.drive.source != "camera" or self.drive.state != "driving":
            self._record(None)
            return
        try:
            if not self.recorder:
                self._record(Recorder(self.drive.path()))
            self.recorder.add(frame, now, sightings, moved, self.work_ms)
        except OSError as error:
            print(f"This drive's pictures are not being saved: {error}")

    def publish(self, frame):
        """Make the picture available to everyone who has the page open."""
        jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
        watch_jpeg = None
        if self.watchers or self.public:  # Made once, however many people watch.
            height, width = frame.shape[:2]
            scale = min(1, WATCH_WIDTH / width)
            small = cv2.resize(frame, (round(width * scale), round(height * scale)),
                               interpolation=cv2.INTER_AREA)
            watch_jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 60])[1].tobytes()
        with self.new_jpeg:
            self.jpeg = jpeg
            self.watch_jpeg = watch_jpeg
            self.new_jpeg.notify_all()

    @staticmethod
    def _draw(frame, box, keypoints, angle, dry, crop):
        tilted = angle is not None and not is_upright(angle)
        color = ORANGE if tilted or dry else SKY
        x1, y1, x2, y2 = map(int, box)
        # Corners instead of a full box, so the plant stays easy to see.
        # Earth under the colour keeps them clear on any background.
        arm = max(12, min(x2 - x1, y2 - y1) // 4)
        corners = [np.array([(x, y + dy), (x, y), (x + dx, y)])
                   for x, dx in ((x1, arm), (x2, -arm)) for y, dy in ((y1, arm), (y2, -arm))]
        cv2.polylines(frame, corners, False, EARTH, 8, cv2.LINE_AA)
        cv2.polylines(frame, corners, False, color, 4, cv2.LINE_AA)
        if angle is not None:
            points = np.array([(int(x), int(y)) for x, y in keypoints if (x, y) != (0, 0)])
            cv2.polylines(frame, [points], False, EARTH, 7, cv2.LINE_AA)
            cv2.polylines(frame, [points], False, color, 3, cv2.LINE_AA)
            for x, y in points.tolist():
                cv2.circle(frame, (x, y), 7, EARTH, -1, cv2.LINE_AA)
                cv2.circle(frame, (x, y), 4, color, -1, cv2.LINE_AA)
        words = [crop[0].capitalize()] if crop else []
        if angle is not None:
            words.append(f"{abs(angle - 90):.0f} deg")
        if dry:
            words.append("dry")
        if words:
            text = " ".join(words)
            (width, height), _ = cv2.getTextSize(text, FONT, 0.8, 2)
            left = max(0, min(x1 - 4, frame.shape[1] - width - 20))
            bottom = max(height + 20, y1 - 8)
            cv2.rectangle(frame, (left, bottom - height - 20), (left + width + 20, bottom), color, -1)
            cv2.putText(frame, text, (left + 10, bottom - 10), FONT, 0.8, EARTH, 2, cv2.LINE_AA)

    def stream(self, watching=False):
        """The live picture. watching=True is the lighter one for phones."""
        if watching:
            with self.new_jpeg:
                self.watchers += 1
        try:
            while True:
                with self.new_jpeg:
                    self.new_jpeg.wait(timeout=5)
                    jpeg = (watching and self.watch_jpeg) or self.jpeg
                if jpeg:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
                if watching:
                    time.sleep(WATCH_SECONDS)
        finally:
            if watching:
                with self.new_jpeg:
                    self.watchers -= 1
