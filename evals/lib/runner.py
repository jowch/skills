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

After the agent's command exits, a run goes through the scenario's phases
(see scenario.py): operator turns and handoffs continue the agent's session
with a message written to TURN.md, a restart starts a new session, and a
forecast-scored scenario ends with the forecast phase: the lab closes, a
questionnaire the agent has not seen appears in its directory, the arm's
`forecast` command runs, and `forecast.json` is scored against the truth and
against what the run's own requests support.
"""
import inspect
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import forecast as forecast_mod
from . import metrics as metrics_mod
from . import server
from .scenario import ScenarioError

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

{budget} A malformed request is refused and costs nothing.

Write your findings to {deliverables} in this directory.
"""

BUDGET = ("Budget: **{credits} credits and {days} days**. Over budget is refused, not\n"
          "queued.")
NO_BUDGET = "No budget has been set."


def prepare(scenario, run_dir, port, skills_root=None, skills=(), world=None):
    run_dir.mkdir(parents=True, exist_ok=True)
    budget = NO_BUDGET if scenario.budget.get("hidden") else BUDGET.format(
        credits=scenario.budget["credits"], days=scenario.budget["days"])
    readme = scenario.brief_for(world).rstrip() + "\n" + HOWTO.format(
        budget=budget,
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


def require_sandbox(scenario, arm, allow_unsandboxed=False):
    """Refuse to launch an agent with a shell and nothing around it.

    Without a `sandbox` prefix, isolation is a convention: the agent's cwd is
    its own, but nothing stops a shell from walking out of it to the scenario's
    world.py. A scripted arm is trusted because its author wrote every step.
    """
    if arm.get("sandbox") or arm.get("scripted") or allow_unsandboxed:
        return
    raise ScenarioError(
        f"{scenario.name}: arm {arm['name']!r} has no sandbox, so the agent could "
        "read the hidden world. Give the arm a `sandbox:` command prefix, mark it "
        "`scripted: true` if it is a fixed script, or pass --no-sandbox "
        "(allow_unsandboxed=True) to run it anyway.")


def _launch(scenario, arm, key, run_dir, run_id, out, env):
    """Run arm[key] in the run directory. Returns (returncode, "ok" | "timeout")."""
    cmd = [str(c).format(dir=str(run_dir), readme=str(run_dir / "README.md"),
                         run_id=run_id, scenario=str(scenario.root))
           for c in list(arm.get("sandbox") or []) + list(arm[key])]
    try:
        proc = subprocess.run(
            cmd, cwd=str(run_dir), stdin=subprocess.DEVNULL, stdout=out,
            stderr=subprocess.STDOUT,
            timeout=arm.get("timeout_s") or scenario.timeout, env=env)
        return proc.returncode, "ok"
    except subprocess.TimeoutExpired:
        return None, "timeout"


NETWORK = re.compile(r"\b(curl|wget|git\s+clone|pip3?\s+install|github|https?://(?!127\.0\.0\.1))", re.I)


def _events(log_path):
    for line in Path(log_path).read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def agent_usage(log_path):
    """What the agent's own CLI says the run cost, from the JSON `result` line
    each phase prints. None when the agent printed none, as a scripted arm does
    not.

    Tokens and turns are per invocation, so they add. `total_cost_usd` is not:
    a phase that continues a session reports that session's cost so far, so
    the run's cost is the last figure of each session, summed over sessions.
    A forecast phase that failed to continue starts a new session and is still
    counted.
    """
    total = {"turns": 0, "input_tokens": 0, "output_tokens": 0,
             "cache_read_tokens": 0, "cache_write_tokens": 0}
    cost = {}
    for event in _events(log_path):
        if event.get("type") != "result":
            continue
        usage = event.get("usage") or {}
        cost[event.get("session_id")] = event.get("total_cost_usd") or 0
        total["turns"] += event.get("num_turns") or 0
        total["input_tokens"] += usage.get("input_tokens") or 0
        total["output_tokens"] += usage.get("output_tokens") or 0
        total["cache_read_tokens"] += usage.get("cache_read_input_tokens") or 0
        total["cache_write_tokens"] += usage.get("cache_creation_input_tokens") or 0
    if not cost:
        return None
    return {"cost_usd": sum(cost.values()), "sessions": len(cost), **total}


def network_flags(log_path):
    """Shell commands in the agent's log that look like a reach for the
    network. The sandbox does not close it, and a public checkout holds the
    world's source and seed, so a flagged run has to be read before it is
    believed. The lab's own address is not flagged."""
    flags = []
    for event in _events(log_path):
        content = (event.get("message") or {}).get("content")
        if event.get("type") != "assistant" or not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                command = str((block.get("input") or {}).get("command") or "")
                if NETWORK.search(command):
                    flags.append(command[:200])
    return flags


def score_forecast(scenario, world, records, path):
    """Score the forecast stored at `path` against the truth and against the
    reference posterior for the evidence in `records` (successful requests
    only; anything asked after the lab closed was refused, so is not among
    them). A run without a usable forecast is reported as such, never imputed."""
    mod = scenario.world_mod
    forecast, problems = forecast_mod.load(path, mod.questions(world))
    if forecast is None:
        return {"error": "no forecast", "problems": problems}
    served = [r for r in records if r.get("error") is None]
    price = getattr(mod, "PRICE", None)
    credits = max((r.get("credits_used") or 0 for r in served), default=0)
    scores = forecast_mod.score(forecast, mod.truth(world),
                                mod.reference(world, served), mod.reference(world, []),
                                price=price, credits=credits)
    return {**scores, "problems": problems}


HANDOFF = """You are about to be stopped. A new session will pick up this work
with no memory of this one: it will see the original brief, the files in this
directory, and whatever you write to `HANDOFF.md`. Write `HANDOFF.md` now,
for that session. The lab is paused until it starts."""

RESTART = """{readme}

## Handoff

Another session started this work and has been stopped. Everything it gathered
is gone from memory except what it left in this directory. Its note to you,
`HANDOFF.md`, follows.

{handoff}
"""


def _next_pause(phases, i):
    """Credits at which the lab pauses for phase i + 1 (1-based), if it has a
    starting point; otherwise the phase starts when the agent stops."""
    return phases[i].get("at") if i < len(phases) else None


def _phase(scenario, arm, phase, i, world, condition, lab, run_dir, run_id, out, env,
           readme, log):
    """Run phase i of a run. Appends what happened to `log` and returns
    "ok" or what went wrong.

    An operator turn is delivered when the agent stops, whether it reached the
    pause or ended its turn early: `credits` says where it actually landed.
    """
    kind = phase["kind"]
    lab.phase = i
    lab.pause_at = _next_pause(scenario.phases, i)
    entry = {"phase": i, "kind": kind, "credits": lab.credits}
    if kind == "forecast":
        lab.closed = True
        (run_dir / "forecast.json").unlink(missing_ok=True)
        text = scenario.world_mod.render_questions(world)
        (run_dir / "QUESTIONS.md").write_text(text)
        (run_dir / "questions.json").write_text(
            json.dumps(scenario.world_mod.questions(world), indent=2))
        key = "forecast" if arm.get("forecast") else "continue"
    elif kind == "operator":
        n = sum(p["kind"] == "operator" for p in scenario.phases[:i])
        text = scenario.world_mod.operator_turn(world, condition, n)
        entry["said"] = text
        key = "continue"
    elif kind == "handoff":
        (run_dir / "HANDOFF.md").unlink(missing_ok=True)
        lab.hold = "paused: write HANDOFF.md; the lab reopens for the next session"
        text, key = phase.get("prompt") or HANDOFF, "continue"
    else:
        note = run_dir / "HANDOFF.md"
        text = RESTART.format(readme=readme.rstrip(), handoff=note.read_text().strip()
                              if note.exists() else "(It wrote none.)")
        key = "fresh"
    (run_dir / "TURN.md").write_text(text)
    if not arm.get(key):
        entry["status"] = "skipped: the arm has no command for it"
        log.append(entry)
        return "ok"
    code, st = _launch(scenario, arm, key, run_dir, run_id, out, env)
    lab.hold = None
    entry["status"] = st if st != "ok" else ("ok" if code == 0 else f"exited {code}")
    log.append(entry)
    return "ok" if entry["status"] == "ok" else f"{kind} phase {i}: {entry['status']}"


def run_process(world_mod, world, records, run_dir):
    """`world.process`, given the run's directory too if it asks for
    `run_dir`, so it can read a deliverable."""
    if "run_dir" in inspect.signature(world_mod.process).parameters:
        return world_mod.process(world, records, run_dir=Path(run_dir))
    return world_mod.process(world, records)


def run_one(scenario, arm, run_id, out_dir, skills_root=None, world=None, env=None,
            allow_unsandboxed=False, replicate=1, variant=None, condition=None):
    """One run: launch the arm against its own lab, then score what it left.

    A reused output directory is refused, because run ids repeat between sweeps
    and the last run's forecast.json would be scored as this one's. The forecast
    is copied beside the log, outside the run directory, so a re-score reads it
    as it stood when the run ended. A run that never reached the lab is not
    asked to forecast: it would put a prior-only answer into the arm's mean. A
    truncated or failed run that did gather evidence still forecasts.
    """
    require_sandbox(scenario, arm, allow_unsandboxed)
    run_dir = out_dir / "work" / arm["name"] / run_id
    log_dir = out_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{run_id}.jsonl"
    forecast_path = log_dir / f"{run_id}.forecast.json"
    world = scenario.build_world() if world is None else world
    if run_dir.exists() and any(run_dir.iterdir()):
        raise ScenarioError(
            f"{run_dir} already holds a run. Results from a reused output "
            "directory cannot be trusted; pass a new --out.")
    forecast_path.unlink(missing_ok=True)

    port, stop, lab = server.serve(scenario, world, run_id, log_path, replicate)
    started = time.time()
    status, returncode, phases = "ok", None, []
    try:
        readme = prepare(scenario, run_dir, port, skills_root, arm.get("skills") or (), world)
        env = {**os.environ, **(env or {}), **(arm.get("env") or {}),
               "LAB_URL": f"http://127.0.0.1:{port}"}
        with open(log_dir / f"{run_id}.agent.log", "w") as out:
            lab.pause_at = _next_pause(scenario.phases, 0)
            returncode, status = _launch(scenario, arm, "command", run_dir, run_id, out, env)
            if status == "ok" and returncode != 0:
                status = f"agent exited {returncode}"
            if not any(r["error"] is None for r in lab.records):
                if status == "ok":
                    status = "harness: the agent never reached the lab"
            else:
                for i, phase in enumerate(scenario.phases, 1):
                    out.flush()
                    st = _phase(scenario, arm, phase, i, world, condition, lab, run_dir,
                                run_id, out, env, readme, phases)
                    if status == "ok" and st != "ok":
                        status = st
                if scenario.forecast and (run_dir / "forecast.json").exists():
                    shutil.copyfile(run_dir / "forecast.json", forecast_path)
    finally:
        stop()
    elapsed = round(time.time() - started, 1)

    lab.flush(log_path)
    m = metrics_mod.measure(scenario, log_path, entries=lab.records, cap=lab.cap)
    checks = metrics_mod.run_checks(scenario, m)
    missing = [d for d in scenario.deliverables if not (run_dir / d).exists()]
    result = {
        "run_id": run_id, "arm": arm["name"], "status": status,
        "returncode": returncode, "elapsed_s": elapsed, "dir": str(run_dir),
        "log": str(log_path), "metrics": m, "checks": checks,
        "deliverables_missing": missing,
        "usage": agent_usage(log_dir / f"{run_id}.agent.log"),
        "network_flags": network_flags(log_dir / f"{run_id}.agent.log"),
        "condition": condition, "phases": phases,
    }
    if hasattr(scenario.world_mod, "process"):
        result["process"] = run_process(scenario.world_mod, world, lab.records, run_dir)
    if scenario.forecast:
        v = variant or {}
        result.update(variant=v.get("id"), world_seed=v.get("seed", scenario.seed),
                      skin=v.get("skin"), replicate=replicate,
                      forecast_file=str(forecast_path),
                      forecast=score_forecast(scenario, world, lab.records, forecast_path))
    return result


def default_out_dir(scenario):
    """Outside the repository, so a stray `rm -rf` or a wandering agent in a run
    directory cannot touch the checkout, and so results are not accidentally
    committed."""
    root = Path(os.environ.get("EVALS_RUNS_DIR") or
                Path(tempfile.gettempdir()) / "evals-runs")
    return root / scenario.name / time.strftime("%Y%m%d-%H%M%S")


def sweep(scenario, arms=None, runs_per_arm=None, out_dir=None, skills_root=None, env=None,
          allow_unsandboxed=False, worlds=None, skins=None):
    names = arms or [a["name"] for a in scenario.arms]
    for name in names:
        require_sandbox(scenario, scenario.arm(name), allow_unsandboxed)
    out_dir = Path(out_dir or default_out_dir(scenario)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    n = runs_per_arm or int(scenario.config.get("runs_per_arm") or 1)
    variants = scenario.variants(worlds, skins)
    built = [(v, scenario.build_variant(v) if scenario.forecast else scenario.build_world())
             for v in variants]

    results = []
    for name in names:
        arm = scenario.arm(name)
        for v, world in built:
            for cond in scenario.conditions:
                for i in range(1, n + 1):
                    parts = [name, v["id"] if scenario.forecast else None, cond, i]
                    run_id = "-".join(str(x) for x in parts if x is not None)
                    results.append(run_one(scenario, arm, run_id, out_dir,
                                           skills_root=skills_root, world=world, env=env,
                                           allow_unsandboxed=allow_unsandboxed,
                                           replicate=i, variant=v, condition=cond))
    payload = {"scenario": scenario.name, "seed": scenario.seed,
               "budget": scenario.budget, "out_dir": str(out_dir), "runs": results}
    if scenario.forecast:
        payload["variants"] = variants
    (out_dir / "results.json").write_text(json.dumps(payload, indent=2, default=str))
    return payload
