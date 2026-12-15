from model import *
import re, subprocess, atexit, shutil


class Live(sim.Fields):
    def __init__(self, out, gates):
        self.out = out
        self.gates = gates
        self.events = []
        self.elapsed = 0.0
        self.pending = False
        self.times = prior["times"]
        self.forbidden = prior["forbidden"]
        self.actual = sim.PanelTimeline(out / "lsk250.smv", case["doors"], case["meshes"])
        super().__init__(out, case, self.actual, layout["fire_xb"])
        self.log = out / "fds_console.log"
        self.tick = 0
        self.count = 0
        self.last = -1
        self.blocked = np.zeros_like(self.forbidden)
        self.observed = np.zeros_like(self.forbidden)
        self.start = time.monotonic()
        self.limit = float(os.getenv("RUN_UNTIL", "444.5"))
        assert 0 < self.limit <= 444.5
        deck = sim.deck_with_horizon((ROOT / "F01/lsk250.fds").read_bytes(), self.limit)
        (out / "lsk250.fds").write_bytes(deck)
        solver = Path(sys.argv[2]).resolve()
        env = {
            **os.environ,
            "PATH": str(solver.parent / "mpi")
            + os.pathsep
            + str(solver.parent)
            + os.pathsep
            + os.environ["PATH"],
            "I_MPI_FABRICS": "shm",
            "OMP_NUM_THREADS": os.getenv("D4_THREADS", "4"),
            "OMP_STACKSIZE": "64M",
        }
        self.next = case["exchange_s"]
        self.done = False
        with self.log.open("wb") as h:
            self.proc = subprocess.Popen(
                [str(solver), "lsk250.fds"],
                cwd=out,
                env=env,
                stdout=h,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        atexit.register(self.abort)

    def abort(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=15)

    def send(self):
        if not self.pending:
            return
        g = self.gates
        records = [
            dict(door=d["id"], present_control=d["present_control"], present_value=-1 if x else 1)
            for d, x in zip(case["doors"], g.open)
        ]
        sim.publish_fds_requests(self.out, records)
        self.pending = False
        obj = dict(
            fds_time_s=self.elapsed,
            pedestrian_time_s=self.tick,
            field_time_s=self.time_s,
            evacuated=self.count,
            remaining=1000 - self.count,
            open_requests=[r["door"] for r in records if r["present_value"] == -1],
        )
        self.events.append(obj)
        if int(self.elapsed / 5) > self.last:
            self.last = int(self.elapsed / 5)
            progress = {
                **obj,
                "wall_s": round(time.monotonic() - self.start, 2),
                "passages": len(g.passes),
                "applied_panel_events": len(self.actual.events),
            }
            save(self.out / "progress.json", progress)
            print(
                "EXCHANGE",
                self.elapsed,
                self.tick,
                self.time_s,
                self.count,
                len(g.passes),
                len(self.actual.events),
                flush=True,
            )

    def update(self):
        self.send()
        deadline = time.monotonic() + 600
        while True:
            with self.log.open("rb") as fh:
                fh.seek(max(0, fh.seek(0, 2) - 12288))
                tail = fh.read().decode(errors="replace")
            stamps = re.findall(r"Simulation Time:\s*([0-9.eE+-]+)\s*s", tail)
            elapsed = float(stamps[-1]) if stamps else 0.0
            if self.proc.poll() is not None:
                if self.proc.returncode or not (
                    "FDS completed successfully" in tail or "FDS stopped by user" in tail
                ):
                    raise RuntimeError(tail[-850:])
                self.done = True
                break
            if (
                elapsed >= self.next - 1e-5
                and elapsed < self.limit - 1e-5
                and not (self.out / "door_ready.txt").exists()
            ):
                self.pending = True
                self.next = elapsed + case["exchange_s"]
                break
            if time.monotonic() > deadline:
                raise RuntimeError(("FDS exchange stalled", elapsed, self.next))
            time.sleep(0.025)
        self.elapsed = elapsed
        self.actual.refresh()
        self.read()

    def sync(self, until):
        while not self.done and (not self.elapsed or self.elapsed < until - 1e-6):
            self.update()
        if until > self.elapsed + 1e-5:
            raise RuntimeError(("FDS clock behind", until, self.elapsed))

    def refresh(self, t):
        self.sync(t)
        old = self.time_s
        if not super().refresh(t):
            raise RuntimeError(("no common frame", t))
        if self.time_s > t + 1e-6:
            raise RuntimeError("noncausal slice")
        if old != self.time_s:
            self.values = np.asarray(self.values)
            temp, vis, co = self.values[:3]
            self.blocked = maximum_filter(
                (temp >= cfg["T_block_C"])
                | (vis < cfg["visibility_block_m"])
                | (co * 1e6 >= cfg["co_limit_ppm"]),
                size=3,
            ) | ~np.isfinite(temp + vis + co)
            self.observed |= self.blocked
            self.guard.refresh(np.where(self.forbidden | self.blocked, np.nan, temp), vis)
        self.tick = t
        return True

    def before(self, t):
        self.sync(round(t + 0.1, 3))
        self.refresh(t)
        state = self.actual.at(t)
        self.gates.physical = np.array([state[key][0] for key in self.gates.d.ids])

    def finish(self, t, n):
        self.tick = t
        self.count = n
        if not self.done:
            (self.out / "lsk250.stop").touch()
            while not self.done:
                self.update()
        if self.elapsed < t - 1e-5:
            raise RuntimeError(("premature solver exit", self.elapsed, t))
        save(self.out / "exchanges.json", self.events)
        save(self.out / "fds_door_events.json", self.actual.history())
        np.savez_compressed(self.out / "safety.npz", live=self.observed, prior=self.forbidden)
        assert all(
            a["field_time_s"] <= a["pedestrian_time_s"] + 1e-6
            and a["pedestrian_time_s"] <= a["fds_time_s"] + 1e-5
            for a in self.events
        )
