"""Connect an already exposed agent to nearby tenable route geometry."""

import numpy as np
import shapely as sh


def tenable(temp, visibility):
    return np.isfinite(temp) & np.isfinite(visibility) & (temp < 60.0) & (visibility >= 3.0)


class HazardRetreat:
    def __init__(self, planner, sight):
        self.planner = planner
        self.sight = sight
        self.targets = {}

    def _assess(self, pos, points, temperature, visibility, fields):
        """Allow just one initial over-threshold segment, no entry or re-entry."""
        ends = np.asarray(points, dtype=float)
        distance = np.linalg.norm(ends - pos, axis=1)
        geometry = sh.linestrings(np.stack([np.broadcast_to(pos, ends.shape), ends], axis=1))
        visible = sh.covers(self.sight, geometry) & (distance > 0.035)
        if not np.any(visible):
            return ends[:0], distance[:0]
        ends, distance = ends[visible], distance[visible]
        valid = fields.guard.retreat_allows(
            [pos], ends, np.full(len(ends), temperature), np.full(len(ends), visibility)
        )
        # Rank permissible retreats by how quickly they leave the unsafe area.
        fractions = np.linspace(0.0, 1.0, 37)
        xyz = pos + (ends - pos)[:, None, :] * fractions[None, :, None]
        values = fields.sample(xyz.reshape(-1, 2))
        temp = values["temperature_C"].reshape(len(ends), -1)
        vis = values["visibility_m"].reshape(len(ends), -1)
        safe = tenable(temp, vis)
        first_safe = np.argmax(safe, axis=1)
        valid &= safe[:, -1]
        # Prefer the least travel inside the exposed part, then shorter detour.
        score = fractions[first_safe] * distance + 0.10 * distance
        return ends[valid], score[valid]

    def choose(self, id_, pos, temperature, visibility, fields):
        old = self.targets.get(id_)
        if old is not None:
            ends, _ = self._assess(pos, [old], temperature, visibility, fields)
            if len(ends):
                return old
        distance, indices = self.planner.tree.query(pos, k=160, distance_upper_bound=0.90)
        indices = indices[np.isfinite(distance)]
        indices = indices[self.planner.reachable[indices]]
        if len(indices):
            ends, score = self._assess(
                pos, self.planner.nodes[indices], temperature, visibility, fields
            )
            if len(ends):
                target = ends[np.argmin(score)]
                self.targets[id_] = target
                return target
        self.targets.pop(id_, None)
        return None

    def finish_connector(self, id_, pos, fields):
        target = self.targets.get(id_)
        if target is None:
            return None
        distance = np.linalg.norm(target - pos)
        if distance <= 0.065 or not sh.covers(self.sight, sh.LineString([pos, target])):
            return None
        if fields.guard.allows([pos], [target])[0]:
            return target
        return None

    def join(self, pos, fields, current_exit):
        """Join the safe graph through a connector that itself stays safe."""
        distance, indices = self.planner.tree.query(pos, k=130, distance_upper_bound=0.90)
        indices = indices[np.isfinite(distance)]
        indices = indices[self.planner.reachable[indices]]
        if not len(indices):
            return None, None
        ends = self.planner.nodes[indices]
        lines = sh.linestrings(np.stack([np.broadcast_to(pos, ends.shape), ends], axis=1))
        ends = ends[sh.covers(self.sight, lines)]
        for point in ends[fields.guard.allows([pos], ends)]:
            goal, path, _ = self.planner.route(point.tolist(), current_exit)
            if path:
                return goal, np.asarray(path)
        return None, None
