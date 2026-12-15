import bootstrap
import math
import numpy as np
import shapely
from shapely.geometry import Point, LineString
from scipy.spatial import cKDTree
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra


class DynamicPlanner:
    def __init__(self, geometry, goals, spacing=0.2, radius=0.2, *, policy="dynamic"):
        self.policy = policy
        self.use_congestion = policy in ("congestion", "dynamic")
        self.use_hazard = policy in ("hazard", "dynamic")
        self.geometry = geometry
        self.centre_space = geometry.buffer(-radius - 0.008, join_style=2)
        x0, y0, x1, y1 = geometry.bounds
        self.x = np.arange(x0 + 0.1, x1, spacing)
        self.y = np.arange(y0 + 0.1, y1, spacing)
        xx, yy = np.meshgrid(self.x, self.y, indexing="ij")
        mask = shapely.contains_xy(self.centre_space, xx, yy)
        self.ids = np.full(mask.shape, -1, dtype=int)
        self.ids[mask] = np.arange(mask.sum())
        self.nodes = np.column_stack((xx[mask], yy[mask]))
        self.tree = cKDTree(self.nodes)
        rows = []
        cols = []
        lengths = []
        visibility_edges = []
        for i, j in np.argwhere(mask):
            for di, dj in [(1, 0), (0, 1), (1, 1), (1, -1), (2, 1), (2, -1), (1, 2), (1, -2)]:
                ni, nj = i + di, j + dj
                if not (0 <= ni < mask.shape[0] and 0 <= nj < mask.shape[1]) or not mask[ni, nj]:
                    continue
                a, b = self.ids[i, j], self.ids[ni, nj]
                length = spacing * math.hypot(di, dj)
                if max(di, abs(dj)) > 1:
                    mi, mj = (1, 0) if di == 2 else (0, int(np.sign(dj)))
                    if mask[i + mi, j + mj] and mask[ni - mi, nj - mj]:
                        continue
                # Adjacent grid nodes can straddle a clipped seat corner even
                # when an edge is axis-aligned. Check the whole swept leg.
                visibility_edges.append((a, b, length))
        if visibility_edges:
            candidates = np.asarray([(a, b) for a, b, _ in visibility_edges], dtype=int)
            lines = shapely.linestrings(self.nodes[candidates])
            shapely.prepare(self.centre_space)
            for k in np.flatnonzero(shapely.covers(self.centre_space, lines)):
                a, b, length = visibility_edges[k]
                rows.extend([a, b])
                cols.extend([b, a])
                lengths.extend([length] * 2)
        self.rows = np.asarray(rows)
        self.cols = np.asarray(cols)
        self.lengths = np.asarray(lengths)
        self.goals = goals
        self.sinks = {}
        for id_, p in goals.items():
            if not geometry.covers(Point(p)):
                continue
            distances, indices = self.tree.query(p, k=24)
            candidates = [
                int(n)
                for d, n in zip(distances, indices)
                if d < 0.7 and geometry.covers(LineString([p, self.nodes[n]]))
            ]
            if candidates:
                self.sinks[id_] = candidates[:8]
        self.tables = {}
        self.hazard_at_nodes = None

    def update(self, hazards, positions):
        if self.policy == "distance":
            if not self.tables:
                graph = csr_matrix(
                    (self.lengths, (self.rows, self.cols)), shape=(len(self.nodes),) * 2
                )
                self.solve(graph, np.ones(len(self.nodes), dtype=bool))
            return
        density = 0.0
        if self.use_congestion and len(positions):
            density = (
                cKDTree(positions).query_ball_point(self.nodes, 1.0, return_length=True) / math.pi
            )
        if self.use_hazard:
            values = hazards.sample(self.nodes)
            self.hazard_at_nodes = values
            t = values["temperature_C"]
            v = values["visibility_m"]
            # Explicit prototype screening thresholds, not a building safety assessment.
            safe = np.isfinite(t) & np.isfinite(v) & (t < 60) & (v >= 3)
            speed = 1.2 * np.clip(v / 10, 0.2, 1.0)
            cost = (1 + 1.5 * density + self.temperature_cost(t)) / speed
            cost += values["estimated"] * 0.5
        else:
            safe = np.ones(len(self.nodes), dtype=bool)
            cost = np.broadcast_to((1 + 1.5 * density) / 1.2, safe.shape)
        ok = safe[self.rows] & safe[self.cols]
        weights = self.lengths[ok] * (cost[self.rows[ok]] + cost[self.cols[ok]]) / 2
        graph = csr_matrix((weights, (self.rows[ok], self.cols[ok])), shape=(len(self.nodes),) * 2)
        self.solve(graph, safe)

    def temperature_cost(self, temperature):
        return 2 * np.maximum(temperature - 20, 0) / 40

    def solve(self, graph, safe):
        self.tables = {}
        for id_, sinks in self.sinks.items():
            available = [n for n in sinks if safe[n]]
            if available:
                # Distances are from the exit on the reversed graph. This
                # preserves exit-only links when fire ingress is blocked.
                distances, predecessors, sources = dijkstra(
                    graph.T.tocsr(),
                    directed=True,
                    indices=available,
                    min_only=True,
                    return_predecessors=True,
                )
                self.tables[id_] = (distances, predecessors)

    def closest(self, position):
        _, indices = self.tree.query(position, k=16)
        return next(
            (
                int(n)
                for n in np.atleast_1d(indices)
                if self.geometry.covers(LineString([position, self.nodes[n]]))
            ),
            None,
        )

    def route(self, position, current_exit=None):
        start = self.closest(position)
        if start is None:
            return None, None, float("inf")
        scores = {id_: table[0][start] for id_, table in self.tables.items()}
        if not scores or not math.isfinite(min(scores.values())):
            return None, None, float("inf")
        chosen = min(scores, key=scores.get)
        if (
            current_exit in scores
            and math.isfinite(scores[current_exit])
            and scores[chosen] >= scores[current_exit] * 0.85
        ):
            chosen = current_exit
        predecessors = self.tables[chosen][1]
        node = start
        path = [list(position)]
        seen = set()
        while node >= 0 and node not in seen:
            seen.add(node)
            path.append(self.nodes[node].tolist())
            node = int(predecessors[node])
        path.append(list(self.goals[chosen]))
        return chosen, path, float(scores[chosen])

    def target(self, position, path, hazards):
        if not path:
            return tuple(position), []
        distances = [math.dist(position, p) for p in path[:25]]
        closest = int(np.argmin(distances))
        if distances[closest] < 0.6:
            path = path[closest:]
        target = path[0]
        for candidate in path[1:]:
            distance = math.dist(position, candidate)
            if distance > 2.0:
                break
            if not self.geometry.covers(LineString([position, candidate])):
                break
            if self.use_hazard:
                samples = np.linspace(position, candidate, max(2, int(distance / 0.15) + 1))
                values = hazards.sample(samples)
                if np.any(
                    (values["temperature_C"] >= 60)
                    | (values["visibility_m"] < 3)
                    | ~np.isfinite(values["temperature_C"])
                ):
                    break
            target = candidate
        return tuple(target), path
