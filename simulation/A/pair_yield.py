"""Resolve stalled pairs with one reserved retreat in affected rooms."""

from dataclasses import dataclass

import numpy as np
import shapely as sh
from shapely.geometry import shape
from scipy.spatial import cKDTree


@dataclass
class Reservation:
    lead: int
    gives_way: int
    lead_start: np.ndarray
    pocket: np.ndarray
    start_s: float


class PairYield:
    def __init__(self, layout, clearance):
        self.rooms = {key: shape(room) for key, room in layout["room_shapes"].items()}
        self.seat_aisle_rooms = {"1005", "1007", "1009"}
        self.clearance = {key: clearance.intersection(room) for key, room in self.rooms.items()}
        for geom in self.clearance.values():
            sh.prepare(geom)
        self.active = {}
        self.retry_after = {}
        self.last_lead = {}
        self.events = []

    @staticmethod
    def safe_paths(start, endpoints, fields):
        return fields.guard.allows([start], endpoints)

    @staticmethod
    def pocket(start, partner, other_positions, space, fields):
        away = start - partner
        away /= np.linalg.norm(away)
        side = np.array([-away[1], away[0]])
        angles = np.deg2rad([0, 25, -25, 50, -50, 75, -75, 100, -100])
        directions = away * np.cos(angles[:, None]) + side * np.sin(angles[:, None])
        endpoints = (start + np.array([0.62, 0.48, 0.35])[:, None, None] * directions).reshape(
            -1, 2
        )
        # Avoid the partner rather than cutting across its line.
        distance = np.linalg.norm(endpoints - partner, axis=1)
        viable = distance >= max(0.83, np.linalg.norm(start - partner) + 0.19)
        lines = sh.linestrings(
            np.stack([np.broadcast_to(start, endpoints.shape), endpoints], axis=1)
        )
        viable &= sh.covers(space, lines)
        if len(other_positions):
            viable &= np.all(
                np.linalg.norm(endpoints[:, None, :] - other_positions[None, :, :], axis=2) >= 0.44,
                axis=1,
            )
        endpoints = endpoints[viable]
        if not len(endpoints):
            return None
        safe = PairYield.safe_paths(start, endpoints, fields)
        return endpoints[safe][0] if np.any(safe) else None

    def update(self, t, ids, pos, previous, targets, fields, near_doors, excluded=()):
        by_id = {int(id_): i for i, id_ in enumerate(ids)}
        for key, state in list(self.active.items()):
            left = state.lead not in by_id or state.gives_way not in by_id
            expired = t - state.start_s >= 3.5
            advanced = (
                not left and np.linalg.norm(pos[by_id[state.lead]] - state.lead_start) >= 0.69
            )
            unsafe = (
                not left
                and not expired
                and not advanced
                and not self.safe_paths(pos[by_id[state.gives_way]], state.pocket[None, :], fields)[
                    0
                ]
            )
            if left or expired or advanced or unsafe:
                del self.active[key]
                self.retry_after[key] = t + (0.7 if expired else 1.2)
                reason = (
                    "passed" if advanced else "left" if left else "hazard" if unsafe else "retry"
                )
                self.events.append(
                    dict(
                        time_s=round(t, 3), lead=state.lead, yielding=state.gives_way, event=reason
                    )
                )
        blocked = {id_ for key in self.active for id_ in key} | set(excluded)
        points = sh.points(pos)
        motion = np.linalg.norm(pos - previous, axis=1)
        for room, room_polygon in self.rooms.items():
            near_room = sh.covers(room_polygon, points)
            if room not in self.seat_aisle_rooms:
                near_room &= near_doors >= 0
            nearby = np.flatnonzero(near_room)
            if len(nearby) < 2:
                continue
            for a, b in sorted(cKDTree(pos[nearby]).query_pairs(0.70)):
                i, j = sorted((int(nearby[a]), int(nearby[b])), key=lambda n: ids[n])
                if room not in self.seat_aisle_rooms and near_doors[i] != near_doors[j]:
                    continue
                pair = (int(ids[i]), int(ids[j]))
                if blocked.intersection(pair) or t < self.retry_after.get(pair, 0):
                    continue
                delta = pos[j] - pos[i]
                separation = np.linalg.norm(delta)
                if separation < 0.38 or max(motion[i], motion[j]) > 0.09:
                    continue
                axis = delta / separation
                desired = np.asarray([targets[pair[0]], targets[pair[1]]]) - pos[[i, j]]
                length = np.linalg.norm(desired, axis=1)
                toward = desired @ axis
                if (
                    np.min(length) < 0.04
                    or toward[0] < 0.34 * length[0]
                    or toward[1] > -0.34 * length[1]
                ):
                    continue
                # Deterministic priority. Try the opposite order if only one
                # occupant has a clear pocket, or after an unsuccessful hold.
                ordering = [(i, j), (j, i)]
                if self.last_lead.get(pair) == pair[0]:
                    ordering.reverse()
                other = pos[np.isin(np.arange(len(pos)), [i, j], invert=True)]
                if self.active:
                    other = np.vstack([other, *[state.pocket for state in self.active.values()]])
                for lead, wait in ordering:
                    retreat = self.pocket(pos[wait], pos[lead], other, self.clearance[room], fields)
                    if retreat is None:
                        continue
                    lead_id, wait_id = int(ids[lead]), int(ids[wait])
                    self.active[pair] = Reservation(lead_id, wait_id, pos[lead].copy(), retreat, t)
                    self.last_lead[pair] = lead_id
                    blocked.update(pair)
                    self.events.append(
                        dict(
                            time_s=round(t, 3),
                            room=room,
                            lead=lead_id,
                            yielding=wait_id,
                            event="reserve",
                            pocket_xy=retreat.tolist(),
                        )
                    )
                    break
        return {v.gives_way: v.pocket for v in self.active.values()}
