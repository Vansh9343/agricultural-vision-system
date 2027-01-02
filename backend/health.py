"""Tell a dry, drooping plant from a healthy one, from its picture."""

import os

from crops import cut_out

MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "models", "dry.pt")
SIZE = 224
# Share of certainty needed to call one sighting dry. Set from your own healthy plants,
# because a healthy plant marked dry is worse in a demo than a dry one missed.
DRY_FROM = 0.5


class HealthChecker:
    def __init__(self, path=MODEL_PATH):
        from ultralytics import YOLO
        self.model = YOLO(path)
        self.dry = next(i for i, name in self.model.names.items() if name == "dry")

    def dryness(self, frame, boxes):
        """Returns how likely each boxed plant is to be dry, from 0 to 1."""
        if not boxes:
            return []
        results = self.model.predict([cut_out(frame, box, SIZE) for box in boxes],
                                     imgsz=SIZE, verbose=False)
        return [float(r.probs.data[self.dry]) for r in results]
