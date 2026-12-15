# LSK Fire Twin

[Open the English demo](https://lll142857.github.io/lsk-fire-twin/en.html) · [FDS–JuPedSim source](simulation/) · [Download the F01 data](https://github.com/lll142857/lsk-fire-twin/releases/tag/f01-data-v1) · [Architecture and data format](docs/architecture.md)

This digital twin replays a fire on Floor 1 of the LSK building. The floor plan combines IFC geometry, Fire Dynamics Simulator (FDS) output, pedestrian trajectories and virtual sensor readings. The full building provides spatial context. Fire and evacuation calculations cover Floor 1 only.

The replay opens at 59.5 seconds with LED segment 067 selected. The archived D4 command points toward stair E2. The browser recommends E1. Select **067 reroute** to see the change from 49.5 seconds.

![Control room at 59.5 seconds showing the recorded E2 command and the proposed E1 route for LED segment 067](docs/console.png)

## Explore the simulation

- **Control room** shows the sensor-based recommendation beside the archived command. Exclude E1, disconnect the linked air sensor or simulate a missing acknowledgment. Select **Reset** to clear overrides.
- **Building** and **1F Evacuation** show the scheduled alert, smoke spread, door states and movement toward four stair entrances.
- **Sensors** shows readings from 83 air sensors, 70 smoke sensors and 51 crowd sensors. Select a device to inspect its history or export a CSV file.
- **LED Advisor** uses a short-term trend forecast and Dijkstra’s algorithm to rank routes. Its recommendations are independent of control room overrides.
- **Compare runs** shows the recorded trajectories and outcomes for runs A and D4. **FDS library** includes heat release and arrival curves for A, D3 and D4.
- **System** describes the five layers of the prototype. **Event log** exports a JSON snapshot of the current session.

## Interpreting the results

All three runs use the same F01 ignition location and 1,000 occupants. Times are measured from ignition to arrival at a stair entrance. They exclude stair descent and further travel outside the building.

| Run | 50% arrived (s) | 95% arrived (s) | Last arrival (s) | Role |
| --- | ---: | ---: | ---: | --- |
| A | 160.90 | 334.08 | 444.08 | Baseline without LED guidance |
| D3 | 130.40 | 257.60 | 283.40 | Forecast reference for D4 |
| D4 | 132.00 | 256.20 | 283.70 | Recorded run with LED guidance |

D4 used the D3 fire field and the later part of A to plan exit assignments. The browser uses archived D4 sensor readings up to the selected time. Changing a recommendation leaves the recorded trajectories, smoke fields, doors and arrival statistics unchanged. Evaluating a new policy requires another coupled simulation.

**Research use only.** All devices and acknowledgments are simulated. The demo has no connection to building systems and cannot provide emergency instructions or establish code compliance.

## FDS–JuPedSim simulation

The [simulation guide](simulation/README.md) explains how to reproduce the door audit and the comparison of 1,000 occupants from the release archives. These checks run in Python without starting FDS.

| Question | Source |
| --- | --- |
| How does an occupant select a stair in A? | [Baseline simulation](simulation/A/run_pilot.py) and [Dijkstra routing](simulation/A/route_planner.py) |
| How does the simulation exchange door requests and fire conditions? | [D4 coupling loop](simulation/D4/simulate.py), [FDS interface](simulation/D4/bridge.py) and [door passage rules](simulation/D4/motion.py) |
| How does D4 assign exits and set LED directions? | [Forecast](simulation/D4/reforecast.py), [weighted graph](simulation/D4/graph.py) and [LED controller](simulation/D4/routing.py) |
| How were the report results checked? | [Door audit](simulation/D4/verify.py) and [paired comparison](simulation/D4/evaluate.py) |

## Simulation data

The [F01 release](https://github.com/lll142857/lsk-fire-twin/releases/tag/f01-data-v1) accompanies Sections 4, 5.2 and 6.2 of the DISC 5103 final report. Start with the compact archive to review the reported results. The main archive includes the compact data.

| Download | Size | Contents |
| --- | ---: | --- |
| [Compact data](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/DISC_5103_F01_Compact.zip) | 2 MB | Report tables, sensor readings, door events, LED commands and paired outcomes for 1,000 simulated occupants |
| [Main archive](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/DISC_5103_F01_Report_Data.zip) | 185 MB | Compact data, 0.02 s trajectories, exposure samples, IFC geometry, viewer data, source excerpts and slides |
| [FDS fields](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/DISC_5103_F01_FDS_Fields.zip) | 564 MB | 450 field slices, Smoke3D data and forecast inputs for runs A, D3 and D4 |

Use the [file index](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/DISC_5103_F01_File_Index.csv) to locate the files behind each table or figure. The [SHA-256 checksums](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/SHA256SUMS.txt) cover all four downloads.

## Build and run offline

From the repository root, use Python 3.10 or later. The build uses the standard library.

```sh
python scripts/build.py
```

Open `dist/index.html` or `dist/en.html` in Chrome or Edge. Both serve the English interface. Copy the entire `dist` directory to use it on another computer. To serve it locally, run the following command and open [localhost](http://127.0.0.1:8000/).

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory dist
```

## Source files

| Path | Contents |
| --- | --- |
| `src/console.js` and `src/console.css` | Control room, archive plots, session exports and layout |
| `src/gateway.js` | Virtual device readings, alarm phases, command overrides and acknowledgments |
| `src/viewer/` | Floor and building views, smoke rendering, sensor plots and route calculations |
| `data/` | Derived geometry, packed simulation frames and run summaries |
| [`simulation/`](simulation/) | Python source for the F01 coupled runs and the analysis of recorded results |
| `scripts/` | Offline build, Pages packaging and optional archive import |
| `tests/browser.cjs` | Offline browser tests for both entry points |

The release includes IFC geometry and selected simulation scripts. The FDS solver, restart files, full simulation source archive and independent calibration study with 45 ignition scenarios and 85 detectors are outside its scope. The demo uses trend extrapolation and includes no trained CNN or cloud training service.

## Browser tests

Run the build first, then install the test dependencies with Node.js and npm.

```sh
npm install
npx playwright install chromium
npm test
```

To use an existing Chrome installation, set `CHROME_PATH` to its executable and skip the Chromium installation.

## Optional archive import

The checked-in data are sufficient for the demo. The optional importer expects the original `LSK_F01_Twin_Full` directory structure. The release archives use a different layout for report review. The import overwrites the derived files in `data/` and preserves English sensor labels by device ID.

```sh
python scripts/import_archive.py /path/to/LSK_F01_Twin_Full
python scripts/build.py
```

The importer locates the baseline by its `results/complete/evacuations.json` file. If more than one run matches, pass `--baseline /path/to/results/complete`. Review the labels before importing a different sensor layout.

## GitHub Pages

Pushes to `main` rebuild the site. The online version fetches compressed frames on demand. The root URL and `en.html` open the English viewer. Older `zh.html` bookmarks redirect to the English page. Preview this build locally after generating `dist/`.

```sh
python scripts/build_pages.py
python -m http.server 8000 --bind 127.0.0.1 --directory pages
```

The repository and Pages site are public. Check the intended release scope before adding building geometry, device locations or simulation records.
