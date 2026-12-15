"""Resolve a stopped queue at a configured doorway without changing body size."""

from dataclasses import dataclass

import numpy as np


@dataclass
class Move:
    person: int
    waypoints: list
    side: float
    action: str
    target_distance: float
    last_progress: float


class DoorFlow:
    DEFAULT_REACH_M = 1.45
    DEFAULT_LANDING_M = 0.38

    def __init__(
        self,
        doors,
        radius,
        connector,
        names,
        *,
        inactive=(),
        pass_retry_s=None,
        approach_m=None,
        landing_m=None,
        enhance_after_s=None,
        hold_m=None,
    ):
        self.doors = doors
        self.radius = radius
        self.connector = connector
        self.managed = {doors.ids.index(name) for name in names}
        if set(inactive) - set(names):
            raise ValueError("DoorFlow can only be disabled for managed doors")
        self.dispatched = sorted(self.managed - {doors.ids.index(name) for name in inactive})
        self.pass_retry_s = {
            doors.ids.index(name): float(delay) for name, delay in (pass_retry_s or {}).items()
        }
        if any(
            door not in self.managed or not 0.8 <= delay < float("inf")
            for door, delay in self.pass_retry_s.items()
        ):
            raise ValueError(
                "Pass retry delays require managed doors and finite delays of at least 0.8 s"
            )
        self.approach_m = self.checked_distances(approach_m, self.DEFAULT_REACH_M, 3.0)
        self.landing_m = self.checked_distances(landing_m, self.DEFAULT_LANDING_M, 1.2)
        self.enhance_after_s = self.checked_values(
            enhance_after_s, 0.0, np.finfo(float).max, "enhancement start time", "s"
        )
        self.hold_m = self.checked_distances(hold_m, 0.65, 2.5)
        self.moves = {}
        self.retry_after = {}
        self.events = []

    def checked_distances(self, settings, minimum, maximum):
        return self.checked_values(settings, minimum, maximum, "distance", "m")

    def checked_values(self, settings, minimum, maximum, label, unit):
        values = {
            self.doors.ids.index(name): float(value) for name, value in (settings or {}).items()
        }
        if any(
            door not in self.managed or not minimum <= value <= maximum
            for door, value in values.items()
        ):
            raise ValueError(
                f"DoorFlow {label} requires managed doors and a value in [{minimum}, {maximum}] {unit}"
            )
        return values

    def blocked_by(self, start, end, positions):
        step = end - start
        delta = positions - start
        fraction = delta @ step / max(step @ step, 1e-12)
        distance = np.linalg.norm(delta - np.clip(fraction, 0.0, 1.0)[:, None] * step, axis=1)
        return (fraction > 0.0) & (distance < 2 * self.radius - 0.005)

    def paths(self, door, start, side, fields, *, enhanced=True):
        center = self.doors.centers[door]
        forward = side * self.doors.normal[door]
        tangent = self.doors.tangent[door]
        offset = min(0.18, max(0.0, self.doors.width[door] - self.radius - 0.035))
        short = self.DEFAULT_LANDING_M
        preferred = self.landing_m.get(door, short) if enhanced else short
        landing_distances = (preferred, short) if preferred > short else (short,)
        for lane in (0.0, -offset, offset):
            axis = center + lane * tangent
            approach = axis - (self.doors.depth[door] + 0.32) * forward
            for distance in landing_distances:
                landing = axis + (self.doors.depth[door] + distance) * forward
                if self.connector.clear(np.array([start, landing]), fields):
                    yield [landing]
                if np.linalg.norm(start - approach) > 0.04 and self.connector.clear(
                    np.array([start, approach, landing]), fields
                ):
                    yield [approach, landing]

    def log(self, t, door, person, action, event, **extra):
        self.events.append(
            dict(
                time_s=round(t, 3),
                door=self.doors.ids[door],
                person_id=person,
                action=action,
                event=event,
                **extra,
            )
        )

    def command(self, t, door, move, xy, others, fields):
        target = move.waypoints[0]
        distance = np.linalg.norm(target - xy)
        if distance <= 0.045:
            move.waypoints.pop(0)
            if not move.waypoints:
                return None, "cleared"
            target = move.waypoints[0]
            distance = np.linalg.norm(target - xy)
            move.last_progress, move.target_distance = t, distance
        if distance < move.target_distance - 0.025:
            move.last_progress, move.target_distance = t, distance
        if (
            not self.connector.clear(np.array([xy, target]), fields)
            or t - move.last_progress >= 1.5
        ):
            return None, "released"
        if self.blocked_by(xy, target, others).any():
            return xy, "waiting"
        return target, "moving"

    def update(
        self,
        t,
        ids,
        pos,
        approaches,
        sides,
        waits,
        fields,
        excluded,
        physical,
        recently_still,
        targets,
    ):
        orders = {}
        holds = set()
        index = {int(person): i for i, person in enumerate(ids)}
        for door in self.dispatched:
            name = self.doors.ids[door]
            opened, stamp = physical[name]
            if not (opened and self.doors.request[door] and fields.time_s >= stamp - 1e-6):
                self.moves.pop(door, None)
                continue
            center = self.doors.centers[door]
            delta = pos - center
            distance = np.linalg.norm(delta, axis=1)
            depth = delta @ self.doors.normal[door]
            enhanced = t >= self.enhance_after_s.get(door, 0.0)
            reach = (
                self.approach_m.get(door, self.DEFAULT_REACH_M)
                if enhanced
                else self.DEFAULT_REACH_M
            )
            near = np.flatnonzero(distance <= max(2.2, reach + 0.75))
            # Reaching a farther candidate does not require holding the entire upstream queue.
            hold_reach = self.hold_m.get(door, reach) if enhanced else reach
            queue = [
                i
                for i in near
                if approaches[i] == door
                and distance[i] <= reach
                and ids[i] not in excluded
                and depth[i] * sides[i] < -0.025
            ]
            move = self.moves.get(door)
            if move is not None:
                i = index.get(move.person)
                if i is None or move.person in excluded or move.person in orders:
                    target, event = None, "released"
                else:
                    target, event = self.command(
                        t, door, move, pos[i], pos[near[near != i]], fields
                    )
                if target is not None:
                    orders[move.person] = target
                    holds.update(
                        int(ids[j])
                        for j in queue
                        if ids[j] != move.person
                        and distance[j] <= hold_reach
                        and depth[j] * move.side < -0.28
                    )
                    continue
                self.log(t, door, move.person, move.action, event)
                self.moves.pop(door)
                if event == "released":
                    delay = 0.8
                    if (
                        door in self.pass_retry_s
                        and move.action == "pass"
                        and any(ids[row] != move.person for row in queue)
                    ):
                        delay = self.pass_retry_s[door]
                    self.retry_after[(door, move.person)] = t + delay
            if not queue or (
                not waits.stalled[door]
                and (t - waits.last_passage[door] < 1.5 or not any(recently_still[queue]))
            ):
                continue
            if len({sides[i] for i in queue}) > 1:
                continue
            queue.sort(key=lambda i: (distance[i], int(ids[i])))
            selected = None
            blockers = set()
            for i in queue:
                person = int(ids[i])
                if t < self.retry_after.get((door, person), -np.inf):
                    continue
                other = near[near != i]
                for path in self.paths(door, pos[i], sides[i], fields, enhanced=enhanced):
                    obstructed = other[self.blocked_by(pos[i], path[0], pos[other])]
                    if len(path) > 1:
                        obstructed = np.union1d(
                            obstructed, other[self.blocked_by(path[0], path[-1], pos[other])]
                        )
                    if not len(obstructed):
                        selected = (i, path, "pass")
                        break
                    blockers.update(j for j in obstructed if depth[j] * sides[i] >= -0.015)
                if selected is not None:
                    break
            side = sides[queue[0]]
            if selected is None:
                forward = side * self.doors.normal[door]
                tangent = self.doors.tangent[door]
                for i in sorted(blockers, key=lambda j: (distance[j], int(ids[j]))):
                    person = int(ids[i])
                    if (
                        person in excluded
                        or person in orders
                        or t < self.retry_after.get((door, person), -np.inf)
                    ):
                        continue
                    # Move the blocking body farther onto the corridor side,
                    # preferably toward its existing target.
                    pockets = [
                        center + s * forward + k * tangent
                        for s in (0.66, 0.90, 1.1)
                        for k in (0.0, -0.38, 0.38, -0.72, 0.72)
                        if s > depth[i] * side + 0.16
                    ]
                    pockets.sort(
                        key=lambda xy: (
                            np.linalg.norm(xy - pos[i])
                            + 0.35 * np.linalg.norm(xy - targets[person])
                        )
                    )
                    for end in pockets:
                        if not self.blocked_by(
                            pos[i], end, pos[near[near != i]]
                        ).any() and self.connector.clear(np.array([pos[i], end]), fields):
                            selected = (i, [end], "clear_landing")
                            break
                    if selected is not None:
                        break
            if selected is None:
                continue
            i, path, action = selected
            person = int(ids[i])
            move = Move(person, path, side, action, np.linalg.norm(path[0] - pos[i]), t)
            self.moves[door] = move
            orders[person] = path[0]
            holds.update(
                int(ids[j])
                for j in queue
                if j != i and distance[j] <= hold_reach and depth[j] * side < -0.28
            )
            self.log(
                t, door, person, action, "started", path_xy=[xy.tolist() for xy in [pos[i], *path]]
            )
        return holds, orders
