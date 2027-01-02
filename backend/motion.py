"""Measure how the camera itself moved between two pictures, from the whole scene.

Plants in a row look alike, so after a quick swing the tracker can take one plant for
its neighbour. The scene behind them shows how far the camera really moved.
"""

import cv2
import numpy as np

SIZE = (160, 90)
REACH = (80, 25)  # The biggest movement looked for, in pixels of the small picture
OVERLAP = 0.4  # Two pictures must share this much to be compared
SURE = 0.5  # A worse match than this says nothing about the movement
# Plants are closer than the scene behind them, so they move faster in the picture.
PLANT_SPEED = 1.3


class Motion:
    """Also stands in for the tracker's own camera correction, which fails on blur."""

    def __init__(self):
        self.before = None
        self.reset_params()

    def reset_params(self):  # The tracker calls this when a new drive starts
        self.total = np.zeros(2)

    def update(self, frame):
        """Returns how many pixels the scene moved to the right, or None if unclear."""
        now, before = self._prepare(frame), self.before
        self.before = now
        if before is None:
            return 0.0
        moved = self._shift(before, now)
        if moved is None:
            return None
        moved = np.array(moved) * frame.shape[1] / SIZE[0]
        self.total += moved
        return float(moved[0])

    def apply(self, frame, detections=None):
        """The movement since the tracker last asked, as the matrix it expects."""
        move = np.eye(2, 3)
        move[:, 2] = self.total * (PLANT_SPEED, 1)
        self.total = np.zeros(2)
        return move

    @staticmethod
    def _prepare(frame):
        small = cv2.cvtColor(cv2.resize(frame, SIZE, interpolation=cv2.INTER_AREA),
                             cv2.COLOR_BGR2GRAY).astype(np.float32)
        # Keep only medium detail, so light and motion blur matter less.
        detail = cv2.GaussianBlur(small, (0, 0), 1.5) - cv2.GaussianBlur(small, (0, 0), 8)
        width, height = SIZE
        padded, mask = np.zeros((2, 2 * height, 2 * width), np.float32)
        padded[:height, :width] = detail
        mask[:height, :width] = 1
        return [np.fft.rfft2(x) for x in (padded, padded ** 2, mask)]

    @staticmethod
    def _shift(before, now):
        """Slide one picture over the other, and find where the shared part fits best."""
        width, height = SIZE
        (a, a2, mask), (b, b2, _) = before, now

        def slide(x, y):
            return np.fft.irfft2(x.conj() * y, (2 * height, 2 * width))
        fit = slide(a, b) / np.sqrt(np.maximum(slide(a2, mask) * slide(mask, b2), 1))
        fit[slide(mask, mask) < OVERLAP * width * height] = -1
        right, down = (np.r_[0:reach + 1, -reach:0] for reach in REACH)
        fit = fit[np.ix_(down, right)]
        y, x = np.unravel_index(fit.argmax(), fit.shape)
        return (right[x], down[y]) if fit[y, x] >= SURE else None
