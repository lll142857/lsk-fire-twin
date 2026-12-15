"""Release persistent contact stalls and permit checked outward fire departures."""

from dataclasses import dataclass

import numpy as np
import shapely as sh
from scipy.spatial import cKDTree


@dataclass
class RecoveryMove:
    target: np.ndarray
    started: float
    best: float
    progress_at: float
    outward_fire: bool


class DeadlockRecovery:
    def __init__(self, recovery, doors, radius):
        self.recovery = recovery
        self.panels = sh.STRtree(doors.shape)
        self.diameter = 2 * radius
        angle = np.arange(48) * np.pi / 24
        directions = np.column_stack((np.cos(angle), np.sin(angle)))
        self.offsets = (np.array([0.18, 0.30, 0.46, 0.62])[:, None, None] * directions).reshape(
            -1, 2
        )
        self.moves = {}
        self.retry = {}
        self.events = []

    def safe_legs(self, pos, candidates, neighbors, guard, opened, reservations, *, outward=False):
        vectors = candidates - pos
        legs = sh.linestrings(
            np.stack([np.broadcast_to(pos, candidates.shape), candidates], axis=1)
        )
        clear = sh.covers(self.recovery.centre_space, legs) & guard.allows([pos], candidates)
        if not sh.covers(self.recovery.centre_space, sh.Point(pos)):
            start = sh.Point(pos)
            clear = guard.allows([pos], candidates)
            clear &= [self.recovery.checked_entry(leg, start) for leg in legs]
        if outward:
            normal = pos - np.clip(pos, guard.fire_lower, guard.fire_upper)
            clear &= vectors @ normal > 0.02 * np.linalg.norm(vectors, axis=1)
            clear &= guard.fire_distance(candidates) > guard.fire_clearance + 0.05
        if len(neighbors):
            delta = neighbors - pos
            initial = np.linalg.norm(delta, axis=1)
            contact = initial < self.diameter + 0.012
            if contact.any():
                clear &= np.all(vectors @ delta[contact].T <= 1e-8, axis=1)
            nearby = sh.points(neighbors)
            distance = sh.distance(legs[:, None], nearby[None, :])
            clear &= np.all(distance >= np.minimum(initial, self.diameter) - 1e-6, axis=1)
        for i in np.flatnonzero(clear):
            if np.any(~opened[self.panels.query(legs[i], predicate="intersects")]) or (
                reservations and np.any(sh.distance(legs[i], reservations) < self.diameter - 0.002)
            ):
                clear[i] = False
        return clear, legs

    def update(self, now, ids, pos, history, paths, targets, excluded, guard, opened, *, queued=()):
        index = {int(id_): i for i, id_ in enumerate(ids)}
        tree = cKDTree(pos)
        reservations = []

        def neighbors(i):
            return pos[[j for j in tree.query_ball_point(pos[i], 1.7) if j != i]]

        for person, move in list(self.moves.items()):
            i = index.get(person)
            if (
                i is not None
                and person not in excluded
                and (move.outward_fire or person not in queued)
            ):
                distance = np.linalg.norm(move.target - pos[i])
                if distance < move.best - 0.025:
                    move.best, move.progress_at = distance, now
                if distance > 0.045 and now - move.progress_at < 1.5 and now - move.started < 3.0:
                    clear, legs = self.safe_legs(
                        pos[i],
                        move.target[None, :],
                        neighbors(i),
                        guard,
                        opened,
                        reservations,
                        outward=move.outward_fire,
                    )
                    if clear[0]:
                        reservations.append(legs[0])
                        continue
            self.moves.pop(person)
            self.retry[person] = now + 1.5

        recent_span = np.max(np.linalg.norm(history - pos, axis=2), axis=0)
        fire_distance = guard.fire_distance(pos)
        for i in np.flatnonzero(recent_span < 0.37):
            person = int(ids[i])
            if person in excluded or person in self.moves or now < self.retry.get(person, 0.0):
                continue
            outward = guard.fire_clearance > 0 and fire_distance[i] <= guard.fire_clearance + 0.012
            if person in queued and not outward:
                continue
            path = paths.get(person)
            if path is None and not outward:
                continue
            others = neighbors(i)
            contact = np.any(np.linalg.norm(others - pos[i], axis=1) <= self.diameter + 0.02)
            if not (
                outward
                or contact
                or (
                    recent_span[i] > 0.10
                    and self.recovery.wall.distance(sh.Point(pos[i])) < self.diameter
                )
            ):
                continue
            self.retry[person] = now + 1.5
            candidates = pos[i] + self.offsets
            clear, legs = self.safe_legs(
                pos[i], candidates, others, guard, opened, reservations, outward=outward
            )
            if not np.any(clear):
                continue
            reference = targets[i]
            if path is not None:
                forward = path[np.linalg.norm(path - pos[i], axis=1) > 0.70]
                if len(forward):
                    reference = forward[0]
            options = np.flatnonzero(clear)
            chosen = options[np.argmin(np.linalg.norm(candidates[options] - reference, axis=1))]
            endpoint = candidates[chosen]
            self.moves[person] = RecoveryMove(
                endpoint, now, np.linalg.norm(endpoint - pos[i]), now, outward
            )
            reservations.append(legs[chosen])
            self.events.append(
                dict(
                    time_s=now,
                    person_id=person,
                    position=pos[i].tolist(),
                    target=endpoint.tolist(),
                    reason="outward_fire_clearance" if outward else "persistent_contact_stall",
                )
            )
