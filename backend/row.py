"""Place each plant along the row using only the camera, to find missed spots.

As the buggy moves, plants in view together show how far apart they are. Joining
those views gives every plant one position along the row, in picture pixels.
"""

import math
import statistics
from collections import Counter
from itertools import combinations

# Positions settle quickly, and later views would only add drift.
SETTLE_VIEWS = 30
# Hand-planted rows are uneven, so a gap must be this many times the usual one.
MISSED_FROM = 1.7
# After this many frames without plants, the camera may have moved too far to
# trust that a plant in the same place is the same one.
BLIND_FRAMES = 5
# How far off a position can be after moving without a plant to measure from, as a
# share of the distance moved. The real distance can be much longer than it looked,
# because plants close to the camera move faster in the picture.
DOUBT = 0.5
LONGER = 1.5
SAME_PLACE = 40  # Spread in pixels of a plant's position between two pictures
FOLLOWED = 1.5  # How much the tracker's word counts, when the camera hardly moved
LOST = 300  # Doubt in pixels for each picture where the movement was unclear
# When the camera comes back to plants it has already counted, this many sightings
# are needed to recognise them. Until PENDING_VIEWS, they stay off the map.
RECALL_VIEWS = 5
PENDING_VIEWS = 25
RECALL_SCORE = 1.3
CROPS = 3
TURNED = 50  # Movement needed before the row is listed from the other end


