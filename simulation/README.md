# F01 coupled fire and evacuation simulation

This directory contains the Python source for runs A and D4 of the DISC 5103 study. Both use FDS for the fire environment and JuPedSim for pedestrian movement. The [web viewer](../README.md) replays recorded outcomes. Its Advisor recommendations do not change the recorded runs.

## Reading the code

| Report section | Source | What to look for |
| --- | --- | --- |
| 5.2.1–5.2.2 | [FDS bridge](D4/bridge.py), [slice reader](A/live_fields.py), [door controls](A/door_controller.py) | The bridge sends door requests to FDS and reads field samples and confirmed panel states. |
| 5.2.6 | [A simulation](A/run_pilot.py), [path search](A/route_planner.py), [exit switching](A/exit_routing.py) | The baseline updates route costs and evaluates alternative stairs using Dijkstra's algorithm. |
| 5.2.7 | [Forecast assembly](D4/reforecast.py), [graph construction](D4/graph.py), [allocation and LEDs](D4/routing.py) | D4 uses D3 fire fields through 284.54 s and the later A fields through 444.51 s. It computes weighted paths before allocating occupants to stairs. |
| 5.2.8–5.2.9 | [D4 simulation](D4/simulate.py), [movement and gates](D4/motion.py), [queue release](D4/fair.py), [merging](D4/merge.py) | A door request and a confirmed opening must both be present for passage. The controller updates queues and LED commands as the simulation advances. |
| 6.2 | [Crossing audit](D4/verify.py), [paired outcomes](D4/evaluate.py), [waiting times](D4/delay.py) | The analysis matches 1,000 simulated occupants by ID and measures time to a stair entrance on Level 1. |

The two engine copies under `09_Source` in the [original data release](https://github.com/lll142857/lsk-fire-twin/releases/tag/f01-data-v1) were identical. D4 imports the shared modules from [A](A/). This version uses relative paths, English output labels and a separate directory for regenerated results. The release preserves the original scripts.

## Check the published results

Use Python 3.12 in a virtual environment. Run the following commands from this directory. Download the [main report archive](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/DISC_5103_F01_Report_Data.zip) and substitute its local path below. The compact archive lacks the native trajectories. These checks do not need the FDS executable.

```sh
python -m pip install -r requirements.txt
python prepare.py /path/to/DISC_5103_F01_Report_Data.zip
python D4/verify.py
python D4/evaluate.py
python check_results.py
```

[prepare.py](prepare.py) checks the release SHA-256 before extracting selected inputs to `inputs/`. The validation scripts use Python assertions, so keep them enabled. The scripts write regenerated results to `inputs/D4/result/`. Reference outputs are in `inputs/expected/`.

| Check | Expected value |
| --- | --- |
| D4 door audit at 0.02 s | 3,396 crossings, zero through closed doors |
| FDS exchanges in D4 | 516 |
| Last stair arrival | A 444.08 s, D4 283.70 s |
| Matched arrival times in D4 relative to A | 657 earlier, 1 unchanged, 342 later |

For the D4 crossing audit, read `native_closed` in `coupling_audit.json`. The separate `FDS_original_closed_at_crossing` value in `verification.json` compares D4 passages with the **A** door timeline. It measures the effect of substituting the baseline timeline.

## Rebuild the D4 forecast

The optional [field archive](https://github.com/lll142857/lsk-fire-twin/releases/download/f01-data-v1/DISC_5103_F01_FDS_Fields.zip) adds D3 and D4 field slices and the late A forecast samples. This step uses archived FDS results.

```sh
python prepare.py /path/to/DISC_5103_F01_Report_Data.zip --fields /path/to/DISC_5103_F01_FDS_Fields.zip
python D4/reforecast.py
```

The rebuilt graph and allocation are written to `inputs/D4/rebuilt/`. The expected allocation for E1 through E4 is 219, 225, 384 and 172. The original D3 allocation cache is absent from the release, so the rebuild skips the comparison with that cache. Run `python D4/reforecast.py --check-next` to examine how the recorded D4 field would change the forecast. Both commands leave the published D4 planning inputs in place.

## Start a new simulation

The original study used FDS 6.10.1 on Windows. Install FDS separately and prepare the main archive first. For example, in PowerShell, replace the example path with the path to your OpenMP solver. Both commands require a new output directory. Full runs can take several hours.

```powershell
$solver = 'C:\path\to\fds_openmp.exe'
$env:EVAC_TOTAL_WALL_LIMIT_S = '28800'
python A/run_pilot.py --case-dir inputs/A/F01 --output runs/A --fds $solver --threads 4 --until-evacuated-max-s 1800
python D4/simulate.py runs/D4 $solver
python D4/verify.py runs/D4
```

D4 starts with the published forecast and recalculates door states and fire conditions during the run. Its evaluation script compares against the **archived A** baseline. New runs may differ with solver builds, thread scheduling and numerical libraries. The thresholds and movement rules are research assumptions for this case.
