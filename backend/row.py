"""Place each plant along the row using only the camera, to find missed spots.

As the buggy moves, plants in view together show how far apart they are. Joining
those views gives every plant one position along the row, in picture pixels.
"""

import statistics
from itertools import combinations

# Positions settle quickly, and later views would only add drift.
SETTLE_VIEWS = 30
# Hand-planted rows are uneven, so a gap must be this many times the usual one.
MISSED_FROM = 1.7
# After this many frames without plants, the camera may have moved too far to
# trust that a plant in the same place is the same one.
BLIND_FRAMES = 5


class RowMap:
    def __init__(self):
        self.stretches = []  # each one: {plant: [position, views, width]}
        self.travel = []  # camera movement along each stretch, to know which end came first
        self.together = set()  # pairs of plants seen in one picture
        self.offset = None
        self.current = None  # which stretch the camera is in
        self.blind = 0  # frames since plants were last seen
        self.alias = {}
        self.same = {}  # plant counted by mistake -> the plant it really is

    def locate(self, seen):
        """seen: {tracker id: (x, width)} for one frame. Returns {tracker id: plant id}.

        A tracker id that appears where a known plant stands is that plant again.
        """
        if not seen:
            self.blind += 1
            return {}
        ids = {i: self.alias[i] for i in seen if i in self.alias}
        if not ids and self.stretches and self.blind <= BLIND_FRAMES:
            # The tracker renamed every plant at once, but the camera has hardly moved.
            stretch = self.stretches[self.current]
            for i, (x, width) in seen.items():
                near = [(abs(x + self.offset - position), plant)
                        for plant, (position, _, other) in stretch.items()
                        if plant not in ids.values()
                        and abs(x + self.offset - position) < max(width, other) / 2]
                if near:
                    ids[i] = self.alias[i] = min(near)[1]
        self.blind = 0
        known = set(ids.values())
        # Every stretch with a plant in this view is really one and the same stretch.
        # The camera may have gone back to an earlier one.
        linked = [n for n, plants in enumerate(self.stretches) if known & plants.keys()]
        if linked:
            home = self.current if self.current in linked else linked[0]
            stretch = self.stretches[home]
            offset = statistics.median(stretch[p][0] - seen[i][0]
                                       for i, p in ids.items() if p in stretch)
            if home == self.current:
                self.travel[home] += offset - self.offset
            for n in reversed(linked):
                if n != home:
                    self._join(home, n, {p: seen[i][0] + offset for i, p in ids.items()})
                    home -= n < home
            self.current = home
            ids = {i: self.same.get(p, p) for i, p in ids.items()}
        else:
            # Nothing links this view to the last one, so the distance is unknown.
            offset, stretch = 0.0, {}
            self.stretches.append(stretch)
            self.travel.append(0.0)
            self.current = len(self.stretches) - 1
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
        self.together.update(frozenset(pair) for pair in combinations(ids.values(), 2))
        return ids

    def _join(self, home, other, places):
        """Move the plants of another stretch into this one. places: {plant: position}
        for the plants in view, which show how far apart the two stretches are."""
        stretch, moved = self.stretches[home], self.stretches.pop(other)
        shift = statistics.median(places[p] - moved[p][0] for p in places if p in moved)
        travel = self.travel.pop(other)
        self.travel[home - (other < home)] += travel
        for plant, (position, views, width) in moved.items():
            if plant in stretch:
                continue
            position += shift
            # A plant followed under two names, once in each stretch.
            twin = min((abs(position - at), p) for p, (at, _, _) in stretch.items())[1]
            if twin not in moved and not {plant, twin} <= places.keys() and abs(position - stretch[twin][0]) < min(width, stretch[twin][2]) / 2:
                self.same[plant] = twin
                self.together |= {pair - {plant} | {twin} for pair in self.together if plant in pair}
                self.alias = {i: twin if p == plant else p for i, p in self.alias.items()}
            else:
                stretch[plant] = [position, views, width]

    def order(self, plants):
        """The given plants in the order passed, with how many spots were missed
        before each one: [(plant, missed)]."""
        lines = []
        for stretch, travel in zip(self.stretches, self.travel):
            line = sorted((stretch[p][0], p) for p in stretch if p in plants)
            lines.append(line[::-1] if travel < 0 else line)
        gaps = sorted(abs(b[0] - a[0]) for line in lines for a, b in zip(line, line[1:]))
        usual = None
        # Two gaps can't show which one is unusual. With more, the smaller half can,
        # because missed spots only make gaps bigger.
        if len(gaps) > 2:
            widths = [stretch[p][2] for stretch in self.stretches for p in stretch if p in plants]
            # Plants standing behind each other are closer than any row is planted.
            usual = max(statistics.median(gaps[:(len(gaps) + 1) // 2]), statistics.median(widths))
            regular = sum(usual / MISSED_FROM < gap < usual * MISSED_FROM for gap in gaps)
            if regular * 3 < len(gaps) * 2:
                usual = None  # These plants aren't standing in a row.
        result = []
        for line in lines:
            for n, (position, plant) in enumerate(line):
                missed = 0
                # Only trust a distance measured inside one picture. Pieced together
                # from several, it can be far off when the plants aren't in one row.
                if n and usual and frozenset((plant, line[n - 1][1])) in self.together:
                    missed = int(abs(position - line[n - 1][0]) / usual + 2 - MISSED_FROM) - 1
                result.append((plant, max(0, missed)))
        return result
