"""Run the LSK pilot with causal multi-mesh FDS fields and JuPedSim."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
from route_planner import DynamicPlanner
from live_fields import LiveSlice
from door_controller import publish_fds_requests
import jupedsim as jps
import numpy as np
import shapely as sh
from shapely.geometry import LineString, Point, shape
from scipy.ndimage import maximum_filter, minimum_filter
from scipy.sparse import csr_matrix
from door_wait import DoorWait
from pair_yield import PairYield
from hazard_retreat import HazardRetreat, tenable
from local_connector import LocalConnector, AisleGuidance
from cell_guard import CellGuard
from traffic_control import DoorMerge, StalledPairs
from door_flow import DoorFlow
from exit_routing import ExitRouting, opening_wait
from motion_recovery import MotionRecovery
from deadlock_recovery import DeadlockRecovery

NAMES = ["temperature_C", "visibility_m", "co_fraction", "co2_fraction", "o2_fraction"]
DT = 0.02
CELL = 0.405
RADIUS = 0.20
ARRIVAL = 0.60
CHID = "lsk250"


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf8"))


def dump(folder, name, data):
    p = folder / name
    temporary = p.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    temporary.replace(p)


class PanelTimeline:
    def __init__(self, path, doors, meshes):
        self.path = path
        self.ids = {}
        self.panels = {d["id"]: [p["id"] for p in d["fds_panels"]] for d in doors}
        self.meshes = [m["id"] for m in meshes]
        self.events = []

    def refresh(self):
        text = self.path.read_text(encoding="ascii", errors="replace")
        if not self.ids:
            lines = text.splitlines()
            mesh = 0
            for i, line in enumerate(lines):
                if line.startswith("GRID ") and line.split()[-1] in self.meshes:
                    mesh = self.meshes.index(line.split()[-1]) + 1
                if line.strip() != "OBST" or not mesh:
                    continue
                count = int(lines[i + 1])
                for ordinal, row in enumerate(lines[i + 2 : i + 2 + count], 1):
                    match = re.search(r"!\s*((?:E\d+|D\d+)_P\d+)\s*$", row)
                    if match:
                        self.ids[mesh, ordinal] = match[1]
            expected = {p for items in self.panels.values() for p in items}
            if set(self.ids.values()) != expected:
                raise RuntimeError(f"FDS panel mismatch: {expected - set(self.ids.values())}")
        self.events = []
        for kind, mesh, index, stamp in re.findall(
            r"(?m)^(HIDE_OBST|SHOW_OBST)\s+(\d+)\s*\n\s*(\d+)\s+([0-9.eE+-]+)", text
        ):
            panel = self.ids.get((int(mesh), int(index)))
            if panel:
                event = (float(stamp), panel, kind == "HIDE_OBST")
                # Initial SHOW events describe the initial state already in the deck.
                if event[0] > 1e-7 or event[2]:
                    self.events.append(event)
        self.events.sort()

    def at(self, t):
        states = {}
        for stamp, id_, opened in self.events:
            if stamp > t + 1e-7:
                break
            states[id_] = (opened, stamp)
        result = {}
        for id_, panels in self.panels.items():
            actual = [states.get(panel, (False, 0.0)) for panel in panels]
            result[id_] = (all(item[0] for item in actual), max(item[1] for item in actual))
        return result

    def history(self):
        old = {id_: False for id_ in self.panels}
        changes = []
        for stamp in sorted({row[0] for row in self.events}):
            new = self.at(stamp)
            for id_, (opened, _) in new.items():
                if opened != old[id_]:
                    changes.append(dict(time_s=stamp, door=id_, open=opened))
                    old[id_] = opened
        return changes


class Fields:
    def __init__(self, folder, case, timeline, fire_xb=None):
        self.timeline = timeline
        self.meshes = case["meshes"]
        self.doors = case["doors"]
        self.folder = folder
        self.files = None
        self.x0 = min(m["indices"][0] for m in self.meshes)
        self.y0 = min(m["indices"][2] for m in self.meshes)
        self.nx = max(m["indices"][1] for m in self.meshes) - self.x0
        self.ny = max(m["indices"][3] for m in self.meshes) - self.y0
        self.slices = []
        self.static = np.zeros((self.nx, self.ny), dtype=bool)
        for m in self.meshes:
            a, b, c, d, _, _ = m["indices"]
            self.slices.append((slice(a - self.x0, b - self.x0), slice(c - self.y0, d - self.y0)))
        self.z = case["slice_center_m"]
        for xb in case["static"]:
            if xb[4] < self.z < xb[5]:
                self.static[self.region(xb)] = True
        self.door_cells = {
            d["id"]: [
                self.region(p["xb"]) for p in d["fds_panels"] if p["xb"][4] < self.z < p["xb"][5]
            ]
            for d in self.doors
        }
        self.guard = CellGuard(
            CELL,
            (self.x0, self.y0),
            self.static.shape,
            load("layout.json")["fire_xb"] if fire_xb is None else fire_xb,
            case["fire_buffer"],
            self.static,
            self.doors,
            case["fire_encounter_cost_s"],
        )
        for door in self.doors:
            if door["id"] in (case.get("fire_exit_only_doors") or ()):
                center = np.asarray(door["center"])
                normal = np.asarray(door["normal"])
                side = np.sign((self.guard.fire_footprint.centroid.coords[0] - center) @ normal)
                self.guard.exit_only_doors.append(
                    (center, np.asarray(door["tangent"]), normal * side, door["width"] / 2)
                )
        self.time_s = None

    def region(self, xb):
        a, b, c, d = (round(v / CELL) for v in xb[:4])
        return slice(a - self.x0, b - self.x0), slice(c - self.y0, d - self.y0)

    def read(self):
        if self.files is None:
            published = {}
            for file in self.folder.glob(f"{CHID}_*.sf"):
                match = re.fullmatch(rf"{CHID}_(\d+)_(\d+)\.sf", file.name)
                if match:
                    published[tuple(map(int, match.groups()))] = file
            keys = [[(m["number"], n + 1) for n in range(5)] for m in self.meshes]
            if any(key not in published for group in keys for key in group):
                return
            self.files = [[LiveSlice(published[key]) for key in group] for group in keys]
        for group in self.files:
            for file in group:
                file.refresh()

    def refresh(self, t):
        if self.files is None:
            return False
        frames = [[file.latest(t) for file in group] for group in self.files]
        if any(f is None for group in frames for f in group):
            return False
        common = min(f[0] for group in frames for f in group)
        if self.time_s is not None and common <= self.time_s + 1e-7:
            return True
        arrays = np.full((5, self.nx, self.ny), np.nan, dtype="f4")
        for group, region in zip(self.files, self.slices):
            for n, file in enumerate(group):
                stamp, array = file.latest(common)
                if abs(stamp - common) > 1e-6:
                    raise RuntimeError("FDS mesh fields are not synchronized")
                arrays[n][region] = array
        self.time_s = common
        valid = (
            np.all(np.isfinite(arrays), axis=0)
            & (arrays[0] > 0)
            & (arrays[1] > 0)
            & (arrays[4] > 0.001)
            & ~self.static
        )
        physical = self.timeline.at(common)
        closed = []
        for i, door in enumerate(self.doors):
            id_ = door["id"]
            opened, _ = physical[id_]
            if not opened:
                closed.append(i)
                for cells in self.door_cells[id_]:
                    valid[cells] = False
        nearby = maximum_filter(valid.astype("u1"), size=3, mode="constant", cval=0) > 0
        self.values = []
        for n, array in enumerate(arrays):
            low = n in (1, 4)
            filler = np.inf if low else -np.inf
            filter_ = minimum_filter if low else maximum_filter
            values = filter_(np.where(valid, array, filler), size=3, mode="constant", cval=filler)
            self.values.append(np.where(valid, array, np.where(nearby, values, np.nan)))
        self.valid = valid
        self.guard.refresh(*self.values[:2], closed_doors=closed)
        return True

    def sample(self, points):
        xy = np.floor(np.asarray(points).reshape(-1, 2) / CELL).astype(int) - [self.x0, self.y0]
        a, b = xy.T
        inside = (0 <= a) & (a < self.nx) & (0 <= b) & (b < self.ny)
        a, b = a.clip(0, self.nx - 1), b.clip(0, self.ny - 1)
        result = {
            name: np.where(inside, array[a, b], np.nan) for name, array in zip(NAMES, self.values)
        }
        result["estimated"] = ~self.valid[a, b] | ~inside
        return result


class Doors:
    def __init__(self, doors, exit_hold_s=0.0, keep_open=()):
        self.records = doors
        self.ids = [d["id"] for d in doors]
        self.centers = np.array([d["center"] for d in doors])
        self.tangent = np.array([d["tangent"] for d in doors])
        self.normal = np.array([d["normal"] for d in doors])
        self.width = np.array([d["width"] / 2 for d in doors])
        self.depth = np.array([max(d["depth"] / 2, 0.045) for d in doors])
        self.shape = [shape(d["panel"]) for d in doors]
        self.request = np.zeros(len(doors), dtype=bool)
        self.requested_since = np.full(len(doors), np.nan)
        self.latched = self.request.copy()
        self.ordinary = np.array([d["mode"] == "latch_after_passage" for d in doors])
        self.exit_hold_s = exit_hold_s
        self.delayed_exit = np.array([d["mode"] == "auto_close" for d in doors])
        self.keep_open = np.isin(self.ids, list(keep_open))
        if set(keep_open) - set(self.ids) or np.any(self.keep_open & ~self.delayed_exit):
            raise ValueError("keep_exit_open only accepts automatic exit doors")
        self.hold_until = np.full(len(doors), -np.inf)
        self.changes = []
        self.crossings = []

    def coordinates(self, points):
        delta = np.asarray(points)[:, None, :] - self.centers
        return np.sum(delta * self.tangent, axis=-1), np.sum(delta * self.normal, axis=-1)

    def distance(self, points):
        x, y = self.coordinates(points)
        return np.hypot(np.maximum(abs(x) - self.width, 0), np.maximum(abs(y) - self.depth, 0))

    def update(self, t, positions, targets, ids):
        distance = self.distance(positions)
        # Request for a person actively approaching on their route. Hold while
        # a body overlaps the protected throat even when the route changes.
        arrival = (distance <= ARRIVAL) & (targets[:, None] == np.arange(len(self.ids)))
        occupancy = distance <= RADIUS + 0.08
        active = np.any(arrival | occupancy, axis=0)
        self.latched |= self.keep_open & active
        extend = self.delayed_exit & active
        self.hold_until[extend] = np.maximum(self.hold_until[extend], t + self.exit_hold_s)
        demand = self.latched | active | (self.delayed_exit & (t < self.hold_until))
        for d in np.flatnonzero(demand != self.request):
            self.requested_since[d] = t if demand[d] else np.nan
            event = dict(
                time_s=t,
                door=self.ids[d],
                open_requested=bool(demand[d]),
                arrivals=ids[arrival[:, d]].tolist(),
                occupants=ids[occupancy[:, d]].tolist(),
                reason="arrival"
                if np.any(arrival[:, d])
                else ("occupied" if demand[d] else "clear"),
            )
            self.changes.append(event)
        self.request = demand
        return [
            dict(door=id_, present_control=d["present_control"], present_value=-1 if v else 1)
            for id_, d, v in zip(self.ids, self.records, demand)
        ]

    def observe(self, t, old, new, ids, open_):
        x, y = self.coordinates(old)
        xx, yy = self.coordinates(new)
        crossed = (
            ((y <= 0) & (yy > 0) | (y >= 0) & (yy < 0))
            & (abs(xx) < self.width)
            & (abs(x) < self.width)
        )
        for agent, d in np.argwhere(crossed):
            if not open_[d]:
                raise RuntimeError(f"{self.ids[d]} closed when crossed by {ids[agent]} at {t:.2f}")
            self.crossings.append(
                dict(time_s=round(t, 3), door=self.ids[d], person_id=int(ids[agent]))
            )
            if self.ordinary[d]:
                self.latched[d] = True
            elif self.delayed_exit[d]:
                self.hold_until[d] = max(self.hold_until[d], t + self.exit_hold_s)


class PilotPlanner(DynamicPlanner):
    door_wait = None
    cell_edges = None

    def temperature_cost(self, temperature):
        x = np.maximum(temperature - 20, 0) / 40
        return 2 * x + 2 * x**3

    def solve(self, graph, safe):
        if self.policy == "dynamic":
            graph, clear, buffer = self.guard.apply_to_graph(self, graph)
            if self.door_wait is not None:
                graph = self.door_wait.add_cost(graph, safe, clear, buffer)
        self.live_graph, self.live_safe = graph, safe
        self.diversion_tables = {}
        self.safe_sinks = {}
        for name, nodes in self.sinks.items():
            positions = self.nodes[nodes]
            clear = self.guard.allows(positions, [self.goals[name]]) & safe[nodes]
            clean = np.asarray(nodes)[clear]
            if len(clean):
                self.safe_sinks[name] = clean
        enabled = self.routing.available_exits(self.now, self.goals, self.safe_sinks)
        self.active_sinks = {
            name: nodes for name, nodes in self.safe_sinks.items() if name in enabled
        }
        self.solve_active(graph, safe)

    def solve_active(self, graph, safe):
        all_sinks = self.sinks
        self.sinks = self.active_sinks
        try:
            super().solve(graph, safe)
        finally:
            self.sinks = all_sinks

    def update(self, hazards, positions):
        self.guard = hazards.guard
        if self.cell_edges is None:
            a, b = self.nodes[self.rows], self.nodes[self.cols]
            self.cell_edges = self.guard.trace(a, b)
            self.ingress_allowed = ~(
                self.guard.blocks_door_approach(a, b) | self.guard.blocks_fire(a, b)
            )
        super().update(hazards, positions)
        self.reachable = np.zeros(len(self.nodes), dtype=bool)
        for distance, _ in self.tables.values():
            self.reachable |= np.isfinite(distance)

    def route(self, position, current_exit=None, *, only_current=False):
        start = self.closest(position)
        if only_current:
            tables = self.tables
            if current_exit not in tables:
                return None, None, float("inf")
            if start is None or not np.isfinite(tables[current_exit][0][start]):
                start = self.diversion_start(
                    np.asarray(position), {current_exit: tables[current_exit]}
                )
        return self.route_from(start, position, self.tables, current_exit, only_current)

    def route_from(self, start, position, tables, current_exit, only_current):
        if start is None:
            return None, None, float("inf")
        scores = {
            key: entry[0][start] for key, entry in tables.items() if np.isfinite(entry[0][start])
        }
        if not scores or (only_current and current_exit not in scores):
            return None, None, float("inf")
        chosen = current_exit if only_current else min(scores, key=scores.get)
        if (
            not only_current
            and current_exit in scores
            and scores[current_exit] - scores[chosen] < max(4.0, 0.15 * scores[current_exit])
        ):
            chosen = current_exit
        predecessors = tables[chosen][1]
        path = [list(position)]
        node = start
        while node >= 0:
            path.append(self.nodes[node].tolist())
            node = predecessors[node]
        path.append(list(self.goals[chosen]))
        return chosen, path, float(scores[chosen])

    def bypass_door(self, position, door, current_exit, *, only_current=False):
        """Find a checked route around a door with no observed flow."""
        return self.bypass_doors(position, (door,), current_exit, only_current=only_current)

    def bypass_doors(self, position, blocked, current_exit, *, only_current=False):
        if blocked not in self.diversion_tables:
            active = ~np.isin(self.door_wait.owner, blocked)
            mask = csr_matrix((active, (self.rows, self.cols)), shape=self.live_graph.shape)
            graph = self.live_graph.multiply(mask).tocsr()
            saved = self.tables
            self.solve_active(graph, self.live_safe)
            self.diversion_tables[blocked] = self.tables
            self.tables = saved
        tables = self.diversion_tables[blocked]
        if only_current:
            tables = {key: table for key, table in tables.items() if key == current_exit}
        doors = [self.door_wait.doors.shape[i] for i in blocked]
        start = self.diversion_start(np.asarray(position), tables, doors)
        return self.route_from(start, position, tables, current_exit, only_current)

    def diversion_start(self, point, tables, doors=()):
        if not tables:
            return None
        distance, idx = self.tree.query(point, k=240, distance_upper_bound=1.8)
        idx = idx[np.isfinite(distance)]
        if not len(idx):
            return None
        reachable = np.logical_or.reduce([np.isfinite(cost[idx]) for cost, _ in tables.values()])
        nodes = self.nodes[idx[reachable]]
        if not len(nodes):
            return None
        legs = sh.linestrings(np.stack([np.broadcast_to(point, nodes.shape), nodes], axis=1))
        clear = sh.covers(self.connection_space, legs) & self.guard.allows([point], nodes)
        for door in doors:
            clear &= ~sh.intersects(door, legs)
        indices = idx[reachable]
        return int(indices[np.argmax(clear)]) if np.any(clear) else None

    def closest(self, position):
        closest = super().closest(position)
        if (
            closest is not None
            and self.reachable[closest]
            and self.connection_space.covers(LineString([position, self.nodes[closest]]))
            and self.guard.allows([position], self.nodes[[closest]])[0]
        ):
            return closest
        # The 17-degree rows can leave a visible isolated grid node closer
        # than the useful aisle. Try reachable nodes within steering range.
        distance, indices = self.tree.query(position, k=180, distance_upper_bound=1.65)
        indices = indices[np.isfinite(distance)]
        indices = indices[self.reachable[indices]]
        candidates = self.nodes[indices]
        if not len(candidates):
            return None
        lines = sh.linestrings(
            np.stack([np.broadcast_to(position, candidates.shape), candidates], axis=1)
        )
        clear = np.flatnonzero(
            sh.covers(self.connection_space, lines) & self.guard.allows([position], candidates)
        )
        return int(indices[clear[0]]) if len(clear) else None


class Crowd:
    def __init__(
        self,
        case,
        layout,
        fields,
        timeline,
        *,
        pair_yield=True,
        hazard_retreat=True,
        local_connector=True,
        resume_poses=False,
    ):
        self.fields, self.timeline = fields, timeline
        self.doors = Doors(case["doors"], case["exit_hold_s"], case.get("keep_exit_open", ()))
        people = layout["people"]
        starts = {p["start_time_s"] for p in people}
        if starts != {case["movement_start_s"]}:
            raise ValueError(f"Expected a common movement start, got {starts}")
        self.start_tick = round(case["movement_start_s"] / DT)
        self.position0 = np.asarray([p["position"][:2] for p in people])
        self.motion = np.full(
            (round(case["horizon_s"] / DT) + 1, len(people), 2), np.nan, dtype="f4"
        )
        self.motion[: self.start_tick + 1] = self.position0
        self.room = {n + 1: p["room"] for n, p in enumerate(people)}
        raw = shape(layout["walking"])
        self.geometry = max(sh.get_parts(raw.buffer(-0.04, join_style=2)), key=lambda g: g.area)
        sh.prepare(self.geometry)
        self.planner = PilotPlanner(self.geometry, case["goals"], spacing=0.15)
        self.exit_routing = ExitRouting(case.get("exit_transfer_fraction", 0.10))
        self.planner.routing = self.exit_routing
        self.door_wait = DoorWait(self.planner, self.doors, case["door_wait"])
        self.planner.door_wait = self.door_wait
        # Vectorized route sight lines use the pedestrian centre clearance.
        self.clear = self.geometry.buffer(-RADIUS - 0.005, join_style=2)
        self.sight = self.clear.buffer(0.006)
        sh.prepare(self.sight)
        self.motion_recovery = MotionRecovery(self.sight, self.geometry, RADIUS)
        self.deadlock_recovery = DeadlockRecovery(self.motion_recovery, self.doors, RADIUS)
        self.use_deadlock_recovery = bool(case.get("use_deadlock_recovery", True))
        self.protect_door_queues = bool(case.get("protect_door_queues", False))
        self.recovery_protected_gates = {
            self.doors.ids.index(name) for name in case.get("recovery_protected_gates", ())
        }
        self.rejoining_sight = {}
        self.short_steering = set()
        self.planner.connection_space = self.sight
        self.door_connector = LocalConnector(self.geometry.buffer(-RADIUS - 0.005))
        self.adaptive_traffic = case.get("adaptive_traffic", False)
        self.stalled_pairs = StalledPairs(self.geometry, raw, self.doors, RADIUS)
        self.door_merge = DoorMerge(self.doors, RADIUS, self.door_connector)
        # In a fire-side classroom, also serve the other verified room exit.
        # The alternative is specified for the room's vestibule because its
        # door centre can sit outside the room polygon used by the planner.
        managed_doors = set(case.get("managed_door_flow", ()))
        for room in case.get("fire_room_door_avoid", {}):
            managed_doors.update(case.get("fire_room_alternative_doors", {}).get(room, ()))
        self.door_flow = DoorFlow(
            self.doors,
            RADIUS,
            self.door_connector,
            managed_doors,
            inactive=case.get("skip_managed_door_flow", ()),
            pass_retry_s=case.get("door_flow_pass_retry_s"),
            approach_m=case.get("door_flow_approach_m"),
            landing_m=case.get("door_flow_landing_m"),
            enhance_after_s=case.get("door_flow_enhance_after_s"),
            hold_m=case.get("door_flow_hold_m"),
        )
        self.flow_holds, self.flow_targets = set(), {}
        self.portal_stall_s = case.get("managed_door_stall_s", 14.0)
        self.portal_approach = {}
        self.portal_bypass = {}
        self.recovery_targets = {}
        self.merge_holds = set()
        self.merge_leads = {}
        self.door_switches = []
        self.connecting_door = {}
        self.pair_yield = PairYield(layout, self.sight) if pair_yield else None
        self.hazard_retreat = HazardRetreat(self.planner, self.sight) if hazard_retreat else None
        self.local_connector = LocalConnector(self.sight) if local_connector else None
        self.aisle_guidance = AisleGuidance(self.sight, self.doors, RADIUS)
        self.aisle_targets = {}
        self.retreating = set()
        self.hazard_stage = {}
        self.hazard_retreat_events = []
        self.yield_targets = {}
        self.guard_stats = Counter()
        points = sh.points(self.position0)
        spawn_space = raw.buffer(-RADIUS) if resume_poses else self.clear
        good_start = sh.covers(spawn_space, points) & sh.covers(self.geometry, points)
        if not np.all(good_start):
            bad = np.flatnonzero(~good_start) + 1
            raise RuntimeError(f"Start positions outside the clearance envelope: {bad}")
        near_fire = fields.guard.fire_distance(self.position0) < fields.guard.fire_clearance
        if np.any(near_fire):
            raise ValueError(
                f"Start positions inside the configured fire clearance: {np.flatnonzero(near_fire) + 1}"
            )
        model = (
            jps.CollisionFreeSpeedModelV2()
            if self.adaptive_traffic
            else jps.CollisionFreeSpeedModel()
        )
        params = (
            jps.CollisionFreeSpeedModelV2AgentParameters
            if self.adaptive_traffic
            else jps.CollisionFreeSpeedModelAgentParameters
        )
        self.sim = jps.Simulation(model=model, geometry=self.geometry, dt=DT)
        stage = self.sim.add_direct_steering_stage()
        journey = self.sim.add_journey(jps.JourneyDescription([stage]))
        spawn_radius = np.full(len(people), RADIUS)
        if resume_poses:
            # Native insertion enforces stricter spacing than some persisted
            # motion states. Restore the original radii before the first step.
            gaps = np.linalg.norm(self.position0[:, None, :] - self.position0[None, :, :], axis=2)
            np.fill_diagonal(gaps, np.inf)
            spawn_radius = np.minimum(
                spawn_radius, sh.distance(self.geometry.boundary, points) - 0.001
            )
            spawn_radius = np.minimum(spawn_radius, gaps.min(axis=1) / 2.0 - 0.001)
        for p, radius in zip(people, spawn_radius, strict=True):
            pos = tuple(p["position"][:2])
            id_ = self.sim.add_agent(
                params(
                    position=pos,
                    journey_id=journey,
                    stage_id=stage,
                    radius=float(radius),
                    desired_speed=0.0,
                    time_gap=1.0,
                )
            )
            if id_ != p["id"]:
                raise RuntimeError("JuPedSim agent numbering mismatch")
            self.sim.agent(id_).target = pos
        if resume_poses:
            for agent in self.sim.agents():
                agent.model.radius = RADIUS
        self.path, self.target, self.goal, self.pending = {}, {}, {}, {}
        self.pending_side = {}
        self.evacuations, self.counts, self.routes = [], [], []
        self.finished = set()
        self.tick = 0
        self.max_field_lead = 0.0
        self.initial_unrouted = []
        self.initial_e2_share = case.get("initial_e2_share")
        if self.initial_e2_share is not None and not 0.0 <= self.initial_e2_share <= 1.0:
            raise ValueError("Initial E2 share must be in [0, 1]")
        self.initial_fire_buffer = case["fire_buffer"].get("inner_radius_m", 0.0)
        self.initial_exit_balance = {}
        self.reassignments = 0
        self.exit_since = {}
        self.previous_exit = {}
        self.exit_switch_events = []
        self.check_exit_opening = bool(case.get("check_exit_opening_for_transfers", False))
        # One exchange to acknowledge the request, one to make the new field available.
        self.exit_confirmation_window = 2.0 * case["exchange_s"]
        self.exit_candidate_checks = []
        self.waiting_for_exit = set()
        self.exit_capacity = []
        self.horizon = case["horizon_s"]
        self.avoiding_blocked_door = {}
        self.fire_room_options = {}
        self.screened_room_doors = set(case.get("screened_room_doors", ()))
        self.screened_room_route_events = []
        self.exit_only_doors = [
            i
            for i, d in enumerate(case["doors"])
            if d["id"] in (case.get("fire_exit_only_doors") or ())
        ]
        self.room_doors = {}
        self.room_choice = {}
        self.room_challenger = {}
        self.room_door_switches = []
        self.initial_room_demand = Counter()
        self.initial_room_doors = []
        self.committed_rooms = set(case.get("commit_room_portal", ()))
        self.rooms_with_portal_memory = self.committed_rooms | set(
            case.get("remember_room_portal", ())
        )
        self.room_voluntary_switch = set()
        edges = set(self.door_wait.owner) - {-1}
        offsets = self.doors.normal[None, :, :] * np.array([0.35, 0.55, 0.80])[:, None, None]
        positive = sh.points(self.doors.centers + offsets)
        negative = sh.points(self.doors.centers - offsets)
        for name in set(self.room.values()) & layout["room_shapes"].keys():
            area = shape(layout["room_shapes"][name])
            sh.prepare(area)
            in_positive = sh.covers(area, positive)
            straddles = in_positive != sh.covers(area, negative)
            # The room footprint may stop at its vestibule. Use the first
            # cross-section that reaches the room and a real routing edge.
            members = {
                i: 1 if in_positive[np.argmax(straddles[:, i]), i] else -1
                for i in np.flatnonzero(straddles.any(axis=0))
                if i in edges
            }
            if len(members) > 1:
                self.room_doors[name] = area, members
        for room, avoid in case.get("fire_room_door_avoid", {}).items():
            area = shape(layout["room_shapes"][room])
            sh.prepare(area)
            self.fire_room_options[room] = (area, self.doors.ids.index(avoid))
        self.goals = case["goals"]
        self.exit_clearance = {}
        for name, goal in self.goals.items():
            index = self.doors.ids.index(name)
            center = self.doors.centers[index]
            normal = self.doors.normal[index]
            depth = self.doors.depth[index] + RADIUS + 0.02
            goal_side = (np.asarray(goal) - center) @ normal
            if abs(goal_side) <= depth:
                raise ValueError(f"Exit goal does not clear its door: {name}")
            self.exit_clearance[name] = (center, np.sign(goal_side) * normal, depth)

    def agents(self):
        return [a for a in self.sim.agents() if a.id not in self.finished]

    def replan(self, agents, positions):
        t = self.tick * DT
        upcoming = np.asarray(
            [
                self.queued_door(a.id, pos) if self.adaptive_traffic else self.next_door(a, pos)
                for a, pos in zip(agents, positions)
            ],
            dtype=int,
        )
        forecast = np.asarray(
            [self.queued_door(a.id, pos, limit=6.0) for a, pos in zip(agents, positions)], dtype=int
        )
        self.door_wait.update(t, positions, upcoming, self.doors, self.fields.guard, forecast)
        self.planner.now = t
        self.planner.update(self.fields, positions)
        self.waiting_for_exit.clear()
        packet = dict(time_s=t, field_time_s=self.fields.time_s, people=[])
        population = Counter(self.goal.get(a.id) for a in agents)
        physical = self.timeline.at(t) if self.check_exit_opening else {}
        initial_routes = {}
        if self.initial_e2_share is not None and self.tick == self.start_tick:
            initial_routes = self.balance_initial_e2(agents, positions)
        for a, pos, previous_door in zip(agents, positions, upcoming, strict=True):
            old = self.goal.get(a.id)
            if a.id in initial_routes:
                chosen, path, cost = initial_routes[a.id]
            else:
                chosen, path, cost = self.planner.route(pos.tolist(), old)
            restriction = self.fire_room_options.get(self.room[a.id])
            chose_room_bypass = False
            if restriction and restriction[0].covers(Point(pos)):
                use_checked_door = self.room[
                    a.id
                ] in self.screened_room_doors and self.checked_room_departure(path, restriction[1])
                if use_checked_door:
                    self.screened_room_route_events.append(
                        dict(
                            time_s=t,
                            person_id=a.id,
                            door=self.doors.ids[restriction[1]],
                            exit=chosen,
                        )
                    )
                else:
                    alternative = self.planner.bypass_door(pos, restriction[1], old)
                    if alternative[0]:
                        chosen, path, cost = alternative
                        chose_room_bypass = True
            avoid, until = self.avoiding_blocked_door.get(a.id, (-1, 0.0))
            if avoid < 0 or t >= until:
                avoid = (
                    previous_door
                    if previous_door >= 0 and self.door_wait.stalled[previous_door]
                    else -1
                )
            if avoid >= 0 and chosen and not chose_room_bypass:
                alternate = self.planner.bypass_door(pos, avoid, chosen, only_current=True)
                if alternate[0] and alternate[2] <= cost + 6.0:
                    chosen, path, cost = alternate
                    self.avoiding_blocked_door[a.id] = (avoid, until if until > t else t + 8.0)
            switch_reason = "cost_advantage"
            held_cost = None
            candidate_cost = cost if chosen else None
            if old and old != chosen:
                held = (
                    self.planner.bypass_door(pos, restriction[1], old, only_current=True)
                    if chose_room_bypass
                    else self.planner.route(pos.tolist(), old, only_current=True)
                )
                if not held[0] and not chosen:
                    previous = self.checked_previous_route(a.id, pos, old)
                    if previous is not None:
                        held = previous
                if held[0]:
                    held_cost = held[2]
                    eligible = bool(chosen)
                    if eligible and self.check_exit_opening:
                        adjusted = self.checked_transfer_cost(
                            t, a.id, chosen, path, cost, physical[chosen][0]
                        )
                        eligible = adjusted is not None
                        if eligible:
                            candidate_cost = cost = adjusted
                    returning = self.previous_exit.get(a.id) == chosen
                    enough = eligible and self.exit_routing.discretionary(
                        a.id,
                        old,
                        chosen,
                        t,
                        self.exit_since.get(a.id, t),
                        returning,
                        held_cost,
                        cost,
                        population[old],
                    )
                    if not eligible:
                        self.exit_routing.kept(a.id)
                    if not enough:
                        chosen, path, cost = held
                else:
                    switch_reason = "route_unavailable"
                    local = self.fields.sample([pos])
                    can_wait = (
                        tenable(local["temperature_C"][0], local["visibility_m"][0])
                        and self.fields.guard.buffer_cost_at([pos])[0] <= 1e-8
                    )
                    hard = self.exit_routing.exit_states.get(old) == "unavailable"
                    if not self.exit_routing.confirm_loss(a.id, t, can_wait, hard):
                        self.waiting_for_exit.add(a.id)
                        continue
            else:
                self.exit_routing.kept(a.id)
            # A stalled room portal remains excluded until the occupant leaves it.
            if chosen and old and chosen != old and a.id not in self.portal_bypass:
                if self.room[a.id] not in self.rooms_with_portal_memory:
                    self.room_choice.pop(a.id, None)
                self.room_challenger.pop(a.id, None)
                self.portal_approach.pop(a.id, None)
                self.portal_bypass.pop(a.id, None)
            if path:
                stair_before_room_check = chosen
                chosen, path, cost = self.hold_room_door(a.id, pos, (chosen, path, cost), t)
                if old and chosen != stair_before_room_check:
                    switch_reason = "room_portal_stalled"
            if not chosen and self.tick == self.start_tick:
                self.initial_unrouted.append(a.id)
            if chosen and old and old != chosen:
                self.reassignments += 1
                self.aisle_guidance.active.pop(a.id, None)
                self.aisle_targets.pop(a.id, None)
                self.previous_exit[a.id] = old
                self.exit_switch_events.append(
                    dict(
                        time_s=t,
                        person_id=a.id,
                        old=old,
                        new=chosen,
                        reason=switch_reason,
                        old_cost_s=held_cost,
                        candidate_cost_s=candidate_cost,
                        selected_path_cost_s=cost,
                    )
                )
                self.exit_routing.switched(a.id, old, t, switch_reason == "cost_advantage")
            if chosen and old != chosen:
                self.exit_since[a.id] = self.tick * DT
            if chosen != old:
                population[old] -= 1
                population[chosen] += 1
            self.goal[a.id] = chosen
            self.path[a.id] = np.asarray(path) if path else None
            self.pending[a.id] = []
            self.pending_side[a.id] = {}
            if path:
                line = LineString(path)
                lo, bb, hi, tt = line.bounds
                relevant = np.flatnonzero(
                    (self.doors.centers[:, 0] >= lo - 1)
                    & (self.doors.centers[:, 0] <= hi + 1)
                    & (self.doors.centers[:, 1] >= bb - 1)
                    & (self.doors.centers[:, 1] <= tt + 1)
                )
                hits = self.path_doors(line, relevant)
                self.pending[a.id] = [n for _, n in hits]
                for at, n in hits:
                    beyond = np.asarray(line.interpolate(at + 0.36).coords[0])
                    outlet_side = np.sign((beyond - self.doors.centers[n]) @ self.doors.normal[n])
                    if outlet_side:
                        self.pending_side[a.id][n] = outlet_side
                if (
                    self.adaptive_traffic
                    and previous_door >= 0
                    and self.door_wait.stalled[previous_door]
                ):
                    alternative = self.queued_door(a.id, pos, limit=12.0)
                    if alternative >= 0 and alternative != previous_door:
                        self.door_switches.append(
                            dict(
                                time_s=self.tick * DT,
                                person_id=a.id,
                                from_door=self.doors.ids[previous_door],
                                to_door=self.doors.ids[alternative],
                            )
                        )
                packet["people"].append(
                    dict(
                        id=a.id,
                        exit=chosen,
                        cost_s=round(cost, 3),
                        path=list(line.simplify(0.10).coords),
                    )
                )
        self.routes.append(packet)
        if not self.exit_capacity or t - self.exit_capacity[-1]["time_s"] >= 5.0:
            self.record_exit_capacity(t, agents, packet)

    def balance_initial_e2(self, agents, positions):
        """Add bounded initial E2 assignments with checked alternate routes."""
        existing = Counter()
        eligible = []
        guard = self.fields.guard
        for agent, point in zip(agents, positions, strict=True):
            initial = self.planner.route(point.tolist())
            existing[initial[0]] += 1
            if initial[0] != "E1" or self.room[agent.id] in self.fire_room_options:
                continue
            alternative = self.planner.route(point.tolist(), "E2", only_current=True)
            if not alternative[1]:
                continue
            leg = np.asarray(alternative[1])
            if LineString(leg).distance(
                guard.fire_footprint
            ) < self.initial_fire_buffer or not np.all(guard.allows(leg[:-1], leg[1:])):
                continue
            eligible.append((alternative[2] - initial[2], agent.id, alternative))
        target = int(self.initial_e2_share * len(agents))
        eligible.sort(key=lambda item: (item[0], item[1]))
        added = {person: route for _, person, route in eligible[: max(0, target - existing["E2"])]}
        self.initial_exit_balance = dict(
            original_E2=existing["E2"],
            target_E2=target,
            eligible=len(eligible),
            moved_to_E2=list(added),
        )
        return added

    def checked_room_departure(self, path, door):
        if not path:
            return False
        leg = np.asarray(path)
        line = LineString(leg)
        guard = self.fields.guard
        return (
            line.intersects(self.doors.shape[door])
            and line.distance(guard.fire_footprint) >= self.initial_fire_buffer
            and np.all(guard.allows(leg[:-1], leg[1:]))
        )

    def checked_transfer_cost(self, t, person, exit_id, path, cost, opened):
        """Score a voluntary transfer with the physical service state known now."""
        door = self.doors.ids.index(exit_id)
        leg = np.asarray(path)
        line = LineString(leg)
        distance = line.project(Point(self.doors.centers[door]))
        arrival = t + distance / 1.2
        requested_at = self.doors.requested_since[door]
        wait = opening_wait(t, arrival, opened, requested_at, self.exit_confirmation_window)
        if wait is None:
            reason = "opening_unconfirmed"
        elif not line.intersects(self.doors.shape[door]) or not np.all(
            self.fields.guard.allows(leg[:-1], leg[1:])
        ):
            reason = "approach_unusable"
        else:
            reason = "candidate_scored"
        self.exit_candidate_checks.append(
            dict(
                time_s=t,
                person_id=person,
                exit=exit_id,
                open=bool(opened),
                request_started_s=float(requested_at) if np.isfinite(requested_at) else None,
                earliest_arrival_s=round(arrival, 3),
                opening_wait_s=wait,
                route_cost_s=cost,
                reason=reason,
            )
        )
        return cost + wait if reason == "candidate_scored" else None

    def checked_previous_route(self, id_, pos, goal):
        """Retain a still-safe route when current pose cannot connect to the graph."""
        path = self.path.get(id_)
        if path is None or goal not in self.planner.active_sinks:
            return None
        closest = np.argmin(np.linalg.norm(path[:23] - pos, axis=1))
        path = path[closest:]
        entry = LineString([pos, path[0]])
        if not self.motion_recovery.checked_entry(entry, Point(pos)):
            return None
        remaining = np.vstack([pos, path])
        guard = self.fields.guard
        if not np.all(guard.allows(remaining[:-1], remaining[1:])):
            return None
        seconds = np.linalg.norm(np.diff(remaining, axis=0), axis=1).sum() / 1.2
        self.guard_stats["reused_checked_routes"] += 1
        return goal, remaining.tolist(), float(seconds)

    def record_exit_capacity(self, t, agents, packet):
        assigned = Counter(p["exit"] for p in packet["people"])
        remaining_time = max(0.0, self.horizon - t)
        flow = {}
        physical = self.timeline.at(t)
        for name in self.goals:
            door = self.doors.ids.index(name)
            flow[name] = dict(
                state=self.exit_routing.exit_states[name],
                planned_people=assigned[name],
                open=physical[name][0],
                estimated_people_s=float(self.door_wait.effective_flow[door]),
                nominal_people_s=float(self.door_wait.capacity[door]),
            )
        active = [d for d in flow.values() if d["state"] == "available" and d["planned_people"]]
        observed_budget = remaining_time * sum(d["estimated_people_s"] for d in active)
        nominal_budget = remaining_time * sum(d["nominal_people_s"] for d in active)
        self.exit_capacity.append(
            dict(
                time_s=t,
                remaining=len(agents),
                without_fresh_path=len(agents) - sum(assigned.values()),
                exits=flow,
                estimated_door_throughput_budget=observed_budget,
                nominal_door_throughput_budget=nominal_budget,
                estimated_capacity_shortfall=bool(len(agents) > observed_budget),
                nominal_capacity_shortfall=bool(len(agents) > nominal_budget),
            )
        )

    def path_doors(self, line, doors):
        return sorted(
            (line.project(line.intersection(self.doors.shape[n]).centroid), int(n))
            for n in doors
            if line.intersects(self.doors.shape[n])
        )

    def hold_room_door(self, id_, pos, candidate, t):
        """Commit to the room portal separately from the destination stair."""
        name = self.room[id_]
        room = self.room_doors.get(name)
        committed = name in self.committed_rooms
        previous = self.room_choice.get(id_)
        in_room = room is not None and room[0].covers(Point(pos))
        on_room_side = False
        if previous and room:
            for index in {previous[0], self.portal_bypass.get(id_, previous[0])}:
                offset = pos - self.doors.centers[index]
                if (
                    np.linalg.norm(offset) <= 1.5
                    and (offset @ self.doors.normal[index]) * room[1][index] > 0.0
                ):
                    on_room_side = True
                    break
        if not (in_room or on_room_side):
            if name not in self.rooms_with_portal_memory:
                self.room_choice.pop(id_, None)
            self.room_challenger.pop(id_, None)
            self.portal_approach.pop(id_, None)
            self.portal_bypass.pop(id_, None)
            if committed and room and id_ in self.room_choice:
                line = LineString(candidate[1])
                if line.intersects(room[0]) and self.path_doors(line, room[1]):
                    bypass = self.planner.bypass_doors(
                        pos, room[1], candidate[0], only_current=True
                    )
                    if bypass[1]:
                        return bypass
            return candidate
        doors = room[1]
        hits = self.path_doors(LineString(candidate[1]), doors)
        if not hits:
            return candidate
        proposed = hits[0][1]
        if previous is None and self.tick == self.start_tick:
            proposed, candidate = self.choose_initial_room_door(
                name, id_, pos, doors, proposed, candidate
            )
        current, since = self.room_choice.setdefault(id_, (proposed, t))
        redirected = None
        if not committed:
            redirected = self.redirect_stalled_portal(id_, pos, t, current, room[1], candidate[0])
        if redirected is not None:
            return redirected
        if proposed == current:
            self.room_challenger.pop(id_, None)
            return candidate
        blocked = tuple(n for n in doors if n != current)
        held = self.planner.bypass_doors(pos, blocked, candidate[0], only_current=True)
        if not held[1]:
            reason = "lost_path"
        else:
            waiting = np.linalg.norm(pos - self.doors.centers[current]) <= 2.0
            stalled = self.door_wait.stalled[current]
            advantage = held[2] - candidate[2]
            if committed:
                useful = (
                    not waiting
                    and id_ not in self.room_voluntary_switch
                    and advantage >= max(6.0, 0.20 * held[2])
                )
            else:
                useful = (not waiting or stalled) and advantage >= max(6.0, 0.20 * held[2])
            if not useful:
                self.room_challenger.pop(id_, None)
                return held
            challenger, first = self.room_challenger.get(id_, (None, t))
            first = first if challenger == proposed else t
            self.room_challenger[id_] = proposed, first
            if t - since < 14.0 or t - first < 6.0:
                return held
            reason = "stalled_queue" if stalled else "persistent_advantage"
            if committed:
                self.room_voluntary_switch.add(id_)
        self.room_choice[id_] = proposed, t
        self.room_challenger.pop(id_, None)
        self.room_door_switches.append(
            dict(
                time_s=t,
                person_id=id_,
                room=self.room[id_],
                reason=reason,
                from_door=self.doors.ids[current],
                to_door=self.doors.ids[proposed],
            )
        )
        return candidate

    def choose_initial_room_door(self, room, id_, pos, doors, proposed, candidate):
        def score(index, route):
            return route[2] + self.initial_room_demand[room, index] / self.door_wait.capacity[index]

        selected, best = proposed, candidate
        for index in doors:
            if index == proposed:
                continue
            blocked = tuple(n for n in doors if n != index)
            # A room's other door may connect naturally to a different stair.
            route = self.planner.bypass_doors(pos, blocked, None)
            if not route[1] or score(index, route) >= score(selected, best):
                continue
            hits = self.path_doors(LineString(route[1]), doors)
            if hits and hits[0][1] == index:
                selected, best = index, route
        self.initial_room_demand[room, selected] += 1
        self.initial_room_doors.append(
            dict(person_id=id_, room=room, door=self.doors.ids[selected])
        )
        return selected, best

    def redirect_stalled_portal(self, id_, pos, t, current, room_doors, chosen_exit):
        """Use a safe alternate portal after an approach makes no forward progress."""
        avoid = self.portal_bypass.get(id_)
        if avoid is None:
            offset = pos - self.doors.centers[current]
            distance = np.linalg.norm(offset)
            if distance > 2.2:
                self.portal_approach.pop(id_, None)
                return None
            if distance > 1.5 and id_ not in self.portal_approach:
                return None
            depth = abs(offset @ self.doors.normal[current])
            prior, best, last = self.portal_approach.get(id_, (current, depth, t))
            if prior != current or depth < best - 0.13:
                best, last = depth, t
            self.portal_approach[id_] = (current, best, last)
            transfer = self.door_flow.moves.get(current)
            if (
                not self.door_wait.stalled[current]
                or t - last < self.portal_stall_s
                or (transfer and transfer.person == id_ and transfer.action == "pass")
            ):
                return None
            avoid = current
        blocked = tuple(n for n in room_doors if n == avoid or self.door_wait.stalled[n])
        if len(blocked) == len(room_doors):
            return None
        alternate = self.planner.bypass_doors(pos, blocked, chosen_exit)
        hits = self.path_doors(LineString(alternate[1]), room_doors) if alternate[1] else []
        if not hits or hits[0][1] in blocked:
            self.portal_bypass.pop(id_, None)
            return None
        replacement = hits[0][1]
        if id_ not in self.portal_bypass:
            self.portal_bypass[id_] = avoid
            self.portal_approach.pop(id_, None)
            self.room_choice[id_] = replacement, t
            self.room_challenger.pop(id_, None)
            self.room_door_switches.append(
                dict(
                    time_s=t,
                    person_id=id_,
                    room=self.room[id_],
                    reason="no_progress_at_door",
                    from_door=self.doors.ids[avoid],
                    to_door=self.doors.ids[replacement],
                )
            )
        return alternate

    def record_hazard_stage(self, id_, stage, pos, temp, vis, target=None):
        if self.hazard_stage.get(id_) == stage:
            return
        self.hazard_stage[id_] = stage
        self.hazard_retreat_events.append(
            dict(
                time_s=round(self.tick * DT, 3),
                person_id=int(id_),
                stage=stage,
                position=np.asarray(pos).tolist(),
                temperature_c=round(temp, 3),
                visibility_m=round(vis, 3),
                target=np.asarray(target).tolist() if target is not None else None,
            )
        )

    def choose_target(self, id_, pos, local_hazard=None):
        self.short_steering.discard(id_)
        if self.hazard_retreat:
            if local_hazard is None:
                now = self.fields.sample([pos])
                local_hazard = now["temperature_C"][0], now["visibility_m"][0]
            temp, vis = map(float, local_hazard)
            if np.isfinite(temp) and np.isfinite(vis) and not tenable(temp, vis):
                if self.local_connector:
                    self.local_connector.stop(id_, self.tick * DT, "hazard", pos)
                if self.door_connector:
                    self.door_connector.stop(id_, self.tick * DT, "hazard", pos)
                    self.connecting_door.pop(id_, None)
                retreat = self.hazard_retreat.choose(id_, np.asarray(pos), temp, vis, self.fields)
                if retreat is not None:
                    self.retreating.add(id_)
                    self.record_hazard_stage(id_, "retreating", pos, temp, vis, retreat)
                    return retreat
                self.retreating.discard(id_)
                self.record_hazard_stage(id_, "waiting_for_connector", pos, temp, vis)
                return pos
            if id_ in self.hazard_stage and tenable(temp, vis):
                self.record_hazard_stage(id_, "clear", pos, temp, vis)
            if id_ in self.hazard_retreat.targets:
                continued = self.hazard_retreat.finish_connector(id_, np.asarray(pos), self.fields)
                if continued is not None:
                    return continued
                self.hazard_retreat.targets.pop(id_, None)
                goal, path = self.hazard_retreat.join(
                    np.asarray(pos), self.fields, self.goal.get(id_)
                )
                if path is None:
                    self.path[id_] = None
                else:
                    self.goal[id_] = goal
                    self.path[id_] = path
            self.retreating.discard(id_)
        if id_ in self.waiting_for_exit:
            return pos
        guard = self.fields.guard
        rejoin = self.rejoining_sight.get(id_)
        if rejoin is not None:
            if (
                np.linalg.norm(rejoin - pos) > 0.045
                and guard.allows([pos], [rejoin])[0]
                and self.motion_recovery.checked_entry(LineString([pos, rejoin]), Point(pos))
            ):
                return rejoin
            self.rejoining_sight.pop(id_)
        rejoin = self.motion_recovery.rejoin(pos, guard)
        if rejoin is not None:
            self.rejoining_sight[id_] = rejoin
            self.motion_recovery.events.append(
                dict(
                    time_s=self.tick * DT,
                    person_id=int(id_),
                    position=pos.tolist(),
                    target=rejoin.tolist(),
                    reason="rejoin_planner_envelope",
                )
            )
            return rejoin
        if self.local_connector:
            next_target = self.local_connector.next(id_, self.tick * DT, pos, self.fields)
            if next_target is not None:
                return next_target
        if self.door_connector:
            next_target = self.door_target(id_, pos)
            if next_target is not None:
                return next_target
        path = self.path.get(id_)
        if path is None or len(path) == 0:
            return pos
        distances = np.linalg.norm(path[:23] - pos, axis=1)
        closest = int(np.argmin(distances))
        path = path[closest:]
        self.path[id_] = path
        distances = np.linalg.norm(path[:23] - pos, axis=1)
        ahead = np.flatnonzero(distances <= 1.65)
        candidates = path[ahead]
        if not len(candidates):
            return pos
        lines = sh.linestrings(
            np.stack([np.broadcast_to(pos, candidates.shape), candidates], axis=1)
        )
        visible = sh.covers(self.sight, lines)
        selected = np.flatnonzero(visible & (distances[ahead] > 0.025))
        if len(selected):
            options = candidates[selected]
            guard = self.fields.guard
            clear, in_buffer = guard.check(guard.trace([pos], options))
            clear &= ~guard.blocks_door_approach([pos], options)
            clear &= ~guard.blocks_fire([pos], options)
            self.guard_stats["rejected_steering_segments"] += int((~clear).sum())
            allowed = np.flatnonzero(clear)
            if len(allowed):
                if in_buffer[allowed[-1]] <= 1e-12:
                    return options[allowed[-1]]
                # Compare the same distance-weighted fire penalty along a
                # steering shortcut and the planned edges to that node.
                route_index = ahead[selected]
                ends = path[: route_index[-1] + 1]
                starts = np.vstack((pos, ends[:-1]))
                _, buffered_edges = guard.check(guard.trace(starts, ends))
                route_buffer = np.cumsum(buffered_edges * np.linalg.norm(ends - starts, axis=1))
                shortcut_buffer = in_buffer * distances[route_index]
                compatible = np.flatnonzero(
                    clear & (shortcut_buffer <= route_buffer[route_index] + 0.02)
                )
                return options[compatible[-1] if len(compatible) else allowed[0]]
        # A nearby graph attachment can be the only way around a seat corner.
        # Approach it precisely before steering toward its forward neighbor.
        near = np.flatnonzero(visible & (distances[ahead] > 0.001) & (distances[ahead] <= 0.025))
        for i in near[::-1]:
            k = ahead[i]
            if k + 1 >= len(path):
                continue
            waypoints = np.array([pos, path[k], path[k + 1]])
            legs = sh.linestrings(np.stack((waypoints[:-1], waypoints[1:]), axis=1))
            if np.all(sh.covers(self.sight, legs)) and np.all(
                guard.allows(waypoints[:-1], waypoints[1:])
            ):
                self.short_steering.add(id_)
                return path[k]
        if self.local_connector:
            bypass = self.local_connector.start(
                id_, self.tick * DT, np.asarray(pos), candidates[:8], self.fields
            )
            if bypass is not None:
                return bypass
        return pos

    def nearby_planned_door(self, id_, pos):
        for door in self.pending.get(id_, ()):
            side = self.pending_side[id_].get(door, 0.0)
            offset = pos - self.doors.centers[door]
            if (
                np.linalg.norm(offset) < 1.35
                and side * (offset @ self.doors.normal[door]) < -0.02
                and abs(offset @ self.doors.tangent[door]) < self.doors.width[door] + 0.6
            ):
                return door
        return -1

    def door_target(self, id_, pos):
        connector = self.door_connector
        t = self.tick * DT
        locked = self.connecting_door.get(id_)
        if locked is not None and locked not in self.pending.get(id_, ()):
            connector.stop(id_, t, "route_changed", pos)
        target = connector.next(id_, t, pos, self.fields)
        if target is not None:
            return target
        self.connecting_door.pop(id_, None)
        if (
            self.tick < self.start_tick + 50
            or np.linalg.norm(pos - self.motion[self.tick - 50, id_ - 1]) >= 0.09
        ):
            return None
        door = self.nearby_planned_door(id_, pos)
        if door < 0:
            return None
        center = self.doors.centers[door]
        side = self.pending_side[id_][door]
        # A person beside the jamb can align with one of the lanes through
        # the aperture before turning toward the corridor.
        lane_offset = min(0.22, max(0.0, self.doors.width[door] - RADIUS - 0.025))
        offsets = np.array([-lane_offset, 0.0, lane_offset])[:, None] * self.doors.tangent[door]
        goals = center + offsets + side * (self.doors.depth[door] + 0.34) * self.doors.normal[door]
        approaches = (
            center + offsets - side * (self.doors.depth[door] + 0.32) * self.doors.normal[door]
        )
        for i in np.argsort(np.linalg.norm(pos - goals, axis=1)):
            goal = goals[i]
            if door in self.door_flow.managed:
                target = connector.start_via(id_, t, pos, approaches[i], goal, self.fields)
                if target is None:
                    target = connector.start_direct(id_, t, pos, goal, self.fields)
            else:
                target = connector.start(id_, t, pos, [goal], self.fields, direct=True)
            if target is None:
                target = connector.start_via(id_, t, pos, approaches[i], goal, self.fields)
            if target is not None:
                self.connecting_door[id_] = door
                connector.events[-1]["door"] = self.doors.ids[door]
                return target
        return None

    def next_door(self, a, pos, horizon=2.5):
        # As the body moves past one aperture, remove it from the current route's gates.
        for d in self.pending.get(a.id, ()):
            target = self.target.get(a.id, pos)
            delta = pos - self.doors.centers[d]
            side = delta @ self.doors.normal[d]
            target_side = (target - self.doors.centers[d]) @ self.doors.normal[d]
            if abs(side) < horizon and (
                side * target_side <= 0 or abs(target_side) < abs(side) - 0.015
            ):
                if abs(delta @ self.doors.tangent[d]) < self.doors.width[d] + 0.75:
                    return d
        return -1

    def queued_door(self, id_, pos, limit=2.5, *, door_limits=None):
        for door in self.pending.get(id_, ()):
            direction = self.pending_side[id_].get(door, 0.0)
            offset = pos - self.doors.centers[door]
            if not direction or direction * (offset @ self.doors.normal[door]) >= 0.02:
                continue
            reach = door_limits.get(door, limit) if door_limits else limit
            return door if np.linalg.norm(offset) <= reach else -1
        return -1

    def door_queue_exclusions(self, ids, pos):
        doors = np.asarray([self.queued_door(id_, xy) for id_, xy in zip(ids, pos, strict=True)])
        followers = set()
        for door in set(doors) - {-1}:
            rows = np.flatnonzero(doors == door)
            depth = (pos[rows] - self.doors.centers[door]) @ self.doors.normal[door]
            for side in (depth < 0.0, depth > 0.0):
                if side.sum() < 2:
                    continue
                distance = abs(depth[side])
                if door in self.recovery_protected_gates:
                    followers.update(ids[rows[side]])
                elif self.protect_door_queues:
                    behind = rows[side][distance > distance.min() + 0.10]
                    followers.update(ids[behind])
        return followers

    def advance(self, clock, writer, *, recorded_doors=False, stop_when_empty=False):
        while (self.tick + 1) * DT <= clock + 1e-7:
            t = self.tick * DT
            if not self.fields.refresh(t):
                raise RuntimeError("Initial FDS fields missing")
            self.max_field_lead = max(self.max_field_lead, self.fields.time_s - t)
            if self.max_field_lead > 1e-6:
                raise RuntimeError("Noncausal FDS field used")
            agents = self.agents()
            if not agents:
                if stop_when_empty:
                    return
                self.tick = int((clock + 1e-7) / DT)
                if self.tick % 25 == 0:
                    self.counts.append(
                        dict(time_s=self.tick * DT, remaining=0, evacuated=len(self.finished))
                    )
                continue
            ids = np.array([a.id for a in agents], dtype=int)
            pos = np.asarray([a.position for a in agents])
            if self.tick < self.start_tick:
                if self.tick % 25 == 0:
                    self.record(writer, ids, pos, np.zeros(len(ids)), self.fields.sample(pos))
                self.tick += 1
                continue
            if (self.tick - self.start_tick) % 50 == 0:
                self.replan(agents, pos)
            sampled = self.fields.sample(pos)
            guard = self.fields.guard
            physical = self.timeline.at(t)
            # A panel can be traversed only with a request, physical
            # confirmation and a causal sliced frame at/after the change.
            opened = np.array(
                [
                    open_
                    and (recorded_doors or self.doors.request[n])
                    and self.fields.time_s >= stamp - 1e-6
                    for n, (open_, stamp) in enumerate(physical.values())
                ]
            )
            frame_changed = getattr(self, "checked_guard_frame", None) != guard.frame
            if self.tick % 5 == 0 or frame_changed:
                self.checked_guard_frame = guard.frame
                for id_, xy, temp, vis in zip(
                    ids, pos, sampled["temperature_C"], sampled["visibility_m"], strict=True
                ):
                    self.target[id_] = self.choose_target(id_, xy, (temp, vis))
                if self.pair_yield and self.tick >= self.start_tick + 50:
                    previous = self.motion[self.tick - 50, ids - 1]
                    near_doors = np.array(
                        [
                            self.nearby_planned_door(id_, xy) if self.door_connector else -1
                            for id_, xy in zip(ids, pos, strict=True)
                        ]
                    )
                    self.yield_targets = self.pair_yield.update(
                        t,
                        ids,
                        pos,
                        previous,
                        self.target,
                        self.fields,
                        near_doors,
                        self.recovery_targets,
                    )
                if self.adaptive_traffic:
                    safe_now = tenable(sampled["temperature_C"], sampled["visibility_m"])
                    excluded = set(ids[~safe_now]) | set(self.yield_targets) | self.retreating
                    if self.tick >= self.start_tick + 200:
                        previous = self.motion[self.tick - 200, ids - 1]
                        self.recovery_targets = self.stalled_pairs.update(
                            t, ids, pos, previous, safe_now, excluded, self.fields, self.target
                        )
                    approaches = np.array(
                        [self.queued_door(id_, xy) for id_, xy in zip(ids, pos, strict=True)]
                    )
                    sides = np.array(
                        [
                            self.pending_side.get(id_, {}).get(door, 0.0)
                            for id_, door in zip(ids, approaches, strict=True)
                        ]
                    )
                    unavailable = excluded | self.recovery_targets.keys() | self.waiting_for_exit
                    if self.door_flow.managed and self.tick >= self.start_tick + 100:
                        earlier = self.motion[self.tick - 100, ids - 1]
                        still = np.linalg.norm(pos - earlier, axis=1) < 0.20
                        flow_approaches, flow_sides = approaches, sides
                        if any(reach > 2.5 for reach in self.door_flow.approach_m.values()):
                            flow_approaches = np.array(
                                [
                                    self.queued_door(id_, xy, door_limits=self.door_flow.approach_m)
                                    for id_, xy in zip(ids, pos, strict=True)
                                ]
                            )
                            flow_sides = np.array(
                                [
                                    self.pending_side.get(id_, {}).get(door, 0.0)
                                    for id_, door in zip(ids, flow_approaches, strict=True)
                                ]
                            )
                        self.flow_holds, self.flow_targets = self.door_flow.update(
                            t,
                            ids,
                            pos,
                            flow_approaches,
                            flow_sides,
                            self.door_wait,
                            self.fields,
                            unavailable,
                            physical,
                            still,
                            self.target,
                        )
                        managed = np.isin(approaches, list(self.door_flow.managed))
                        approaches[managed] = -1
                    self.merge_holds, self.merge_leads = self.door_merge.update(
                        t,
                        ids,
                        pos,
                        approaches,
                        sides,
                        self.door_wait,
                        self.fields,
                        unavailable | self.flow_targets.keys(),
                        physical,
                    )
                    if self.tick >= self.start_tick + 200:
                        history = self.motion[self.tick - 200 : self.tick : 50, ids - 1]
                        self.aisle_targets = self.aisle_guidance.update(
                            t,
                            ids,
                            pos,
                            history,
                            self.path,
                            self.fields,
                            unavailable
                            | self.flow_holds
                            | self.flow_targets.keys()
                            | self.merge_holds
                            | self.merge_leads.keys(),
                            opened,
                        )
            target = np.asarray(
                [
                    self.target[id_]
                    if id_ in self.retreating or id_ in self.rejoining_sight
                    else self.flow_targets.get(
                        id_,
                        self.recovery_targets.get(
                            id_,
                            self.yield_targets.get(
                                id_,
                                self.merge_leads.get(
                                    id_, self.aisle_targets.get(id_, self.target[id_])
                                ),
                            ),
                        ),
                    )
                    for id_ in ids
                ]
            )
            reserved = (
                self.waiting_for_exit
                | self.retreating
                | self.merge_holds
                | self.flow_holds
                | self.flow_targets.keys()
                | self.merge_leads.keys()
                | self.rejoining_sight.keys()
            )
            recovery_blocked = np.isin(ids, list(reserved)) | ~tenable(
                sampled["temperature_C"], sampled["visibility_m"]
            )
            if self.tick % 5 == 0 and self.tick >= self.start_tick + 10:
                history = self.motion[self.tick - 10 : self.tick + 1, ids - 1]
                self.motion_recovery.update(t, ids, pos, history, target, recovery_blocked, guard)
            correcting = (
                np.array([id_ in self.motion_recovery.targets for id_ in ids]) & ~recovery_blocked
            )
            for row in np.flatnonzero(correcting):
                target[row] = self.motion_recovery.targets[ids[row]]
            paused = self.waiting_for_exit | self.retreating | self.merge_holds | self.flow_holds
            paused |= self.flow_targets.keys() | self.merge_leads.keys()
            safe_now = tenable(sampled["temperature_C"], sampled["visibility_m"])
            if (
                self.use_deadlock_recovery
                and self.adaptive_traffic
                and self.tick % 25 == 0
                and self.tick >= self.start_tick + 300
            ):
                history = self.motion[self.tick - 300 : self.tick + 1 : 50, ids - 1]
                queued = (
                    self.door_queue_exclusions(ids, pos)
                    if self.protect_door_queues or self.recovery_protected_gates
                    else set()
                )
                self.deadlock_recovery.update(
                    t,
                    ids,
                    pos,
                    history,
                    self.path,
                    target,
                    paused | set(ids[~safe_now]),
                    guard,
                    opened,
                    queued=queued,
                )
            recovery_moves = self.deadlock_recovery.moves
            recovering_contact = (
                np.array([id_ in recovery_moves and id_ not in paused for id_ in ids]) & safe_now
            )
            departing_fire = np.zeros(len(ids), dtype=bool)
            for row in np.flatnonzero(recovering_contact):
                move = self.deadlock_recovery.moves[ids[row]]
                target[row] = move.target
                departing_fire[row] = move.outward_fire
            releases = guard.gate_departures(pos, self.sight) if self.exit_only_doors else {}
            released = np.zeros(len(ids), dtype=bool)
            for n, (waypoint, _) in releases.items():
                target[n] = waypoint
                released[n] = True
            self.guard_stats["fire_gate_departure_steps"] += int(released.sum())
            fire_target = guard.blocks_fire(pos, target)
            target[fire_target] = pos[fire_target]
            speed = 1.2 * np.clip(sampled["visibility_m"] / 10, 0.2, 1.0)
            speed[~np.isfinite(speed)] = 0
            yielding = np.isin(ids, list(self.yield_targets.keys() | self.recovery_targets.keys()))
            speed[yielding] = np.minimum(speed[yielding], 0.65)
            recovering = np.isin(ids, list(self.recovery_targets))
            aisle_guided = np.isin(ids, list(self.aisle_targets))
            rejoining = np.isin(ids, list(self.rejoining_sight.keys() - self.retreating))
            speed[aisle_guided] = np.minimum(speed[aisle_guided], 0.75)
            speed[correcting] = np.minimum(speed[correcting], 0.50)
            speed[rejoining] = np.minimum(speed[rejoining], 0.50)
            speed[recovering_contact] = np.minimum(speed[recovering_contact], 0.50)
            # Apply directed steering to the short attachment only when no
            # higher-priority controller replaced its checked target.
            short = (
                self.short_steering
                - reserved
                - self.recovery_targets.keys()
                - self.yield_targets.keys()
                - self.aisle_targets.keys()
            )
            guided = (
                recovering_contact
                | correcting
                | rejoining
                | recovering
                | released
                | aisle_guided
                | np.isin(ids, list(self.merge_leads.keys() | self.flow_targets.keys() | short))
            )
            target_distance = np.linalg.norm(target - pos, axis=1)
            waiting = np.isin(ids, list(self.merge_holds | self.flow_holds)) | (
                recovering & (target_distance < 0.055)
            )
            waiting |= np.isin(ids, list(self.waiting_for_exit)) & ~recovering
            speed[waiting & ~released & ~np.isin(ids, list(self.retreating))] = 0.0
            # Limit every steering command as it approaches its target.
            speed = np.minimum(speed, target_distance / 0.12)
            if np.any(~opened):
                # Compute distance to each closed IFC leaf, with a 6 cm stand-off.
                gaps = np.where(opened, np.inf, self.doors.distance(pos))
                for n, (_, gate) in releases.items():
                    # The reserved step only travels away from this leaf.
                    gaps[n, self.exit_only_doors[gate]] = np.inf
                gap = np.min(gaps, axis=1) - RADIUS - 0.06
                speed = np.minimum(speed, np.maximum(0, gap) / DT)
            temp, vis = sampled["temperature_C"], sampled["visibility_m"]
            retreating = np.isin(ids, list(self.retreating))
            limited = guard.limit_speed(pos, speed, temp, vis, retreating, DT)
            self.guard_stats["capped_motion_steps"] += int(np.count_nonzero(limited < speed - 1e-8))
            cap = guard.ingress_speed_cap(pos, DT)
            speed = np.minimum(limited, np.where(released, np.inf, cap))
            # The directed departure has a checked, outward leg and native
            # repulsion disabled. The post-step clearance check still applies.
            outward = departing_fire & ~fire_target & ~released
            speed = np.minimum(speed, np.where(outward, np.inf, guard.fire_speed_cap(pos, DT)))
            for a, v, xy, recover in zip(agents, speed, target, guided, strict=True):
                a.target = tuple(xy)
                model_state = a.model
                model_state.desired_speed = float(v)
                if self.adaptive_traffic:
                    # Follow a verified reserved line while the native
                    # constant-radius spacing speed remains active.
                    model_state.strength_neighbor_repulsion = 0.0 if recover and v > 0 else 8.0
                    model_state.strength_geometry_repulsion = 0.0 if recover and v > 0 else 5.0
            if self.tick % 25 == 0:
                self.record(writer, ids, pos, speed, sampled)
            self.sim.iterate()
            self.tick += 1
            current_agents = {a.id: a for a in self.agents()}
            new = np.asarray([current_agents[id_].position for id_ in ids])
            self.motion[self.tick, ids - 1] = new
            if np.any(np.linalg.norm(new - pos, axis=1) > 0.026):
                raise RuntimeError("Invalid motion step")
            if guard.fire_clearance:
                fire_crossing = guard.blocks_fire(pos, new)
                if np.any(fire_crossing):
                    self.guard_stats["invalid_fire_clearance_crossings"] += int(fire_crossing.sum())
                    raise RuntimeError(f"Fire clearance crossed at {t:.3f} s: {ids[fire_crossing]}")
            if self.exit_only_doors and np.any(guard.blocks_ingress(pos, new)):
                self.guard_stats["invalid_fire_gate_crossings"] += 1
                raise RuntimeError("A pedestrian crossed a fire-room doorway inward")
            different_cell = np.any(guard.cells_at(pos) != guard.cells_at(new), axis=1)
            if np.any(different_cell):
                a, b = pos[different_cell], new[different_cell]
                current_temp, current_vis = temp[different_cell], vis[different_cell]
                safe = tenable(current_temp, current_vis)
                legal = guard.retreat_allows(a, b, current_temp, current_vis)
                self.guard_stats["validated_cell_crossings"] += int(len(legal))
                if not np.all(legal):
                    self.guard_stats["invalid_cell_crossings"] += int((~legal).sum())
                    raise RuntimeError(
                        f"Invalid FDS cell crossing at {t:.3f} s for {ids[different_cell][~legal]} (safe start {safe[~legal]})"
                    )
            inside = sh.covers(self.geometry, sh.points(new))
            if not np.all(inside):
                raise RuntimeError(
                    f"Pedestrian centre outside geometry at {t:.3f} s: {ids[~inside]}"
                )
            self.doors.observe(self.tick * DT, pos, new, ids, opened)
            for id_, xy in zip(ids, new):
                name = self.goal.get(id_)
                if not name:
                    continue
                center, outward, depth = self.exit_clearance[name]
                clear = (xy - center) @ outward > depth
                if clear and np.linalg.norm(xy - self.goals[name]) < 0.39:
                    self.evacuations.append(
                        dict(
                            person_id=int(id_),
                            room=self.room[id_],
                            exit=name,
                            time_s=round(self.tick * DT, 3),
                            position=xy.tolist(),
                        )
                    )
                    self.finished.add(id_)
                    self.sim.mark_agent_for_removal(int(id_))

    def request(self, clock):
        if self.tick <= self.start_tick:
            return self.doors.update(
                clock, np.empty((0, 2)), np.empty(0, dtype=int), np.empty(0, dtype=int)
            )
        agents = self.agents()
        xy = np.asarray([a.position for a in agents]).reshape(-1, 2)
        doors = np.asarray(
            [self.queued_door(a.id, xy1, limit=1.4) for a, xy1 in zip(agents, xy)], dtype=int
        )
        ids = np.asarray([a.id for a in agents], dtype=int)
        return self.doors.update(clock, xy, doors, ids)

    def record(self, writer, ids, pos, speeds, values):
        t = round(self.tick * DT, 3)
        self.counts.append(dict(time_s=t, remaining=len(ids), evacuated=len(self.finished)))
        for n, id_ in enumerate(ids):
            x, y = pos[n]
            writer.writerow(
                [
                    t,
                    id_,
                    self.room[id_],
                    round(x, 4),
                    round(y, 4),
                    round(float(speeds[n]), 4),
                    self.goal.get(id_),
                    self.fields.time_s,
                    *[f"{values[k][n]:.7g}" for k in NAMES],
                    int(values["estimated"][n]),
                ]
            )


def deck_with_horizon(deck, horizon):
    pattern = r"(?im)^(&TIME\b[^/\r\n]*?\bT_END\s*=\s*)[+\-0-9.eEdD]+"
    updated, count = re.subn(pattern, lambda m: f"{m[1]}{horizon:.2f}", deck.decode("ascii"))
    if count != 1:
        raise ValueError("Expected one T_END in the FDS TIME namelist")
    return updated.encode("ascii")


def run(
    outfile,
    fds,
    threads,
    layout_path=None,
    case_dir=HERE,
    options=None,
    *,
    until_evacuated_max_s=None,
):
    case_dir = Path(case_dir)
    case = json.loads((case_dir / "case.json").read_text(encoding="utf8"))
    if options:
        known = {
            "check_exit_opening_for_transfers",
            "exit_transfer_fraction",
            "keep_exit_open",
            "protect_door_queues",
            "use_deadlock_recovery",
            "skip_managed_door_flow",
            "commit_room_portal",
            "door_flow_pass_retry_s",
            "initial_e2_share",
            "recovery_protected_gates",
            "remember_room_portal",
            "screened_room_doors",
            "door_flow_approach_m",
            "door_flow_landing_m",
            "door_flow_enhance_after_s",
            "door_flow_hold_m",
        }
        if set(options) - known:
            raise ValueError(f"Unknown policy overrides: {set(options) - known}")
        case.update(options)
    layout = json.loads(
        (Path(layout_path) if layout_path else case_dir / "layout.json").read_text(encoding="utf8")
    )
    stop_when_empty = until_evacuated_max_s is not None
    if stop_when_empty:
        if until_evacuated_max_s <= case["movement_start_s"]:
            raise ValueError("The simulation limit must be after pedestrian movement starts")
        case["horizon_s"] = until_evacuated_max_s
    horizon = case["horizon_s"]
    out = Path(outfile).resolve()
    out.mkdir(parents=True, exist_ok=False)
    if options:
        dump(out, "policy_options.json", options)
    deck = case_dir / f"{CHID}.fds"
    if stop_when_empty:
        (out / deck.name).write_bytes(deck_with_horizon(deck.read_bytes(), horizon))
    else:
        shutil.copyfile(deck, out / deck.name)
    timeline = PanelTimeline(out / f"{CHID}.smv", case["doors"], case["meshes"])
    fields = Fields(out, case, timeline, layout["fire_xb"])
    crowd = Crowd(case, layout, fields, timeline)
    log = out / "fds_console.log"
    fds = Path(fds).resolve()
    env = {
        **os.environ,
        "PATH": str(fds.parent / "mpi")
        + os.pathsep
        + str(fds.parent)
        + os.pathsep
        + os.environ["PATH"],
        "I_MPI_FABRICS": "shm",
        "OMP_NUM_THREADS": str(threads),
        "OMP_STACKSIZE": "64M",
    }
    begin = time.monotonic()
    wall_limit_s = float(os.environ.get("EVAC_TOTAL_WALL_LIMIT_S", "7200"))
    clocks = []
    done, error = False, None
    stop_requested = False
    fds_end = 0.0
    end_reason = "error"
    writerfile = (out / "trajectories.csv").open("w", newline="", encoding="utf8")
    writer = csv.writer(writerfile)
    writer.writerow(
        [
            "time_s",
            "person_id",
            "room",
            "x_m",
            "y_m",
            "speed_limit_m_s",
            "chosen_exit",
            "field_time_s",
            *NAMES,
            "estimated",
        ]
    )
    process = None
    try:
        with log.open("w", encoding="utf8") as handle:
            process = subprocess.Popen(
                [str(fds), f"{CHID}.fds"],
                cwd=out,
                env=env,
                stdout=handle,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        next_exchange = case["exchange_s"]
        ready = out / "door_ready.txt"
        while process.poll() is None:
            if wall_limit_s > 0 and time.monotonic() - begin > wall_limit_s:
                raise TimeoutError(f"FDS exceeded the {wall_limit_s:g} s wall clock limit")
            with log.open("rb") as fh:
                fh.seek(0, 2)
                fh.seek(max(0, fh.tell() - 8192))
                tail = fh.read().decode(errors="replace")
            times = re.findall(r"Simulation Time:\s*([0-9.eE+-]+)\s*s", tail)
            elapsed = float(times[-1]) if times else 0
            if elapsed >= next_exchange - 1e-5 and elapsed < horizon - 1e-5 and not ready.exists():
                timeline.refresh()
                fields.read()
                if not stop_requested:
                    crowd.advance(elapsed, writer, stop_when_empty=stop_when_empty)
                newly_empty = (
                    stop_when_empty
                    and not stop_requested
                    and len(crowd.finished) == len(layout["people"])
                )
                if newly_empty:
                    (out / f"{CHID}.stop").touch()
                    stop_requested = True
                # FDS can still request external updates while finishing its radiation sweep.
                requests = crowd.request(elapsed)
                publish_fds_requests(out, requests)
                entry = dict(
                    fds_time_s=elapsed,
                    pedestrian_time_s=round(crowd.tick * DT, 4),
                    field_time_s=fields.time_s,
                    evacuated=len(crowd.finished),
                    remaining=len(layout["people"]) - len(crowd.finished),
                    open_requests=[r["door"] for r in requests if r["present_value"] == -1],
                )
                clocks.append(entry)
                if (
                    newly_empty
                    or len(clocks) == 1
                    or int(elapsed / 5) > int(clocks[-2]["fds_time_s"] / 5)
                ):
                    dump(out, "progress.json", entry)
                    writerfile.flush()
                    print(json.dumps(entry), flush=True)
                next_exchange = elapsed + case["exchange_s"]
            time.sleep(0.004)
        with log.open("rb") as handle:
            handle.seek(max(0, handle.seek(0, 2) - 8192))
            tail = handle.read().decode(errors="replace")
        finished_fds = "FDS completed successfully" in tail
        stopped_fds = stop_requested and "FDS stopped by user" in tail
        if process.returncode or not (finished_fds or stopped_fds):
            raise RuntimeError(
                f"FDS failed with code {process.returncode}: {tail.strip().splitlines()[-1:]!r}"
            )
        times = re.findall(r"Simulation Time:\s*([0-9.eE+-]+)\s*s", tail)
        if not times:
            raise RuntimeError("FDS did not report its final simulation clock")
        fds_end = float(times[-1])
        if finished_fds and abs(fds_end - horizon) > 1e-5:
            raise RuntimeError(f"FDS ended at {fds_end:g} s before the requested {horizon:g} s")
        timeline.refresh()
        fields.read()
        if not stop_requested:
            crowd.advance(horizon, writer, stop_when_empty=stop_when_empty)
        agents = crowd.agents()
        ids = np.asarray([a.id for a in agents], dtype=int)
        xy = np.asarray([a.position for a in agents]).reshape(-1, 2)
        crowd.record(writer, ids, xy, [a.model.desired_speed for a in agents], fields.sample(xy))
        if stop_when_empty and len(crowd.finished) == len(layout["people"]):
            end_reason = "all_evacuated"
            done = fds_end + 1e-5 >= crowd.tick * DT
        else:
            end_reason = "time_limit" if stop_when_empty else "fixed_horizon"
            done = crowd.tick == round(horizon / DT) and finished_fds
        if not done:
            raise RuntimeError("FDS and pedestrian final clocks disagree")
    except Exception as ex:
        error = str(ex)
        raise
    finally:
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        writerfile.close()
        np.savez_compressed(
            out / "motion_0p02s.npz",
            xy_m=crowd.motion[: crowd.tick + 1],
            step_s=DT,
            person_id=np.arange(1, len(layout["people"]) + 1),
        )
        changes = timeline.history()
        for name, data in [
            ("exchanges.json", clocks),
            ("door_requests.json", crowd.doors.changes),
            ("fds_door_events.json", changes),
            ("door_passages.json", crowd.doors.crossings),
            ("evacuations.json", crowd.evacuations),
            ("counts.json", crowd.counts),
            ("route_history.json", crowd.routes),
            ("door_wait_history.json", crowd.door_wait.history),
            ("pair_yield_events.json", crowd.pair_yield.events),
            ("hazard_retreat_events.json", crowd.hazard_retreat_events),
            ("local_connector_events.json", crowd.local_connector.events),
            ("aisle_guidance_events.json", crowd.aisle_guidance.events),
            ("exit_switch_events.json", crowd.exit_switch_events),
            ("exit_candidate_checks.json", crowd.exit_candidate_checks),
            ("initial_exit_balance.json", crowd.initial_exit_balance),
            ("screened_room_route_events.json", crowd.screened_room_route_events),
            ("exit_availability.json", crowd.exit_routing.state_events),
            ("exit_capacity.json", crowd.exit_capacity),
            (
                "motion_recovery_events.json",
                sorted(
                    crowd.motion_recovery.events + crowd.deadlock_recovery.events,
                    key=lambda e: e["time_s"],
                ),
            ),
            ("door_connector_events.json", crowd.door_connector.events),
            (
                "adaptive_traffic_events.json",
                dict(
                    local_retreat=crowd.stalled_pairs.events,
                    door_merge=crowd.door_merge.events,
                    door_flow=crowd.door_flow.events,
                    door_switches=crowd.door_switches,
                    initial_room_doors=crowd.initial_room_doors,
                    room_door_switches=crowd.room_door_switches,
                ),
            ),
            ("cell_guard_checks.json", dict(crowd.guard_stats)),
        ]:
            dump(out, name, data)
        summary = dict(
            status="complete" if done else "failed",
            error=error,
            end_reason=end_reason,
            planned_horizon_s=horizon,
            fds_end_s=fds_end if done else (clocks[-1]["fds_time_s"] if clocks else 0),
            movement_start_s=case["movement_start_s"],
            pedestrian_end_s=round(crowd.tick * DT, 3),
            wall_seconds=round(time.monotonic() - begin, 1),
            people=len(layout["people"]),
            seats=len(layout["seats"]),
            exits=Counter(p["exit"] for p in crowd.evacuations),
            evacuated=len(crowd.finished),
            remaining=len(layout["people"]) - len(crowd.finished),
            last_exit_s=max((p["time_s"] for p in crowd.evacuations), default=None),
            initially_unrouted=crowd.initial_unrouted,
            exit_reassignments=crowd.reassignments,
            exchanges=len(clocks),
            max_field_lead_s=crowd.max_field_lead,
            fds_door_changes=Counter(e["door"] for e in changes),
            passages=Counter(e["door"] for e in crowd.doors.crossings),
        )
        dump(out, "summary.json", summary)
        print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(HERE / "run"))
    parser.add_argument(
        "--case-dir",
        type=Path,
        default=HERE,
        help="Folder containing case.json, layout.json and lsk250.fds",
    )
    parser.add_argument("--layout", type=Path, help="Optional verified pedestrian layout JSON")
    parser.add_argument("--fds", required=True, type=Path, help="Path to the FDS executable")
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--options", type=Path, help="JSON object with independent policy changes")
    parser.add_argument(
        "--until-evacuated-max-s",
        type=int,
        help="Finish at the last stair arrival, or publish remaining occupants at this limit",
    )
    arguments = parser.parse_args()
    options = (
        json.loads(arguments.options.read_text(encoding="utf8")) if arguments.options else None
    )
    run(
        arguments.output,
        arguments.fds,
        arguments.threads,
        layout_path=arguments.layout,
        case_dir=arguments.case_dir,
        options=options,
        until_evacuated_max_s=arguments.until_evacuated_max_s,
    )
