#!/usr/bin/env python3
"""Run a scenario: one isolated directory per run, one lab per run, then score.

Every run in a sweep sees the same world, built once from the scenario seed, so
arms are comparable. What differs between arms is only what the agent is given:
its command, and which skills are installed beside it.

Isolation is the part worth being strict about. In the studies that preceded
this framework, runs shared a filesystem, one run read another's command line,
and something wrote rows into a third's journal. So:

  * each run gets its own directory and is launched with that as its cwd;
  * the request log lives outside every run directory;
  * the world and the truth are never written to disk inside a run;
  * each run's lab accepts only that run, on its own port.
"""
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import metrics as metrics_mod
from . import server

LAB_SH = """#!/usr/bin/env bash
# The lab. Usage: ./lab.sh <cmd> '<json args>'
exec python3 -c '
import json, sys, urllib.request
args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
req = urllib.request.Request("http://127.0.0.1:__PORT__",
    data=json.dumps({"cmd": sys.argv[1], "args": args}).encode(),
    headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=300).read().decode())
' "$@"
"""

HOWTO = """
## Running queries and experiments

Use `./lab.sh <cmd> '<json args>'` from this directory. Every call returns JSON
with `result`, what it cost, and what you have spent so far.

Budget: **{credits} credits and {days} days**. Over budget is refused, not
queued. A malformed request is refused and costs nothing.

Write your findings to {deliverables} in this directory.
"""


def prepare(scenario, run_dir, port, skills_root=None, skills=()):
    run_dir.mkdir(parents=True, exist_ok=True)
    readme = scenario.brief.rstrip() + "\n" + HOWTO.format(
        credits=scenario.budget["credits"], days=scenario.budget["days"],
        deliverables=" and ".join(f"`{d}`" for d in scenario.deliverables))
    (run_dir / "README.md").write_text(readme)
    lab = run_dir / "lab.sh"
    lab.write_text(LAB_SH.replace("__PORT__", str(port)))
    lab.chmod(0o755)
    for name in skills or ():
        src = Path(skills_root or ".") / name
        if not src.is_dir():
            raise FileNotFoundError(f"arm asks for skill {name!r}, not found at {src}")
        dst = run_dir / ".claude" / "skills" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst, dirs_exist_ok=True)
    return readme


def run_one(scenario, arm, run_id, out_dir, skills_root=None, world=None, env=None):
    run_dir = out_dir / "work" / arm["name"] / run_id
    log_dir = out_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{run_id}.jsonl"
    world = scenario.build_world() if world is None else world

    port, stop, lab = server.serve(scenario, world, run_id, log_path)
    started = time.time()
    status, returncode = "ok", None
    try:
        prepare(scenario, run_dir, port, skills_root, arm.get("skills") or ())
        # `sandbox` is a command prefix, so an author who needs real isolation
        # can wrap the agent (bwrap, a container, a separate user). Without one,
        # isolation is a convention: the agent's own cwd is its own, but nothing
        # stops a shell from walking out of it.
        cmd = [str(c).format(dir=str(run_dir), readme=str(run_dir / "README.md"),
                             run_id=run_id, scenario=str(scenario.root))
               for c in list(arm.get("sandbox") or []) + list(arm["command"])]
        with open(log_dir / f"{run_id}.agent.log", "w") as out:
            try:
                proc = subprocess.run(
                    cmd, cwd=str(run_dir), stdout=out, stderr=subprocess.STDOUT,
                    timeout=arm.get("timeout_s") or scenario.timeout,
                    env={**os.environ, **(env or {}), **(arm.get("env") or {})})
                returncode = proc.returncode
                if returncode != 0:
                    status = f"agent exited {returncode}"
            except subprocess.TimeoutExpired:
                status = "timeout"
    finally:
        stop()
    elapsed = round(time.time() - started, 1)

    # Written for reading afterwards. The score comes from memory, because an
    # agent that can run a shell can reach this file; marking it read-only would
    # not stop it (the runs often run as root) and would only look like a defence.
    lab.flush(log_path)
    m = metrics_mod.measure(scenario, log_path, entries=lab.records)
    if m["calls"] == 0 and status == "ok":
        status = "harness: the agent never reached the lab"
    checks = metrics_mod.run_checks(scenario, m)
    missing = [d for d in scenario.deliverables if not (run_dir / d).exists()]
    return {
        "run_id": run_id, "arm": arm["name"], "status": status,
        "returncode": returncode, "elapsed_s": elapsed, "dir": str(run_dir),
        "log": str(log_path), "metrics": m, "checks": checks,
        "deliverables_missing": missing,
    }


def default_out_dir(scenario):
    """Outside the repository, so a stray `rm -rf` or a wandering agent in a run
    directory cannot touch the checkout, and so results are not accidentally
    committed."""
    root = Path(os.environ.get("EVALS_RUNS_DIR") or
                Path(tempfile.gettempdir()) / "evals-runs")
    return root / scenario.name / time.strftime("%Y%m%d-%H%M%S")


def sweep(scenario, arms=None, runs_per_arm=None, out_dir=None, skills_root=None, env=None):
    out_dir = Path(out_dir or default_out_dir(scenario)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    names = arms or [a["name"] for a in scenario.arms]
    n = runs_per_arm or int(scenario.config.get("runs_per_arm") or 1)
    world = scenario.build_world()  # one world, every arm, so arms are comparable

    results = []
    for name in names:
        arm = scenario.arm(name)
        for i in range(1, n + 1):
            run_id = f"{name}-{i}"
            results.append(run_one(scenario, arm, run_id, out_dir,
                                   skills_root=skills_root, world=world, env=env))
    payload = {"scenario": scenario.name, "seed": scenario.seed,
               "budget": scenario.budget, "out_dir": str(out_dir), "runs": results}
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2, default=str))
    return payload
