"""Read the camera, find saplings, follow each one, and report it to the drive."""

import math
import os
import threading
import time

import cv2
import numpy as np

from stem import is_upright, stem_angle

CONFIDENCE = 0.5  # Needed for a sighting to count
# Weaker sightings still help follow a plant. Without them, a plant whose
# confidence flickers around 0.5 is lost and then counted twice.
FOLLOW_CONFIDENCE = 0.1
IOU = 0.45
REJOIN_SECONDS = 0.5
RETRY_SECONDS = 2

GREEN, RED, GREY, BROWN = (61, 122, 31), (31, 50, 200), (120, 120, 120), (0, 84, 138)  # BGR


class RealSenseColor:
    """The colour picture of an Intel RealSense, used like cv2.VideoCapture.

    Windows lists a RealSense as several cameras, and a camera number can open
    its depth or infrared picture instead.
    """

    def __init__(self):
        try:
            import pyrealsense2 as rs
        except ImportError:
            raise RuntimeError("Run pip install pyrealsense2 to use a RealSense camera.") from None
        self.pipeline = rs.pipeline()
        config = rs.config()
        config.enable_stream(rs.stream.color, 1280, 720, rs.format.bgr8, 30)
        try:
            self.pipeline.start(config)
        except RuntimeError as error:
            raise RuntimeError(f"The RealSense did not open ({error}). Use its USB 3 cable in a "
                               "USB 3 port, and close other apps that use the camera.") from None

    def read(self):
        ok, frames = self.pipeline.try_wait_for_frames(5000)
        color = frames.get_color_frame() if ok else None
        # Copied, because the camera reuses its own memory for later pictures.
        return (True, np.array(color.get_data())) if color else (False, None)

    def release(self):
        self.pipeline.stop()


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

    def resolve(self, boxes, now):
        """boxes: {tracker id: box} for one frame. Returns {tracker id: plant id}."""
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


class Camera:
    def __init__(self, source, model_path, drive):
        self.is_file = os.path.isfile(source)
        self.source = int(source) if source.isdigit() else source
        self.model_path = model_path
        self.drive = drive
        self.model = None
        self.tracked_run = None
        self.rejoiner = Rejoiner()
        self.status = "starting"  # starting, ready, live or error
        self.message = "Loading the detection model"
        self.jpeg = None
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
        if self.source == "realsense":
            try:
                capture = RealSenseColor()
            except RuntimeError as error:
                self._set("error", str(error))
                return
        else:
            capture = cv2.VideoCapture(self.source)
        if self.source != "realsense" and not capture.isOpened():
            self._set("error", f"Camera {self.source} did not open. Check the cable, "
                               "and close other apps that use the camera.")
            return
        frames = LatestFrame(capture)
        try:
            while (frame := frames.read()) is not None:
                self.process(frame, time.monotonic())
                self._set("live")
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
        result = self.model.track(frame, persist=True, tracker="bytetrack.yaml",
                                  conf=FOLLOW_CONFIDENCE, iou=IOU,
                                  agnostic_nms=True,  # One plant can't be healthy and dry at once
                                  verbose=False)[0]
        height, width = frame.shape[:2]
        # The demo simulates its own plants, so real sightings must stay out of it.
        recording = self.drive.source != "demo"
        if result.boxes.id is not None:
            ids, boxes = result.boxes.id.int().tolist(), result.boxes.xyxy.tolist()
            plant_ids = self.rejoiner.resolve(dict(zip(ids, boxes)), now)
            knows_dry = "dry" in result.names.values()  # best1.pt only knows "sapling"
            for track_id, box, confidence, keypoints, kind in zip(
                    ids, boxes, result.boxes.conf.tolist(), result.keypoints.xy.tolist(),
                    result.boxes.cls.tolist()):
                if confidence < CONFIDENCE:
                    continue
                # A plant cut off by the side of the picture gives a wrong angle.
                cut_off = box[0] <= 2 or box[2] >= width - 2
                angle = None if cut_off else stem_angle(keypoints, box)
                dry = result.names[int(kind)] == "dry" if knows_dry else None
                side = "left" if (box[0] + box[2]) / 2 < width / 2 else "right"
                if recording and not cut_off:
                    self.drive.observe(plant_ids[track_id], side, angle, confidence, now, dry)
                self._draw(frame, box, keypoints, angle, dry)
        if recording:
            self.drive.settle(now)
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            with self.new_jpeg:
                self.jpeg = jpeg.tobytes()
                self.new_jpeg.notify_all()

    @staticmethod
    def _draw(frame, box, keypoints, angle, dry):
        tilted = angle is not None and not is_upright(angle)
        color = RED if tilted else BROWN if dry else GREY if angle is None else GREEN
        x1, y1, x2, y2 = map(int, box)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3)
        if angle is not None:
            points = [(int(x), int(y)) for x, y in keypoints if (x, y) != (0, 0)]
            for a, b in zip(points, points[1:]):
                cv2.line(frame, a, b, (255, 255, 255), 3)
        words = [f"{abs(angle - 90):.0f} deg"] if angle is not None else []
        if dry:
            words.append("dry")
        cv2.putText(frame, " ".join(words), (x1, max(22, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)

    def stream(self):
        while True:
            with self.new_jpeg:
                self.new_jpeg.wait(timeout=5)
                jpeg = self.jpeg
            if jpeg:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
