"""Estimate door queue delays and add them once at graph crossings."""

import math

import numpy as np
from scipy.sparse import csr_matrix
from collections import deque


class DoorWait:
    def __init__(self, planner, doors, config):
        self.doors = doors
        self.ids = doors.ids
        self.radius = config["approach_distance_m"]
        self.smoothing_s = config["smoothing_time_s"]
        self.forecast_fraction = config.get("upstream_demand_fraction", 0.45)
        self.capacity = np.array(
            [d["width"] * config["reference_specific_flow_people_s_m"] for d in doors.records]
        )
        self.rows = planner.rows
        self.cols = planner.cols
        self.owner = np.full(len(self.rows), -1, dtype=int)
        starts = planner.nodes[self.rows]
        ends = planner.nodes[self.cols]
        for i, (center, tangent, normal) in enumerate(
            zip(doors.centers, doors.tangent, doors.normal, strict=True)
        ):
            a = starts - center
            b = ends - center
            an, bn = (a * normal).sum(axis=1), (b * normal).sum(axis=1)
            # A node on the plane belongs consistently to its positive side.
            # Both directed copies of each edge get the same added delay.
            cross = np.flatnonzero((an < 0) != (bn < 0))
            frac = -an[cross] / (bn[cross] - an[cross])
            aperture = a[cross] + frac[:, None] * (b[cross] - a[cross])
            across = cross[abs((aperture * tangent).sum(axis=1)) <= doors.width[i] + 1e-8]
            if np.any(self.owner[across] >= 0):
                raise ValueError(f"Grid edge crosses multiple doors at {self.ids[i]}")
            self.owner[across] = i
        self.crossing_edges = np.flatnonzero(self.owner >= 0)
        self.smoothed = np.zeros(len(self.ids))
        self.smoothed_buffer_cost = np.zeros(len(self.ids))
        self.mean_buffer_cost = np.zeros(len(self.ids))
        self.wait_s = np.zeros(len(self.ids))
        self.history = []
        self.last_time = None
        self.use_observed_flow = config.get("observed_flow", False)
        self.passage_cursor = 0
        self.passages = [deque() for _ in self.ids]
        self.last_passage = np.full(len(self.ids), -np.inf)
        self.demand_since = np.full(len(self.ids), np.nan)
        self.stalled = np.zeros(len(self.ids), dtype=bool)
        self.door_index = {door: i for i, door in enumerate(self.ids)}
        self.last_seen_person = {}

    def observe_flow(self, t, queued, doors):
        window_s = 8.0
        minimum_stall_s = 4.0
        for record in doors.crossings[self.passage_cursor :]:
            door = self.door_index[record["door"]]
            stamp = record["time_s"]
            person = (door, record["person_id"])
            # Ignore immediate recrossings by the same body at the door plane.
            if stamp - self.last_seen_person.get(person, -np.inf) >= 1.0:
                self.passages[door].append(stamp)
                self.last_passage[door] = stamp
            self.last_seen_person[person] = stamp
        self.passage_cursor = len(doors.crossings)
        demand = (queued >= 2) & doors.request
        self.demand_since[~demand] = np.nan
        self.demand_since[demand & ~np.isfinite(self.demand_since)] = t
        elapsed = np.nan_to_num(t - self.demand_since, nan=0.0)
        idle = t - np.maximum(self.last_passage, self.demand_since)
        self.stalled = demand & (idle >= minimum_stall_s)
        effective = self.capacity.copy()
        for door, passes in enumerate(self.passages):
            while passes and passes[0] <= t - window_s:
                passes.popleft()
            if elapsed[door] < minimum_stall_s:
                continue
            duration = min(window_s, elapsed[door])
            count = sum(stamp > t - duration for stamp in passes)
            nominal = self.capacity[door]
            effective[door] = np.clip(
                (count + 1.5 * nominal) / (duration + 1.5), 0.2 * nominal, nominal
            )
        # Represent a loss of service as a reversible, finite delay. Doors
        # remain valid paths if they are the only tenable alternative.
        extra = np.where(self.stalled, np.minimum(idle - minimum_stall_s, 16.0), 0.0)
        return effective, extra

    def update(self, t, positions, targets, doors, guard, forecast=None):
        on_approach = targets >= 0
        if np.any(on_approach):
            targets = targets[on_approach]
            delta = positions[on_approach] - doors.centers[targets]
            near = np.linalg.norm(delta, axis=1) <= self.radius
            queued = np.bincount(targets[near], minlength=len(self.ids))
            penalty = guard.buffer_cost_at(positions[on_approach][near], targets[near])
            buffered = np.bincount(targets[near][penalty > 0], minlength=len(self.ids))
            waiting_penalty = np.bincount(targets[near], weights=penalty, minlength=len(self.ids))
        else:
            queued = np.zeros(len(self.ids), dtype=int)
            buffered = np.zeros(len(self.ids), dtype=int)
            waiting_penalty = np.zeros(len(self.ids))
        elapsed = 0.0 if self.last_time is None else t - self.last_time
        blend = -math.expm1(-elapsed / self.smoothing_s) if self.last_time is not None else 1.0
        demand = queued
        if forecast is not None:
            upcoming = np.bincount(forecast[forecast >= 0], minlength=len(self.ids))
            # Include part of the committed upstream demand, while observed
            # no-flow detection still uses the people actually at the door.
            demand = queued + self.forecast_fraction * np.maximum(upcoming - queued, 0)
        self.smoothed += blend * (demand - self.smoothed)
        self.smoothed_buffer_cost += blend * (waiting_penalty - self.smoothed_buffer_cost)
        rate, extra = (
            self.observe_flow(t, queued, doors) if self.use_observed_flow else (self.capacity, 0.0)
        )
        self.effective_flow = rate
        self.wait_s = np.maximum(self.smoothed - 1.0, 0.0) / rate + extra
        self.mean_buffer_cost = np.divide(
            self.smoothed_buffer_cost,
            self.smoothed,
            out=np.zeros_like(self.smoothed),
            where=self.smoothed > 0,
        )
        self.last_time = t
        # Keep observed and smoothed estimates for all active queues.
        active = np.flatnonzero((queued > 0) | (self.wait_s > 0.001))
        self.history.append(
            dict(
                time_s=round(t, 3),
                doors=[
                    dict(
                        id=self.ids[i],
                        approaching=int(queued[i]),
                        smoothed_count=round(float(self.smoothed[i]), 3),
                        estimated_wait_s=round(float(self.wait_s[i]), 4),
                        observed_capacity_people_s=round(float(rate[i]), 4),
                        stalled=bool(self.stalled[i]),
                        approaching_in_buffer=int(buffered[i]),
                        mean_buffer_penalty=round(float(self.mean_buffer_cost[i]), 4),
                    )
                    for i in active
                ],
            )
        )

    def add_cost(self, graph, safe, clear, buffer):
        edges = self.crossing_edges
        rows, cols = self.rows[edges], self.cols[edges]
        owners = self.owner[edges]
        exposure = np.maximum(buffer[edges], self.mean_buffer_cost[owners])
        delay = self.wait_s[owners] * (1.0 + exposure)
        active = safe[rows] & safe[cols] & clear[edges] & (delay > 0)
        if not np.any(active):
            return graph
        return graph + csr_matrix((delay[active], (rows[active], cols[active])), shape=graph.shape)
