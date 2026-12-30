"""Place each plant along the row using only the camera, to find missed spots.

As the buggy moves, plants in view together show how far apart they are. Joining
those views gives every plant one position along the row, in picture pixels.
"""

import statistics

# Positions settle quickly, and later views would only add drift.
SETTLE_VIEWS = 30
# Hand-planted rows are uneven, so a gap must be this many times the usual one.
MISSED_FROM = 1.7


class RowMap:
    def __init__(self):
        self.stretches = []  # each one: {plant: [position, views, width]}
        self.travel = []  # camera movement along each stretch, to know which end came first
        self.offset = None
        self.alias = {}

    def locate(self, seen):
        """seen: {tracker id: (x, width)} for one frame. Returns {tracker id: plant id}.

        A tracker id that appears where a known plant stands is that plant again.
        """
        if not seen:
            return {}
        ids = {i: self.alias[i] for i in seen if i in self.alias}
        stretch = self.stretches[-1] if self.stretches else {}
        shifts = [stretch[p][0] - seen[i][0] for i, p in ids.items() if p in stretch]
        if shifts:
            offset = statistics.median(shifts)
            self.travel[-1] += offset - self.offset
        else:
            # Nothing links this view to the last one, so the distance is unknown.
            offset, stretch = 0.0, {}
            self.stretches.append(stretch)
            self.travel.append(0.0)
        self.offset = offset

        for i, (x, width) in seen.items():
            here = x + offset
            if i not in ids:
                near = [(abs(here - position), plant)
                        for plant, (position, _, other) in stretch.items()
                        if plant not in ids.values() and abs(here - position) < max(width, other) / 2]
                ids[i] = self.alias[i] = min(near)[1] if near else i
            position, views, _ = stretch.get(ids[i], (here, 0, width))
            if views < SETTLE_VIEWS:
                position = (position * views + here) / (views + 1)
            stretch[ids[i]] = [position, views + 1, width]
        return ids

    def order(self, plants):
        """The given plants in the order passed, with how many spots were missed
        before each one: [(plant, missed)]."""
        lines = []
        for stretch, travel in zip(self.stretches, self.travel):
            line = sorted((stretch[p][0], p) for p in stretch if p in plants)
            lines.append(line[::-1] if travel < 0 else line)
        gaps = sorted(abs(b[0] - a[0]) for line in lines for a, b in zip(line, line[1:]))
        # One gap alone can't show what is usual. The smaller half can, because
        # missed spots only make gaps bigger.
        usual = statistics.median(gaps[:(len(gaps) + 1) // 2]) if len(gaps) > 1 else None
        result = []
        for line in lines:
            for n, (position, plant) in enumerate(line):
                missed = 0
                if n and usual:
                    missed = int(abs(position - line[n - 1][0]) / usual + 2 - MISSED_FROM) - 1
                result.append((plant, max(0, missed)))
        return result
