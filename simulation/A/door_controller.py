"""Arrival-driven door requests. Standard library only; no pedestrian motion is simulated.

Agent records: {id, position: [x,y,z?], radius_m, next_door: 'E1'|'E2'|'D3'|None}.
The route planner supplies next_door. Persons near an unrelated wall do not request a door.
"""

from __future__ import annotations
import csv
import io
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path


def distance_box(point, box):
    return math.hypot(
        max(box[0] - point[0], 0, point[0] - box[1]), max(box[2] - point[1], 0, point[1] - box[3])
    )


@dataclass
class DoorState:
    open_requested: bool = False
    last_activity_s: float = -math.inf


class ArrivalDoorController:
    def __init__(self, config):
        for name in [
            "arrival_distance_m",
            "occupancy_clearance_m",
            "clear_delay_s",
            "default_body_radius_m",
            "external_interval_s",
        ]:
            if not math.isfinite(config[name]) or config[name] < 0:
                raise ValueError(f"Invalid {name}.")
        if config["external_interval_s"] == 0 or config["default_body_radius_m"] == 0:
            raise ValueError("Exchange interval and body radius must be positive.")
        if config.get("opening_delay_s", 0) != 0:
            raise NotImplementedError(
                "Finite door opening delay requires extending the state machine."
            )
        self.config = config
        self.doors = {door["id"]: door for door in config["doors"]}
        if len(self.doors) != len(config["doors"]):
            raise ValueError("Duplicate door ID.")
        self.disabled = set(config.get("disabled_doors", ()))
        if not self.disabled.issubset(self.doors):
            raise ValueError("Unknown disabled door.")
        self.states = {door_id: DoorState() for door_id in self.doors}
        self.time_s = -math.inf
        self.events = []

    def update(self, time_s, agents):
        if not math.isfinite(time_s) or time_s < self.time_s:
            raise ValueError("Controller time must be finite and monotone.")
        self.time_s = time_s
        checked = []
        for agent in agents:
            position = agent["position"]
            radius = agent.get("radius_m", self.config["default_body_radius_m"])
            if (
                len(position) < 2
                or not all(math.isfinite(v) for v in position)
                or not math.isfinite(radius)
                or radius <= 0
            ):
                raise ValueError("Invalid agent position or radius.")
            next_door = agent.get("next_door")
            if next_door is not None and next_door not in self.doors:
                raise ValueError(f"Unknown next_door: {next_door}")
            checked.append((agent["id"], position, radius, next_door))
        decisions = []
        for door_id, door in self.doors.items():
            state = self.states[door_id]
            arrivals = []
            occupants = []
            for agent_id, position, radius, next_door in checked:
                distance = distance_box(position, door["panel_xb"])
                if next_door == door_id and distance <= self.config["arrival_distance_m"]:
                    arrivals.append(agent_id)
                # Any body occupying the door panel/slab prevents closing, independent of its next target.
                if distance <= radius + self.config["occupancy_clearance_m"]:
                    occupants.append(agent_id)
            previous = state.open_requested
            if door_id in self.disabled:
                state.open_requested = False
                reason = "disabled"
            elif arrivals or occupants:
                state.last_activity_s = time_s
                state.open_requested = True
                reason = "arrival" if arrivals else "occupied"
            elif previous and time_s - state.last_activity_s >= self.config["clear_delay_s"]:
                state.open_requested = False
                reason = "clear_timeout"
            else:
                reason = "hold" if previous else "no_demand"
            decision = dict(
                time_s=time_s,
                door=door_id,
                open_requested=state.open_requested,
                present_control=door["present_control"],
                present_value=-1 if state.open_requested else 1,
                reason=reason,
                arrivals=arrivals,
                occupants=occupants,
            )
            if previous != state.open_requested:
                self.events.append(dict(decision))
            decisions.append(decision)
        return decisions


def atomic_write(path, text):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def publish_fds_requests(
    directory, decisions, control_file="door_controls.csv", heartbeat_file="door_ready.txt"
):
    """Publish CSV first and heartbeat last, in the same working directory as FDS.

    Caller must wait until the preceding heartbeat is consumed before publishing another frame.
    A decision requests a state; it does not by itself prove that FDS has applied that state.
    """
    directory = Path(directory)
    heartbeat = directory / heartbeat_file
    if heartbeat.exists():
        raise RuntimeError("Previous control frame has not been consumed by FDS.")
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    for decision in decisions:
        writer.writerow(["CTRL", decision["present_control"], decision["present_value"]])
    atomic_write(directory / control_file, stream.getvalue())
    atomic_write(heartbeat, control_file + "\n")


if __name__ == "__main__":
    config = json.loads(Path(__file__).with_name("door_config.json").read_text(encoding="utf-8"))
    controller = ArrivalDoorController(config)
    print(json.dumps(controller.update(0.0, []), ensure_ascii=False, indent=2))
