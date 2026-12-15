"""Progress-based local yielding and alternating service at blocked doors."""

from dataclasses import dataclass

import numpy as np
import shapely as sh
from scipy.spatial import cKDTree


@dataclass
class Yield:
    giver: int
    lead: int
    pocket: np.ndarray
    lead_start: np.ndarray
    giver_start: np.ndarray
    start_s: float


class StalledPairs:
    def __init__(self, geometry, physical, doors, radius):
        self.geometry = geometry
        self.physical = physical
        self.boundary = physical.boundary
        self.operational_boundary = geometry.boundary
        self.radius = radius
        self.doors = sh.STRtree(doors.shape)
        angles = np.arange(72) * 2 * np.pi / 72
        units = np.column_stack((np.cos(angles), np.sin(angles)))
        self.offsets = (np.array([0.35, 0.48, 0.62, 0.8])[:, None, None] * units).reshape(-1, 2)
        self.active = {}
        self.retry_after = {}
        self.failed_attempts = {}
        self.events = []

    def clear_step(self, start, end, fields):
        line = sh.LineString([start, end])
        return (
            self.geometry.covers(line)
            and self.boundary.distance(line) >= self.radius - 1e-6
            and not len(self.doors.query(line, predicate="intersects"))
            and fields.guard.allows([start], [end])[0]
        )

    def choose_pocket(self, start, partner, others, fields):
        ends = start + self.offsets
        far = np.linalg.norm(ends - partner, axis=1) >= 0.66
        ends = ends[far]
        seg = sh.linestrings(np.stack([np.broadcast_to(start, ends.shape), ends], axis=1))
        minimum_separation = 2.0 * self.radius - 1e-5
        clear = (
            sh.covers(self.geometry, seg)
            & (sh.distance(self.boundary, seg) >= self.radius - 1e-6)
            & (sh.distance(sh.Point(partner), seg) >= minimum_separation)
        )
        if len(others):
            clear &= (
                np.min(sh.distance(seg[:, None], sh.points(others)[None, :]), axis=1)
                >= minimum_separation
            )
        ends = ends[clear & fields.guard.allows([start], ends)]
        first_clearance = self.operational_boundary.distance(sh.Point(start))
        for end in ends:
            if self.operational_boundary.distance(sh.Point(end)) < self.radius + 0.005:
                continue
            if not self.clear_step(start, end, fields):
                continue
            if first_clearance < self.radius + 0.005:
                samples = sh.points(np.linspace(start, end, 32))
                clearance = sh.distance(self.operational_boundary, samples)
                restored = np.flatnonzero(clearance >= self.radius + 0.005)
                if not len(restored) or np.any(np.diff(clearance[: restored[0] + 1]) < -1e-6):
                    continue
            return end
        return None

    def update(self, t, ids, pos, previous, tenable, excluded, fields, targets):
        index = {int(person): i for i, person in enumerate(ids)}
        orders = {}
        used = set(excluded)
        for pair, state in list(self.active.items()):
            if any(person not in index or not tenable[index[person]] for person in pair):
                del self.active[pair]
                continue
            giver, lead = (pos[index[p]] for p in (state.giver, state.lead))
            stalled = t - state.start_s >= 1.5 and np.linalg.norm(giver - state.giver_start) < 0.06
            if (
                stalled
                or t - state.start_s >= 6.0
                or np.linalg.norm(lead - state.lead_start) >= 0.55
                or not self.clear_step(giver, state.pocket, fields)
            ):
                if stalled:
                    self.failed_attempts[(pair, state.giver)] = (giver.copy(), lead.copy())
                self.retry_after[pair] = t + 1.0
                del self.active[pair]
                continue
            used.update(pair)
            orders[state.giver] = state.pocket
            if (
                t - state.start_s < 0.6
                and np.linalg.norm(giver - state.pocket) > 0.10
                and np.linalg.norm(giver - lead) < 0.63
            ):
                orders[state.lead] = lead
        slow = tenable & (np.linalg.norm(pos - previous, axis=1) < 0.16)
        if slow.sum() < 2:
            return orders
        tree = cKDTree(pos)
        for a, b in sorted(tree.query_pairs(0.55)):
            pair = tuple(sorted((int(ids[a]), int(ids[b]))))
            if (
                not (slow[a] and slow[b])
                or used.intersection(pair)
                or t < self.retry_after.get(pair, 0.0)
            ):
                continue
            if np.linalg.norm(pos[a] - pos[b]) < 2.0 * self.radius - 1e-5:
                continue
            # Try both people and give priority to the shorter feasible retreat.
            options = []
            neighbors = [
                i for i in tree.query_ball_point((pos[a] + pos[b]) * 0.5, 1.2) if i not in (a, b)
            ]
            if any(np.linalg.norm(pos[i] - (pos[a] + pos[b]) * 0.5) < 0.64 for i in neighbors):
                # In a crowded bend, require an actual steering conflict
                # before looking for a yield. Every other body then remains
                # part of the pocket clearance check below.
                toward = [
                    (targets[int(ids[i])] - pos[i], pos[j] - pos[i]) for i, j in ((a, b), (b, a))
                ]
                if not any(u @ v > 0.75 * np.linalg.norm(u) * np.linalg.norm(v) for u, v in toward):
                    continue
            for giver, lead in ((a, b), (b, a)):
                attempt = (pair, int(ids[giver]))
                failed = self.failed_attempts.get(attempt)
                if failed is not None:
                    if (
                        np.linalg.norm(pos[giver] - failed[0]) < 0.12
                        and np.linalg.norm(pos[lead] - failed[1]) < 0.12
                    ):
                        continue
                    self.failed_attempts.pop(attempt)
                pocket = self.choose_pocket(pos[giver], pos[lead], pos[neighbors], fields)
                if pocket is not None:
                    options.append(
                        (
                            np.linalg.norm(pocket - pos[giver]),
                            int(ids[giver]),
                            int(ids[lead]),
                            pocket,
                        )
                    )
            if not options:
                self.retry_after[pair] = t + 1.0
                continue
            _, giver, lead, pocket = min(
                options,
                key=lambda item: (item[0], -np.linalg.norm(item[3] - pos[index[item[2]]]), item[1]),
            )
            lead_start = pos[index[lead]]
            self.active[pair] = Yield(
                giver, lead, pocket, lead_start.copy(), pos[index[giver]].copy(), t
            )
            used.update(pair)
            orders[giver], orders[lead] = pocket, lead_start
            self.events.append(
                dict(time_s=round(t, 3), yielding=giver, lead=lead, pocket_xy=pocket.tolist())
            )
        return orders


