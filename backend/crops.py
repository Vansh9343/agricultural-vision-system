"""Tell which crop a plant is, from its picture. Knows only tomato, brinjal and chilli."""

import os

import cv2

MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "models", "crops.pt")
SIZE = 160


def cut_out(frame, box, size=SIZE):
    """A square picture around the box, made the same way as for training."""
    x1, y1, x2, y2 = box
    half, x, y = max(x2 - x1, y2 - y1) / 2, (x1 + x2) / 2, (y1 + y2) / 2
    square = frame[max(0, int(y - half)):int(y + half), max(0, int(x - half)):int(x + half)]
    return cv2.resize(square, (size, size), interpolation=cv2.INTER_AREA)


class CropNamer:
    def __init__(self, path=MODEL_PATH):
        from ultralytics import YOLO
        self.model = YOLO(path)

    def name(self, frame, boxes):
        """Returns [(crop name, confidence)], one for each box."""
        if not boxes:
            return []
        results = self.model.predict([cut_out(frame, box) for box in boxes],
                                     imgsz=SIZE, verbose=False)
        return [(r.names[r.probs.top1], float(r.probs.top1conf)) for r in results]
