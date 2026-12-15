"""Recover motion that keeps alternating direction without advancing."""

import numpy as np
import shapely as sh


class MotionRecovery:
    def __init__(self, sight, geometry, radius):
        self.sight = sight
        self.geometry = geometry
        self.wall = geometry.boundary
        self.centre_space = geometry.buffer(-radius + 0.002)
        self.rejoin_space = sight.buffer(-0.06)
        sh.prepare(self.centre_space)
        sh.prepare(self.rejoin_space)
        angle = np.arange(12) * np.pi / 6
        directions = np.column_stack((np.cos(angle), np.sin(angle)))
        self.rejoin_offsets = (np.array([0.20, 0.40, 0.60])[:, None, None] * directions).reshape(
            -1, 2
        )
        self.targets = {}
        self.progress = {}
        self.retry_after = {}
        self.events = []

    def rejoin(self, pos, guard):
        """Return a checked step toward the planner envelope from its margin."""
        point = sh.Point(pos)
        if sh.covers(self.sight, point) or self.rejoin_space.is_empty:
            return None
        connection = sh.shortest_line(point, self.rejoin_space)
        endpoint = np.asarray(connection.coords[-1])
        if (
            connection.length <= 0.60
            and self.checked_entry(connection, point)
            and guard.allows([pos], [endpoint])[0]
        ):
            return endpoint
        choices = pos + self.rejoin_offsets
        eligible = sh.covers(self.rejoin_space, sh.points(choices)) & guard.allows([pos], choices)
        for endpoint in choices[eligible]:
            connection = sh.LineString([pos, endpoint])
            if self.checked_entry(connection, point):
                return endpoint
        return None

    def checked_entry(self, leg, start):
        if sh.covers(self.centre_space, leg):
            return True
        # A native step can leave the body closer to a wall than the planning
        # radius. Permit an outward correction with no additional encroachment.
        return (
            sh.covers(self.geometry, leg)
            and self.wall.distance(leg) >= self.wall.distance(start) - 1e-6
        )

    @staticmethod
    def oscillating(history):
        steps = np.diff(history, axis=0)
        length = np.linalg.norm(steps, axis=-1)
        dot = (steps[1:] * steps[:-1]).sum(axis=-1)
        net = np.linalg.norm(history[-1] - history[0], axis=-1)
        return (
            np.all(length > 0.003, axis=0)
            & (net < 0.04)
            & np.all(dot < -0.95 * length[1:] * length[:-1], axis=0)
        )

    def update(self, now, ids, positions, history, target, blocked, guard):
        alternating = self.oscillating(history)
        for i, id_ in enumerate(ids):
            id_ = int(id_)
            endpoint = self.targets.get(id_)
            pos = positions[i]
            if blocked[i]:
                self.targets.pop(id_, None)
                self.progress.pop(id_, None)
                continue
            if endpoint is not None:
                leg = sh.LineString([pos, endpoint])
                distance = np.linalg.norm(endpoint - pos)
                best, progress_at = self.progress[id_]
                if distance < best - 0.025:
                    self.progress[id_] = (distance, now)
                    progress_at = now
                if (
                    now - progress_at < 1.0
                    and distance > 0.045
                    and sh.covers(self.sight, leg)
                    and guard.allows([pos], [endpoint])[0]
                ):
                    continue
                self.targets.pop(id_)
                self.progress.pop(id_)
                self.retry_after[id_] = now + 1.0
            if not alternating[i] or now < self.retry_after.get(id_, -np.inf):
                continue
            self.retry_after[id_] = now + 1.5
            step = history[-1, i] - history[-2, i]
            tangent = np.array([-step[1], step[0]]) / np.linalg.norm(step)
            options = pos + np.array([0.36, -0.36, 0.18, -0.18])[:, None] * tangent
            legs = sh.linestrings(np.stack([np.broadcast_to(pos, options.shape), options], axis=1))
            clear = sh.covers(self.sight, legs) & guard.allows([pos], options)
            choices = options[clear]
            if len(choices):
                endpoint = choices[np.argmin(np.linalg.norm(choices - target[i], axis=1))]
                self.targets[id_] = endpoint
                self.progress[id_] = (np.linalg.norm(endpoint - pos), now)
            self.events.append(
                dict(
                    time_s=now,
                    person_id=id_,
                    position=pos.tolist(),
                    target=endpoint.tolist() if len(choices) else None,
                    reason="repeated_reversal",
                )
            )