@dataclass
class Permit:
    person: int
    lane: int
    start_s: float


class DoorMerge:
    def __init__(self, doors, radius, connector):
        self.doors = doors
        self.radius = radius
        self.connector = connector
        self.active = {}
        self.last_lane = {}
        self.recent_permit = {}
        self.crossing_cursor = 0
        self.approaching_lanes = {}
        self.events = []

    def update(self, t, ids, pos, approaches, side, waits, field, excluded, physical):
        for event in self.doors.crossings[self.crossing_cursor :]:
            door = waits.door_index[event["door"]]
            permit = self.active.get(door)
            person = event["person_id"]
            lane = self.approaching_lanes.get((door, person))
            if permit is not None and (permit.person == person or lane is not None):
                served_lane = permit.lane if permit.person == person else lane
                self.last_lane[door] = served_lane
                self.recent_permit[door] = t
                self.events.append(
                    dict(
                        time_s=event["time_s"],
                        door=event["door"],
                        person_id=person,
                        lane=served_lane,
                        event="crossed",
                    )
                )
                del self.active[door]
        self.crossing_cursor = len(self.doors.crossings)
        holds, leads = set(), {}
        active = {}
        self.approaching_lanes = {}
        for door in np.unique(approaches[approaches >= 0]):
            door = int(door)
            if not (
                waits.stalled[door]
                or door in self.active
                or t - self.recent_permit.get(door, -np.inf) < 3.0
            ):
                continue
            if not physical[self.doors.ids[door]][0]:
                continue
            center = self.doors.centers[door]
            delta = pos - center
            lateral = delta @ self.doors.tangent[door]
            depth = -side * (delta @ self.doors.normal[door])
            nearby = np.flatnonzero(
                (approaches == door) & (np.linalg.norm(delta, axis=1) <= 1.6) & (depth > 0.04)
            )
            nearby = np.array([i for i in nearby if ids[i] not in excluded], dtype=int)
            if len(nearby) and np.any(side[nearby] != side[nearby[0]]):
                continue
            if len(nearby) < 2:
                continue
            lane = np.where(lateral < 0.0, -1, 1)
            self.approaching_lanes.update({(door, int(ids[i])): int(lane[i]) for i in nearby})
            old = self.active.get(door)
            ordered = sorted(
                nearby, key=lambda i: (lane[i] == self.last_lane.get(door), depth[i], int(ids[i]))
            )
            if old is not None:
                first = [i for i in ordered if ids[i] == old.person]
                if t - old.start_s < 3.0:
                    ordered = first + [i for i in ordered if ids[i] != old.person]
                else:
                    ordered = [i for i in ordered if ids[i] != old.person]
            for i in ordered:
                candidates = (
                    center + side[i] * (0.34 + self.doors.depth[door]) * self.doors.normal[door]
                )
                offsets = min(0.13, max(0.0, self.doors.width[door] - self.radius - 0.04))
                exits = (
                    candidates
                    + np.array([0.0, -offsets, offsets])[:, None] * self.doors.tangent[door]
                )
                people = np.flatnonzero((ids != ids[i]) & (np.linalg.norm(delta, axis=1) <= 2.2))
                target = next(
                    (
                        end
                        for end in exits
                        if self.connector.clear(np.array([pos[i], end]), field)
                        and self.passage_clear(pos[i], end, pos[people])
                    ),
                    None,
                )
                if target is None:
                    continue
                person = int(ids[i])
                active[door] = (
                    old
                    if old is not None and old.person == person
                    else Permit(person, int(lane[i]), t)
                )
                if active[door] is not old:
                    self.events.append(
                        dict(
                            time_s=round(t, 3),
                            door=self.doors.ids[door],
                            person_id=person,
                            lane=int(lane[i]),
                            event="permit",
                            trigger="no_flow" if waits.stalled[door] else "continued_release",
                        )
                    )
                # Queue behind the leader, leaving room to every body already
                # in the doorway or beyond it.
                holds.update(int(ids[j]) for j in nearby if j != i and depth[j] > 0.27)
                leads[person] = target
                break
        self.active = active
        return holds, leads

    def passage_clear(self, start, end, others):
        step = end - start
        offset = others - start
        along = offset @ step / (step @ step)
        ahead = along > 0.0
        distance = np.linalg.norm(
            offset[ahead] - np.clip(along[ahead], 0.0, 1.0)[:, None] * step, axis=1
        )
        return bool(np.all(distance >= 2.0 * self.radius - 0.005))
