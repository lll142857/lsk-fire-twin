# F01 architecture and data format

The prototype follows the five layers in the DISC 5103 presentation (slide 12). The F01 archive contains three runs across 30 mesh blocks and 214,730 cells. The calibration results on slides 14–18 come from a separate experiment.

| Layer | Implementation | Scope |
| --- | --- | --- |
| Digital twin | IFC-derived geometry, virtual devices, door states, sensor histories, routes and acknowledgment snapshots | The building view locates Floor 1. The coupled model covers that floor only. |
| Offline analysis | Heat release and arrival curves extracted from CSV and JSON files | A retraining request produces a local JSON file. No job is submitted. |
| Edge gateway | Time alignment, alarm phases, peak smoke sensor, risk scores and multi-source Dijkstra search | The peak sensor estimates a location. Routing retains the fixed F01 fire zone. |
| Devices | 83 air, 70 smoke and 51 crowd sensors, 110 doors and 99 LED segments | A scheduled event stands in for the fire alarm control panel. MQTT topics, ESP32 replies and timeouts are simulated in memory. |
| Operator controls | False alarm cancellation, stair exclusions, sensor loss, missing acknowledgments and exports | Overrides last for the current browser session. Reloading clears them. |

## Time and data flow

The control room opens at 59.5 s to show two different directions for segment 067. At each 0.5 s update it uses the latest sample at or before the selected time. Fire fields, smoke indices and crowd records have separate clocks. The final D4 arrival occurs at 283.70 s.

Overrides apply across the experimental timeline, including earlier samples during replay. Every change clears the control room route cache. The LED Advisor keeps a separate cache. Neither view modifies the archive.

1. **Geometry.** The viewer loads building triangles, floor geometry, doors, LED endpoints, sensor locations, a routing graph and four stair entrances.
2. **Observation.** The scheduled alarm starts at 22 s. The demonstration advances through recognition at 22.5 s, routing at 23 s and simulated actuation at 23.5 s. These times are scripted. Detection evidence comes from smoke or heat readings. The system returns to IDLE after cancellation or completion.
3. **Forecast.** The sensor with the highest relative smoke index marks a possible fire location. Smoke transport can displace this peak from the source. The forecast compares the latest five one-second samples with the preceding five and extrapolates 15 s by default. Smoke indices use normalized Smoke3D values.
4. **Routing.** Excluding a stair removes a destination from the graph while preserving the recorded door geometry. The gateway checks sensor availability, route stability and directional constraints. A simulated acknowledgment covers the entire command batch. A timeout turns off all simulated outputs. This behavior has not been tested on physical hardware.

## Snapshot format

**Event log** exports a `lsk.replay.v1` snapshot. Time is in simulation seconds. XY coordinates use the shared Floor 1 coordinate system in metres. Entries follow the order of user actions and observed state changes. Seeking backward can decrease the simulation time between entries.

| Field | Meaning |
| --- | --- |
| `settings` | Cancellation, acknowledgment loss, stair exclusions, offline sensor and forecast horizon |
| `present.sensors[]` | Sensor ID, sample time and sparse readings. Missing or inapplicable readings are null. |
| `present.doors` | Door ID mapped to 0 for closed or 1 for open |
| `potential` | Peak sensor and projected readings in the same metric order |
| `projected.segments[]` | Topic, recommendation, simulated transmission and output. Each command contains state, direction, exit and reason. States 0, 1 and 2 mean off, green and red. Direction is relative to endpoints A and B. |
| `projected.exitWait` | Estimated delay in seconds for E1–E4. Excluded stairs have no delay estimate. |
| `log` | Sequence number, time, event and details |

| Index | Metric | Unit |
| ---: | --- | --- |
| 0 | Temperature | °C |
| 1 | Visibility | m |
| 2 | CO | ppm |
| 3 | CO₂ | ppm |
| 4 | O₂ | % |
| 5 | Ceiling smoke index | % |
| 6 | Occupant count | people |
| 7 | Occupant density | people/m² |
| 8 | Mean speed | m/s |
| 9 | Smoke index at 1.50 m | % |

Crowd sensors derive their observations from trajectories. Their coverage areas can overlap, so adding their counts can double-count occupants.

## Extending the prototype

- Give new scenarios distinct identifiers and validate their sources in `scripts/import_archive.py`. Align spatial coordinates, clocks and detector variables before comparing the 85-detector calibration study with the 204-device replay.
- Add a separate recognition model between observation and the gateway decision in `src/gateway.js`. Compare it with the peak-sensor estimate on unseen ignition locations. Rebuild the routing constraints if the fire zone changes.
- Test delayed, duplicate and out-of-order events with an isolated message adapter. Preserve the read-only replay as a reference.
- Assign a new run ID to each coupled simulation used for policy evaluation. Report D4 outcomes only for the archived D4 controller.
