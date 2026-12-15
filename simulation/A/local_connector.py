"""Connect a pedestrian to the existing route around a nearby aisle corner."""

import numpy as np
import shapely as sh
from scipy.spatial import cKDTree


class LocalConnector:
    MAX_LENGTH_M = 1.8
    REACHED_M = 0.055

    def __init__(self, sight):
        self.sight = sight
        self.active = {}
        self.events = []

    def clear(self, legs, fields):
        a, b = legs[:-1], legs[1:]
        lines = sh.linestrings(np.stack([a, b], axis=1))
        if not np.all(sh.covers(self.sight, lines)):
            return False
        return bool(np.all(fields.guard.allows(a, b)))

    def stop(self, id_, t, reason, pos):
        if self.active.pop(id_, None) is not None:
            self.events.append(
                dict(
                    time_s=round(t, 3),
                    person_id=int(id_),
                    stage=reason,
                    position=np.asarray(pos, dtype=float).tolist(),
                )
            )

    def next(self, id_, t, pos, fields):
        steps = self.active.get(id_)
        if not steps:
            return None
        if np.linalg.norm(steps[-1] - pos) <= self.REACHED_M:
            self.stop(id_, t, "rejoined", pos)
            return None
        # A new smoke slice or actual local evasion can invalidate the first
        # leg. Skip the bend only if the whole direct connection now clears.
        if self.clear(np.array([pos, steps[-1]]), fields):
            return steps[-1]
        if len(steps) > 1 and self.clear(np.array([pos, *steps]), fields):
            return steps[0]
        self.stop(id_, t, "interrupted", pos)
        return None

    def start_via(self, id_, t, pos, approach, goal, fields):
        legs = np.asarray([pos, approach, goal], dtype=float)
        if np.linalg.norm(legs[1] - legs[0]) <= self.REACHED_M or not self.clear(legs, fields):
            return None
        self.active[id_] = list(legs[1:])
        self.events.append(
            dict(time_s=round(t, 3), person_id=int(id_), stage="started", path_xy=legs.tolist())
        )
        return legs[1]

    def start_direct(self, id_, t, pos, goal, fields):
        legs = np.asarray([pos, goal], dtype=float)
        if np.linalg.norm(goal - pos) <= self.REACHED_M or not self.clear(legs, fields):
            return None
        self.active[id_] = [legs[1]]
        self.events.append(
            dict(time_s=round(t, 3), person_id=int(id_), stage="started", path_xy=legs.tolist())
        )
        return legs[1]

    def start(self, id_, t, pos, candidates, fields, *, direct=False):
        pos = np.asarray(pos, dtype=float)
        for goal in candidates:
            goal = np.asarray(goal, dtype=float)
            # Graph rows/columns share the model's plan axes. Try the two
            # orders of travel while keeping the original forward waypoint.
            if (
                np.linalg.norm(goal - pos, ord=1) > self.MAX_LENGTH_M
                or np.linalg.norm(goal - pos) <= self.REACHED_M
            ):
                continue
            bends = (np.array([goal[0], pos[1]]), np.array([pos[0], goal[1]]))
            paths = [
                [pos, bend, goal]
                for bend in bends
                if min(np.linalg.norm(bend - pos), np.linalg.norm(goal - bend)) > 0.035
            ]
            if direct:
                paths.insert(0, [pos, goal])
            for legs in paths:
                legs = np.asarray(legs)
                if self.clear(legs, fields):
                    self.active[id_] = list(legs[1:])
                    self.events.append(
                        dict(
                            time_s=round(t, 3),
                            person_id=int(id_),
                            stage="started",
                            path_xy=legs.tolist(),
                        )
                    )
                    return legs[1]
        return None


class AisleGuidance:
    """Reserve a short, checked steering line for pedestrians stalled in aisles."""

    def __init__(self, sight, doors, radius):
        self.connector = LocalConnector(sight)
        self.door_panels = sh.STRtree(doors.shape)
        self.separation = 2 * radius - 0.002
        self.active = {}
        self.retry_after = {}
        self.events = []

    def clear(self, start, end, others, fields, reservations, opened):
        line = sh.LineString([start, end])
        if np.any(
            ~opened[self.door_panels.query(line, predicate="intersects")]
        ) or not self.connector.clear(np.array([start, end]), fields):
            return None
        direction = end - start
        ahead = (others - start) @ direction > 0.0
        if ahead.any() and np.any(sh.distance(line, sh.points(others[ahead])) < self.separation):
            return None
        if reservations and np.any(sh.distance(line, reservations) < self.separation):
            return None
        return line

    def update(self, t, ids, pos, history, paths, fields, excluded, opened):
        orders, reservations, active = {}, [], {}
        index = {int(person): i for i, person in enumerate(ids)}
        tree = cKDTree(pos)

        def neighbors(i):
            return pos[[j for j in tree.query_ball_point(pos[i], 1.65) if j != i]]

        for person, (waypoints, started) in self.active.items():
            i = index.get(person)
            if i is None or person in excluded:
                continue
            if np.linalg.norm(waypoints[0] - pos[i]) <= 0.045:
                waypoints.pop(0)
                started = t
            arrived = not waypoints
            line = (
                self.clear(pos[i], waypoints[0], neighbors(i), fields, reservations, opened)
                if not arrived and t - started < 2.5
                else None
            )
            if line is None:
                self.retry_after[person] = t + (0.8 if arrived else 1.8)
                self.events.append(
                    dict(
                        time_s=round(t, 3),
                        person_id=person,
                        stage="rejoined" if arrived else "released",
                    )
                )
                continue
            orders[person] = waypoints[0]
            reservations.append(line)
            active[person] = (waypoints, started)

        stalled = np.max(np.linalg.norm(history - pos, axis=2), axis=0) < 0.26
        candidates = [
            i
            for i in np.flatnonzero(stalled)
            if int(ids[i]) not in active
            and ids[i] not in excluded
            and t >= self.retry_after.get(int(ids[i]), 0.0)
            and paths.get(int(ids[i])) is not None
        ]
        for i in sorted(candidates, key=lambda i: len(paths[int(ids[i])])):
            person = int(ids[i])
            # Only aim at forward nodes of the existing route. Check the full
            # line again on the next control tick as other bodies move.
            path = paths[person][:22]
            nearby = neighbors(i)
            waypoints, lines, start = [], [], pos[i]
            available = path
            for _ in range(3):
                distances = np.linalg.norm(available - start, axis=1)
                candidates = np.flatnonzero((distances >= 0.16) & (distances <= 0.90))[::-1]
                leg_count = len(waypoints)
                for k in candidates:
                    end = available[k]
                    line = self.clear(start, end, nearby, fields, reservations, opened)
                    if line is None:
                        continue
                    lines.append(line)
                    waypoints.append(end)
                    start, available = end, available[k + 1 :]
                    break
                if len(waypoints) == leg_count:
                    break
            if not waypoints:
                self.retry_after[person] = t + 0.8
                continue
            reservations.extend(lines)
            active[person] = (waypoints, t)
            orders[person] = waypoints[0]
            self.events.append(
                dict(
                    time_s=round(t, 3),
                    person_id=person,
                    stage="started",
                    position=pos[i].tolist(),
                    targets=[p.tolist() for p in waypoints],
                )
            )
        self.active = active
        return orders