class RowMap:
    def __init__(self):
        self.stretches = []  # each one: {plant: [position, views, width]}
        self.travel = []  # camera movement along each stretch, to know which end came first
        self.together = Counter()  # pairs of plants -> pictures with both in them
        self.offset = None
        self.current = None  # which stretch the camera is in
        self.blind = 0  # frames since plants were last seen
        self.alias = {}
        self.extra = 0  # plants named here and not by the tracker
        self.named = set()
        self.votes = {}  # plant -> {crop: votes}
        self.doubt = 0.0  # grows with every movement
        self.left = []  # the doubt and offset when each stretch was last in view
        self.apart = []  # for each stretch, how far its plants can be from where they
        # seem to be, compared with each older stretch: (lowest, highest)
        self.seen_offset = None  # the offset when plants were last in view
        self.step = 0.0  # the latest movement
        self.moved = 0.0  # movement of the scene since then
        self.scene, self.near = 300.0, 400.0  # total movement of the scene, and of plants
        self.same = {}  # plant counted by mistake -> the plant it really is

    def locate(self, seen, moved=None, crops=None):
        """seen: {tracker id: (x, width)} for one frame. Returns {tracker id: plant id}.

        A tracker id that appears where a known plant stands is that plant again.
        moved is how far the scene shifted since the last frame, if known, and crops
        is {tracker id: (crop name, confidence)}.
        """
        if moved is None:
            self.doubt += LOST
            if self.offset is not None and crops is not None:
                self.offset -= self.step  # The camera most likely kept moving as it was
        elif self.offset is not None:
            step = moved * min(3, max(1, self.near / self.scene))
            self.offset -= step
            self.step = step
            self.moved += moved
            self.doubt += abs(step) * DOUBT
        if not seen:
            self.blind += 1
            return {}
        if crops:
            return self._locate_by_crop(seen, moved, crops)
        ids = {i: self.alias[i] for i in seen if i in self.alias}
        if not ids and self.stretches and (
                self.blind <= BLIND_FRAMES if moved is None
                else self.doubt - self.left[self.current][0] < min(w for _, w in seen.values()) / 2):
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
                self.travel[home] += offset - self.seen_offset
                if abs(self.moved) > 5:
                    self.scene += abs(self.moved)
                    self.near += (self.seen_offset - offset) * (1 if self.moved > 0 else -1)
            for n in reversed(linked):
                if n != home:
                    self._join(home, n, {p: seen[i][0] + offset for i, p in ids.items()})
                    home -= n < home
            self.current = home
            ids = {i: self.same.get(p, p) for i, p in ids.items()}
        else:
            # Nothing links this view to the last one, so the distance is unknown.
            offset, stretch = self._begin()
        self.offset = self.seen_offset = offset
        self.moved = 0.0
        self.left[self.current] = self.doubt, offset

        self._part(seen, ids, offset)
        for i, (x, width) in seen.items():
            here = x + offset
            if i not in ids:
                near = [(abs(here - position), plant)
                        for plant, (position, _, other) in stretch.items()
                        if plant not in ids.values() and abs(here - position) < max(width, other) / 2]
                ids[i] = self.alias[i] = min(near)[1] if near else self._name(i)
            self._note(stretch, ids[i], here, width)
        self.together.update(frozenset(pair) for pair in combinations(ids.values(), 2))
        return ids

    def _begin(self):
        """Start a new stretch of plants."""
        offset, stretch = self.offset or 0.0, {}
        self.apart.append({id(s): self._range(*left)
                           for s, left in zip(self.stretches, self.left)})
        self.left.append((self.doubt, offset))
        self.stretches.append(stretch)
        self.travel.append(0.0)
        self.current = len(self.stretches) - 1
        return offset, stretch

    @staticmethod
    def _note(stretch, plant, here, width):
        position, views, _ = stretch.get(plant, (here, 0, width))
        if views < SETTLE_VIEWS:
            position = (position * views + here) / (views + 1)
        stretch[plant] = [position, views + 1, width]

    def _name(self, i):
        """A name for a new plant: its tracker id, unless another plant has that name."""
        if i in self.named:
            self.extra += 1  # Tracker ids are above zero, so names below it are free.
            return -self.extra
        self.named.add(i)
        return i

    def _locate_by_crop(self, seen, moved, crops):
        """Like locate, but decides on the whole picture at once. A tracker follows each
        plant alone, so with few pictures a second it takes a plant for its neighbour."""
        unsure = SAME_PLACE + (self.doubt - self.left[self.current][0] if self.stretches else 0)
        trust = 0 if moved is None else FOLLOWED * math.exp(-abs(moved) / 80)
        ids, offset = {}, self.offset or 0.0
        widest = max(width for _, width in seen.values())
        if self.stretches and (not self.blind or unsure < widest):
            ids, offset = self._match(seen, crops, unsure, trust)
        if not ids and (not self.stretches or unsure > widest / 2):
            offset, stretch = self._begin()
        else:
            stretch = self.stretches[self.current]
            self.travel[self.current] += offset - self.seen_offset
            if ids and abs(self.moved) > 5 and trust:
                self.scene += abs(self.moved)
                self.near += (self.seen_offset - offset) * (1 if self.moved > 0 else -1)
        self.offset = self.seen_offset = offset
        self.moved, self.blind = 0.0, 0
        self.left[self.current] = self.doubt, offset
        for i, (x, width) in seen.items():
            self.alias[i] = ids[i] if i in ids else self._name(i)
            self._note(stretch, self.alias[i], x + offset, width)
            if crops.get(i):
                name, sure = crops[i]
                votes = self.votes.setdefault(self.alias[i], {})
                votes[name] = votes.get(name, 0) + sure
        self.together.update(
            frozenset(pair) for pair in combinations([self.alias[i] for i in seen], 2))
        self._recall()
        self._drop_twins()
        return {i: self.alias[i] for i in seen}

    def _match(self, seen, crops, unsure, trust):
        """Find the camera position that explains this picture best, from the crops, the
        distances and the order of the plants. Returns ({tracker id: plant}, offset)."""
        stretch = self.stretches[self.current]
        plants = sorted(stretch, key=lambda p: stretch[p][0])
        boxes = sorted(seen, key=lambda i: seen[i][0])
        fit = {(i, p): 1 + self._looks_like(crops.get(i), p)
               + (trust if self.alias.get(i) == p
                  or abs(seen[i][0] + self.offset - stretch[p][0]) < seen[i][1] / 4 else 0)
               for i in boxes for p in plants}
        best = -math.inf, {}, self.offset
        for offset in {stretch[p][0] - seen[i][0] for i in boxes for p in plants}:
            # Best way to pair boxes with plants from left to right: score, then pairs.
            line = [(0.0, ())] * (len(plants) + 1)
            for i in boxes:
                x, width = seen[i]
                row = [line[0]]
                for n, p in enumerate(plants):
                    choice = max(row[n], line[n + 1], key=lambda c: c[0])
                    off = abs(x + offset - stretch[p][0]) / (max(width, stretch[p][2]) / 2)
                    if off < 1:
                        score, pairs = line[n]
                        pair = score + fit[i, p] - off ** 2, (*pairs, (i, p))
                        choice = max(choice, pair, key=lambda c: c[0])
                    row.append(choice)
                line = row
            score, pairs = line[-1]
            if pairs:
                score -= ((offset - self.offset) / unsure) ** 2 / 2
                best = max(best, (score, dict(pairs), offset), key=lambda b: b[0])
        score, ids, offset = best
        if score <= 0:
            return {}, self.offset
        return ids, statistics.median(stretch[p][0] - seen[i][0] for i, p in ids.items())

    def _looks_like(self, crop, plant):
        """Above zero when one look at a plant agrees with what was seen of it before."""
        votes = self.votes.get(plant)
        if not crop or not votes:
            return 0.0
        name, sure = crop
        share = (votes.get(name, 0) + 1 / CROPS) / (sum(votes.values()) + 1)
        return math.log(CROPS * (sure * share + (1 - sure) * (1 - share) / (CROPS - 1)))

    def _drop_twins(self):
        """One plant can get two names after a jump. They are never seen together."""
        stretch = self.stretches[self.current]
        line = sorted(stretch, key=lambda p: stretch[p][0])
        for one, other in zip(line, line[1:]):
            a, b = stretch[one], stretch[other]
            few, many = sorted((a[1], b[1]))
            brief = few < RECALL_VIEWS  # So its place is less exact
            # Half a plant at the edge of the picture often gets the wrong crop.
            glimpse = few < 2 * RECALL_VIEWS and few * 3 < many
            if (max(a[1], b[1]) >= RECALL_VIEWS
                    and b[0] - a[0] < max(a[2], b[2]) / (2 if brief else 2.5)
                    and (glimpse or self._alike(one, other) > 0)
                    # A mix-up can make it look as if they were, for a few pictures.
                    and self.together[frozenset((one, other))] * 4 <= few):
                real, twin = (one, other) if a[1] >= b[1] else (other, one)
                self._is_same(twin, real)
                del stretch[twin]
                return

    def _part(self, seen, ids, offset):
        """Two boxes in one picture are never the same plant. Move one of them to the
        plant beside it, or make it new, whichever fits the distances best."""
        stretch = self.stretches[self.current]

        def spare(i, free):
            x, width = seen[i]
            return min(((abs(x + offset - stretch[p][0]), p) for p in free
                        if abs(x + offset - stretch[p][0]) < max(width, stretch[p][2]) / 2),
                       default=(width, None), key=lambda fit: fit[0])
        for one, other in combinations(list(ids), 2):
            if ids.get(one) is None or ids.get(one) != ids.get(other) or ids[one] not in stretch:
                continue
            free = stretch.keys() - set(ids.values())
            at = stretch[ids[one]][0]
            _, i, plant = min(((abs(seen[stays][0] + offset - at) + spare(goes, free)[0], goes,
                               spare(goes, free)[1])
                              for stays, goes in ((one, other), (other, one))), key=lambda fit: fit[0])
            ids[i] = self.alias[i] = self._name(i) if plant is None else plant

    def _alike(self, one, other):
        """Above zero when two plants look like the same crop, below when they don't."""
        a, b = self.votes.get(one), self.votes.get(other)
        if not a or not b:
            return 0.0
        same = sum(a[crop] * b.get(crop, 0) for crop in a) / sum(a.values()) / sum(b.values())
        return math.log(max(same, 0.1) * CROPS)

    def _range(self, doubt, offset):
        """How far the plants in view now can really be from where they seem to be,
        compared with plants last seen at this doubt and offset."""
        path, net = self.doubt - doubt, self.offset - offset
        longer = (LONGER - DOUBT) * net
        return min(0, longer) - path, max(0, longer) + path

    def _unsure(self, one, other):
        """The range by which plants of one stretch can be off, seen from the other."""
        low, high = self.apart[one].get(id(self.stretches[other]), (None, None))
        if low is None:
            low, high = self.apart[other].get(id(self.stretches[one]), (None, None))
            if low is not None:
                low, high = -high, -low
        return low, high

    def _recall(self):
        """Recognise plants the camera has come back to, by their crops and distances."""
        here = self.stretches[self.current]
        ready = {p: v for p, v in here.items() if v[1] >= RECALL_VIEWS}
        if len(ready) < 2:
            return False
        for n, there in enumerate(self.stretches):
            low, high = self._unsure(self.current, n)
            if n == self.current or low is None:
                continue
            spare = max(v[2] for v in ready.values()) / 2
            low, high = low - spare, high + spare
            old = {p: v for p, v in there.items() if v[1] >= RECALL_VIEWS}
            fits = []
            for shift in {b[0] - a[0] for a in ready.values() for b in old.values()}:
                if low <= shift <= high:
                    pairs, score = self._fit(ready, old, shift)
                    fits.append((score - (shift / (high if shift > 0 else low)) ** 2 / 2, shift, pairs))
            if not fits:
                continue
            score, shift, pairs = max(fits, key=lambda fit: fit[0])
            # A different answer that is nearly as good means it's too early to tell.
            rival = max((f[0] for f in fits if set(f[2].items()) - set(pairs.items())
                         and any(pairs.get(a) != b for a, b in f[2].items())), default=-math.inf)
            if len(pairs) >= 2 and score >= RECALL_SCORE and score - rival >= 0.5:
                self._merge(n, self.current, shift, pairs)
                return True
        return False

    def _fit(self, new, old, shift):
        pairs, score = {}, 0.0
        for distance, a, b in sorted((abs(x[0] + shift - y[0]), a, b) for a, x in new.items()
                                     for b, y in old.items()):
            if distance < max(new[a][2], old[b][2]) / 2 and a not in pairs and b not in pairs.values():
                pairs[a] = b
                score += self._alike(a, b)
        # A plant with no partner, in a place the camera saw both times, speaks against it.
        for line, other, move, paired in ((new, old, shift, pairs), (old, new, -shift, pairs.values())):
            places = [v[0] for v in other.values()]
            score -= sum(min(places) < v[0] + move < max(places)
                         for p, v in line.items() if p not in paired)
        return pairs, score

    def _merge(self, home, other, shift, pairs):
        """The plants of the other stretch turned out to be plants of this one."""
        stretch, moved = self.stretches[home], self.stretches[other]
        for plant, (position, views, width) in moved.items():
            # A plant seen too briefly to be compared is known by its place alone.
            near = [(abs(position + shift - at), p) for p, (at, _, other_width) in stretch.items()
                    if p not in moved and p not in pairs.values()
                    and abs(position + shift - at) < max(width, other_width) / 2]
            if plant in pairs or near:
                pairs.setdefault(plant, min(near)[1] if near else None)
                self._is_same(plant, pairs[plant])
            else:
                stretch[plant] = [position + shift, views, width]
        for doubts in self.apart:
            if id(moved) in doubts:
                doubts.setdefault(id(stretch), doubts.pop(id(moved)))
        self.offset += shift
        self.seen_offset = self.offset
        self.left[home] = self.doubt, self.offset
        for values in (self.stretches, self.travel, self.left, self.apart):
            values.pop(other)
        self.current = home - (other < home)

    def _is_same(self, plant, real):
        """Forget a plant that was counted twice, and keep what was seen of it."""
        self.same = {p: real if r == plant else r for p, r in self.same.items()} | {plant: real}
        together, self.together = self.together, Counter()
        for pair, times in together.items():
            self.together[pair - {plant} | {real} if plant in pair else pair] += times
        self.alias = {i: real if p == plant else p for i, p in self.alias.items()}
        for crop, votes in self.votes.pop(plant, {}).items():
            mine = self.votes.setdefault(real, {})
            mine[crop] = mine.get(crop, 0) + votes

    def pending(self):
        """Plants in view that may turn out to be ones counted before."""
        if self.current is None or len(self.stretches) < 2:
            return set()
        here = self.stretches[self.current]
        if not here.keys() & self.votes.keys() or max(v[1] for v in here.values()) >= PENDING_VIEWS:
            return set()
        for n, there in enumerate(self.stretches):
            low, high = self._unsure(self.current, n)
            if n < self.current and low is not None and any(
                    low < b[0] - a[0] + max(a[2], b[2]) / 2 and b[0] - a[0] - max(a[2], b[2]) / 2 < high
                    for a in here.values() for b in there.values()):
                return set(here)
        return set()

    def _join(self, home, other, places):
        """Move the plants of another stretch into this one. places: {plant: position}
        for the plants in view, which show how far apart the two stretches are."""
        stretch, moved = self.stretches[home], self.stretches.pop(other)
        shift = statistics.median(places[p] - moved[p][0] for p in places if p in moved)
        travel = self.travel.pop(other)
        self.left.pop(other)
        self.apart.pop(other)
        # Distances to the plants taken in are now as sure as those to the rest.
        for doubts in self.apart:
            if id(moved) in doubts:
                doubts.setdefault(id(stretch), doubts.pop(id(moved)))
        self.travel[home - (other < home)] += travel
        for plant, (position, views, width) in moved.items():
            if plant in stretch:
                continue
            position += shift
            # A plant followed under two names, once in each stretch.
            twin = min((abs(position - at), p) for p, (at, _, _) in stretch.items())[1]
            if twin not in moved and not {plant, twin} <= places.keys() and abs(position - stretch[twin][0]) < min(width, stretch[twin][2]) / 2:
                self._is_same(plant, twin)
            else:
                stretch[plant] = [position, views, width]

    def order(self, plants, sure=None):
        """The given plants in the order passed, with how many spots were missed
        before each one: [(plant, missed)]. Only plants in sure count for that."""
        sure = plants if sure is None else sure
        lines = []
        for stretch, travel in zip(self.stretches, self.travel):
            line = sorted((stretch[p][0], p) for p in stretch if p in plants)
            lines.append(line[::-1] if travel < -TURNED else line)
        steps = [(a, b) for line in lines for a, b in zip(line, line[1:]) if {a[1], b[1]} <= sure]
        gaps = sorted(abs(b[0] - a[0]) for a, b in steps)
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
                if n and usual and {plant, line[n - 1][1]} <= sure and frozenset((plant, line[n - 1][1])) in self.together:
                    missed = int(abs(position - line[n - 1][0]) / usual + 2 - MISSED_FROM) - 1
                result.append((plant, max(0, missed)))
        return result
