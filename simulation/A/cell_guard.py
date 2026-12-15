"""Check the FDS cells traversed by route edges and pedestrian motion."""

from dataclasses import dataclass

import numpy as np
import shapely as sh
from scipy.ndimage import maximum_filter
from scipy.sparse import csr_matrix

from hazard_retreat import tenable


@dataclass
class CellCrossings:
    cells: np.ndarray
    fractions: np.ndarray


class CellGuard:
    OFFSETS = np.array([(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)])

    def __init__(
        self, cell_size, origin, shape, fire_xb, fire_buffer, static, doors=(), encounter_cost_s=0.0
    ):
        self.cell_size = cell_size
        self.origin = np.asarray(origin)
        self.shape = np.asarray(shape)
        self.hot_ring_penalty = fire_buffer["hot_ring_penalty"]
        self.fire_lower = np.asarray(fire_xb)[[0, 2]]
        self.fire_upper = np.asarray(fire_xb)[[1, 3]]
        self.fire_footprint = sh.box(*self.fire_lower, *self.fire_upper)
        self.fire_clearance = float(fire_buffer.get("minimum_clearance_m", 0.0))
        if not np.isfinite(self.fire_clearance) or self.fire_clearance < 0.0:
            raise ValueError("minimum_clearance_m must be finite and nonnegative")
        self.shadow_floor = float(fire_buffer.get("shadow_cost_fraction", 0.0))
        self.prepare_exposure(static, doors, fire_buffer, encounter_cost_s)
        self.frame = 0
        self.exit_only_doors = []

    def blocks_ingress(self, starts, ends):
        """Reject a crossing toward the room containing the active fire."""
        starts, ends = np.broadcast_arrays(starts, ends)
        blocked = np.zeros(len(starts), dtype=bool)
        for center, tangent, normal, half_width in self.exit_only_doors:
            a, b = starts - center, ends - center
            before, after = a @ normal, b @ normal
            enters = (before <= 0) & (after > 0)
            frac = np.divide(-before, after - before, out=np.zeros(len(a)), where=enters)
            crossing = a + frac[:, None] * (b - a)
            blocked |= enters & (abs(crossing @ tangent) <= half_width + 1e-8)
        return blocked

    def ingress_speed_cap(self, pos, dt):
        cap = np.full(len(pos), np.inf)
        for center, tangent, normal, half_width in self.exit_only_doors:
            delta = pos - center
            signed = delta @ normal
            outside = (signed <= 0) & (abs(delta @ tangent) <= half_width + 0.026)
            cap[outside] = np.minimum(cap[outside], np.maximum(0.0, -signed[outside] - 1e-5) / dt)
        return cap

    def blocks_door_approach(self, starts, ends):
        """Keep corridor routes clear of the protected side of a fire-room leaf."""
        starts, ends = np.broadcast_arrays(starts, ends)
        blocked = self.blocks_ingress(starts, ends)
        for center, tangent, normal, half_width in self.exit_only_doors:
            before = (starts - center) @ normal
            delta = ends - center
            after = delta @ normal
            pocket = (after > -0.33) & (after <= 0.0) & (abs(delta @ tangent) <= half_width + 0.08)
            blocked |= pocket & (before <= 0.0) & (after > before - 1e-6)
        return blocked

    def gate_departures(self, pos, sight):
        """Select a checked outward steering leg before driving near a blocked plane."""
        departures = {}
        for gate, (center, tangent, normal, half_width) in enumerate(self.exit_only_doors):
            offset = pos - center
            signed, lateral = offset @ normal, offset @ tangent
            near = (signed <= 0.0) & (signed >= -0.33) & (abs(lateral) <= half_width + 0.08)
            for i in np.flatnonzero(near):
                options = (
                    center
                    + (lateral[i] + np.array([0.0, -0.20, 0.20]))[:, None] * tangent
                    - 0.54 * normal
                )
                legs = sh.linestrings(
                    np.stack([np.broadcast_to(pos[i], options.shape), options], axis=1)
                )
                clear = sh.covers(sight, legs) & self.allows([pos[i]], options)
                if np.any(clear):
                    departures[i] = (options[np.argmax(clear)], gate)
        return departures

    def fire_distance(self, points):
        return np.linalg.norm(points - np.clip(points, self.fire_lower, self.fire_upper), axis=-1)

    def blocks_fire(self, starts, ends):
        """Reject straight legs entering the footprint or its clearance zone."""
        starts, ends = np.broadcast_arrays(starts, ends)
        near = (
            self.fire_distance(starts)
            <= np.linalg.norm(ends - starts, axis=1) + self.fire_clearance + 1e-8
        )
        blocked = np.zeros(len(starts), dtype=bool)
        if np.any(near):
            lines = sh.linestrings(np.stack((starts[near], ends[near]), axis=1))
            blocked[near] = sh.intersects(self.fire_footprint, lines)
            if self.fire_clearance:
                blocked[near] |= (
                    sh.distance(self.fire_footprint, lines) < self.fire_clearance - 1e-7
                )
        return blocked

    def fire_speed_cap(self, positions, dt):
        """Bound the native step even when collision avoidance changes its direction."""
        if not self.fire_clearance:
            return np.full(len(positions), np.inf)
        return np.maximum(0.0, self.fire_distance(positions) - self.fire_clearance - 1e-6) / dt

    def prepare_exposure(self, static, doors, config, encounter_cost_s):
        """Cache rays for an approximate line-of-sight cost, separate from FDS tenability."""
        center = (
            np.moveaxis(np.indices(tuple(self.shape)), 0, -1) + self.origin + 0.5
        ) * self.cell_size
        distance = self.fire_distance(center)
        outer = config["radius_m"]
        inner = config.get("inner_radius_m", outer)
        near = distance < max(outer, inner)
        self.exposure_cells = np.flatnonzero(near)
        meters = distance[near]
        # Fold the former encounter term into the same per-metre cost. This
        # scale retains its reference-speed conversion before shading.
        near_strength = config["near_source_penalty"] + 0.6 * encounter_cost_s
        self.unshielded = (
            near_strength * np.maximum(0.0, 1.0 - meters / outer) ** 2
            + config.get("inner_penalty", 0.0) * np.maximum(0.0, 1.0 - meters / inner) ** 2
        )

        fractions = np.array([[0.15, 0.15], [0.15, 0.85], [0.5, 0.5], [0.85, 0.15], [0.85, 0.85]])
        targets = self.fire_lower + fractions * (self.fire_upper - self.fire_lower)
        sources = np.repeat(center[near], len(targets), axis=0)
        ends = np.tile(targets, (len(self.exposure_cells), 1))
        sight = self.trace(sources, ends)
        opaque = np.append(static.ravel(), True)[sight.cells]
        inside = (sight.cells != sight.cells[:, [0]]) & (sight.cells != sight.cells[:, [-1]])
        self.wall_shadow = np.any(opaque & inside & (sight.fractions > 1e-12), axis=1)
        rays = sh.linestrings(np.stack((sources, ends), axis=1))
        self.door_shadows = {}
        for index, door in enumerate(doors):
            panel = sh.geometry.shape(door["panel"])
            if panel.distance(self.fire_footprint) < max(outer, inner):
                blocked = sh.intersects(panel, rays)
                if np.any(blocked):
                    self.door_shadows[index] = blocked
        self.rays_per_cell = len(targets)
        self.shield_signature = None

    def update_shadows(self, closed_doors):
        signature = tuple(i for i in closed_doors if i in self.door_shadows)
        if signature == self.shield_signature:
            return
        self.shield_signature = signature
        count = np.zeros(len(self.wall_shadow), dtype=np.int16)
        for i in signature:
            count += self.door_shadows[i]

        def direct(screened):
            visible = np.mean(~screened.reshape(-1, self.rays_per_cell), axis=1)
            penalty = np.zeros(np.prod(self.shape) + 1)
            penalty[self.exposure_cells] = self.unshielded * np.maximum(visible, self.shadow_floor)
            return penalty

        self.direct_flat = direct(self.wall_shadow | (count > 0))
        # Crossing a closed door entails opening it. Keep any other wall or
        # closed leaf in the visibility calculation for that edge.
        self.direct_if_open = {
            i: direct(self.wall_shadow | (count > self.door_shadows[i])) for i in signature
        }

    def refresh(self, temperature, visibility, closed_doors=()):
        self.update_shadows(closed_doors)
        self.temperature = temperature
        self.visibility = visibility
        self.safe = tenable(temperature, visibility)
        hot_ring = maximum_filter(temperature >= 60.0, size=3)
        self.next_to_unsafe = maximum_filter(~self.safe, size=3, mode="constant", cval=True)
        self.safe_flat = np.append(self.safe.ravel(), False)
        hot = np.append(self.hot_ring_penalty * hot_ring.ravel(), 0.0)
        self.buffer_flat = np.where(self.safe_flat, np.maximum(self.direct_flat, hot), 0.0)
        self.buffer_if_open = {
            i: np.where(self.safe_flat, np.maximum(direct, hot), 0.0)
            for i, direct in self.direct_if_open.items()
        }
        self.near_flat = np.append(self.next_to_unsafe.ravel(), True)
        self.temp_flat = np.append(temperature.ravel(), np.nan)
        self.vis_flat = np.append(visibility.ravel(), np.nan)
        self.frame += 1

    def linear_index(self, cells):
        inside = np.all((cells >= 0) & (cells < self.shape), axis=-1)
        x, y = np.moveaxis(cells.clip(0, self.shape - 1), -1, 0)
        return np.where(inside, x * self.shape[1] + y, np.prod(self.shape))

    def cells_at(self, points):
        return np.floor(np.asarray(points) / self.cell_size).astype(int) - self.origin

    def buffer_cost_at(self, points, next_doors=None):
        cells = self.linear_index(self.cells_at(points))
        cost = self.buffer_flat[cells]
        if next_doors is not None:
            for door, exposure in self.buffer_if_open.items():
                rows = next_doors == door
                cost[rows] = exposure[cells[rows]]
        return cost

    def trace(self, starts, ends):
        """Enumerate the endpoints and every cell with positive length on a segment."""
        starts, ends = np.broadcast_arrays(starts, ends)
        a = starts / self.cell_size - self.origin
        b = ends / self.cell_size - self.origin
        first = np.floor(a).astype(int)
        last = np.floor(b).astype(int)
        delta = b - a
        count = np.abs(last - first).max(initial=0)
        offsets = np.arange(count)[None, :, None]
        planes = np.where(
            delta[:, None, :] >= 0, first[:, None, :] + 1 + offsets, first[:, None, :] - offsets
        )
        times = np.divide(
            planes - a[:, None, :],
            delta[:, None, :],
            out=np.ones_like(planes, dtype=float),
            where=delta[:, None, :] != 0,
        )
        times = np.where((times > 0) & (times < 1), times, 1.0)
        bounds = np.sort(
            np.column_stack([np.zeros(len(a)), times.reshape(len(a), 2 * count), np.ones(len(a))]),
            axis=1,
        )
        portions = np.diff(bounds)
        middles = bounds[:, :-1] + 0.5 * portions
        between = np.floor(a[:, None, :] + middles[:, :, None] * delta[:, None, :]).astype(int)
        cells = np.concatenate((first[:, None, :], between, last[:, None, :]), axis=1)
        fractions = np.pad(portions, ((0, 0), (1, 1)))
        return CellCrossings(self.linear_index(cells), fractions)

    def check(self, crossings, next_doors=None):
        safe = self.safe_flat[crossings.cells]
        safe[:, 1:-1] |= crossings.fractions[:, 1:-1] <= 1e-12
        buffer = self.buffer_flat[crossings.cells]
        if next_doors is not None:
            for door, exposure in self.buffer_if_open.items():
                rows = next_doors == door
                buffer[rows] = exposure[crossings.cells[rows]]
        return np.all(safe, axis=1), np.sum(buffer * crossings.fractions, axis=1)

    def allows(self, starts, ends):
        return (
            self.check(self.trace(starts, ends))[0]
            & ~self.blocks_door_approach(starts, ends)
            & ~self.blocks_fire(starts, ends)
        )

    def retreat_allows(self, starts, ends, temperature, visibility):
        crossings = self.trace(starts, ends)
        temp = self.temp_flat[crossings.cells]
        vis = self.vis_flat[crossings.cells]
        relevant = crossings.fractions > 1e-12
        relevant[:, [0, -1]] = True
        safe = tenable(temp, vis)
        safe_seen = np.maximum.accumulate(safe & relevant, axis=1)
        no_worse = (temp <= temperature[:, None] + 1e-4) & (vis >= visibility[:, None] - 1e-5)
        return (
            np.all(~relevant | safe | (~safe_seen & no_worse), axis=1)
            & ~self.blocks_ingress(starts, ends)
            & ~self.blocks_fire(starts, ends)
        )

    def limit_speed(self, pos, speed, temperature, visibility, retreating, dt):
        """Bound the step length before JuPedSim can steer it toward an unsafe cell."""
        cells = self.cells_at(pos)
        near = self.near_flat[self.linear_index(cells)]
        safe = tenable(temperature, visibility)
        speed = np.where(safe | retreating, speed, 0.0)
        risky = np.flatnonzero((near | ~safe) & (speed > 0))
        if not len(risky):
            return speed
        neighbors = cells[risky, None, :] + self.OFFSETS
        indices = self.linear_index(neighbors)
        allowed = self.safe_flat[indices]
        temp = self.temp_flat[indices]
        vis = self.vis_flat[indices]
        allowed |= (
            ~safe[risky, None]
            & (temp <= temperature[risky, None] + 1e-4)
            & (vis >= visibility[risky, None] - 1e-5)
        )
        lower = (neighbors + self.origin) * self.cell_size
        point = pos[risky, None, :]
        gaps = np.maximum(np.maximum(lower - point, point - (lower + self.cell_size)), 0.0)
        distance = np.min(np.where(allowed, np.inf, np.linalg.norm(gaps, axis=2)), axis=1)
        speed[risky] = np.minimum(speed[risky], np.maximum(0.0, distance - 1e-6) / dt)
        return speed

    def apply_to_graph(self, planner, graph):
        doors = planner.door_wait.owner if planner.door_wait is not None else None
        clear, soft = self.check(planner.cell_edges, doors)
        clear &= planner.ingress_allowed
        row, col = planner.rows, planner.cols
        restricted = graph.multiply(csr_matrix((clear, (row, col)), shape=graph.shape)).tocsr()
        with_buffer = clear & (soft > 0)
        delay = planner.lengths[with_buffer] * soft[with_buffer] / 1.2
        restricted += csr_matrix((delay, (row[with_buffer], col[with_buffer])), shape=graph.shape)
        return restricted, clear, soft
