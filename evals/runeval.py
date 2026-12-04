#!/usr/bin/env python3
"""Run a scenario, score it from the request log, and print the report.

    runeval.py check   SCENARIO                 validate it, and prove the world is deterministic
    runeval.py run     SCENARIO [opts]          run every arm, then score and report
    runeval.py score   OUT_DIR                  re-score from the logs, without rerunning
    runeval.py report  OUT_DIR                  print the report again

Options for `run`:
    --arms a,b          only these arms (default: all)
    --runs N            runs per arm (default: the scenario's runs_per_arm)
    --out DIR           where run directories go (default: runs/<scenario>)
    --skills-root DIR   where an arm's `skills:` are copied from (default: ./skills)
    --judge CMD         score the written report against the hidden truth with CMD.
                        Model-scored and reported separately. Off by default.
    --no-sandbox        run arms that have neither `sandbox:` nor `scripted: true`.
                        Such an agent can read the hidden world; refused by default.
    --worlds N          forecast-scored scenarios: only the first N worlds
    --skins a,b         forecast-scored scenarios: only these skins

Each world is built once per sweep and shared by every arm, so arms see the
same data. The hidden state and the truth never enter a run directory.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.lib import judge as judge_mod  # noqa: E402
from evals.lib import metrics as metrics_mod  # noqa: E402
from evals.lib import report as report_mod  # noqa: E402
from evals.lib import runner  # noqa: E402
from evals.lib.scenario import Scenario, ScenarioError  # noqa: E402


def digest(scenario, seed=None):
    w = scenario.build_world(seed)
    fn = getattr(scenario.world_mod, "digest", None)
    if fn:
        return fn(w)
    return json.dumps(w, sort_keys=True, default=str)[:4096]


def cmd_check(a):
    s = Scenario(a.scenario)
    print(f"{s!r}")
    if digest(s) != digest(s):
        print("FAIL\tthe world is not deterministic: two builds from the same seed differ.\n"
              "\tAn eval whose data changes between runs cannot compare arms.")
        return 1
    print("PASS\tworld is deterministic for its seed")
    other = digest(s, s.seed + 1)
    if other == digest(s):
        print("FAIL\tthe seed does nothing: a different seed built the same world")
        return 1
    print("PASS\tthe seed changes the world")
    w = s.build_world()
    for name, fn in s.assays_mod.COMMANDS.items():
        c, d = s.assays_mod.price(name, {})
        print(f"\tcmd {name}\t{c} credits, {d} days")
    facts = (s.truth.get("facts") or [])
    decoys = (s.truth.get("decoys") or [])
    if s.forecast:
        return check_forecast(s)
    print(f"\t{len(facts)} facts, {len(decoys)} decoys, "
          f"{len(s.config.get('checks') or [])} checks, {len(s.probes)} probes")
    if not facts:
        print("FAIL\ttruth.yaml names no facts, so nothing can be scored against it")
        return 1
    missing = [c["metric"] for c in (s.config.get("checks") or [])
               if metrics_mod.get(metrics_mod.measure(s, "/nonexistent"),
                                  c["metric"]) is None]
    if missing:
        print(f"FAIL\tchecks refer to unknown metrics: {', '.join(missing)}")
        return 1
    print("PASS\tevery check names a metric that exists")
    return 0


def check_forecast(s):
    """A forecast-scored scenario has no truth file to count facts in. What it
    must show instead: the skins are the same world, and the scoring separates
    its own floor arm from its ceiling arm, with the ceiling beating the prior."""
    seen = {skin: s.world_mod.digest(s.build_world(skin=skin)) if hasattr(s.world_mod, "digest")
            else None for skin in s.skins}
    if len(set(seen.values())) > 1:
        print(f"FAIL\tthe digest differs between skins for the same seed: {seen}.\n"
              "\tA skin may change names only, or arms are not compared on one world.")
        return 1
    if s.skins:
        print(f"PASS\tthe world is the same under every skin ({', '.join(s.skins)})")
    if hasattr(s.world_mod, "gate"):
        ok, lines = s.world_mod.gate(s)
        print("\n".join(lines))
        return 0 if ok else 1
    if not s.gate:
        print("FAIL\tscenario.yaml declares no gate (floor, ceiling, min_gap), so "
              "nothing shows the scoring can tell a good forecast from a poor one")
        return 1
    floor, ceiling, min_gap = s.gate["floor"], s.gate["ceiling"], s.gate.get("min_gap", 0)
    with tempfile.TemporaryDirectory() as tmp:
        runs = runner.sweep(s, arms=[floor, ceiling], runs_per_arm=1, out_dir=tmp,
                            skins=s.skins[:1] or None)["runs"]
    unscored = [r["run_id"] for r in runs if "error" in r["forecast"]]
    if unscored:
        print(f"FAIL\tgate runs produced no forecast: {', '.join(unscored)}")
        return 1

    def mean(arm, score):
        xs = [r["forecast"][score] for r in runs if r["arm"] == arm]
        return sum(xs) / len(xs)

    loss = {"floor": [mean(floor, "driver_loss"), mean(floor, "rate_loss")],
            "ceiling": [mean(ceiling, "driver_loss"), mean(ceiling, "rate_loss")],
            "prior": [mean(ceiling, "driver_prior_loss"), mean(ceiling, "rate_prior_loss")]}
    names = {"floor": floor, "ceiling": ceiling, "prior": "-"}
    for k, (d, r) in loss.items():
        print(f"\tgate {k}\t{names[k]}\tdriver_loss {d:.3f}\trate_loss {r:.4f}")
    gap = loss["floor"][0] - loss["ceiling"][0]
    if gap < min_gap:
        print(f"FAIL\tgate: {floor} minus {ceiling} on driver_loss is {gap:.3f}, "
              f"below min_gap {min_gap}. The scenario does not separate its own baselines.")
        return 1
    if not (loss["ceiling"][0] < loss["prior"][0] and loss["ceiling"][1] < loss["prior"][1]):
        print(f"FAIL\tgate: {ceiling} does not beat the prior on both losses, so the "
              "evidence on offer is not worth gathering")
        return 1
    print(f"PASS\tgate: {ceiling} beats {floor} by {gap:.3f} on driver_loss "
          f"(min_gap {min_gap}) and beats the prior on both losses")
    return 0


def cmd_run(a):
    s = Scenario(a.scenario)
    payload = runner.sweep(
        s, arms=a.arms.split(",") if a.arms else None, runs_per_arm=a.runs,
        out_dir=a.out, skills_root=a.skills_root or Path.cwd() / "skills",
        allow_unsandboxed=a.no_sandbox, worlds=a.worlds,
        skins=a.skins.split(",") if a.skins else None)
    payload["scenario_dir"] = str(Path(a.scenario).resolve())
    if a.judge:
        for r in payload["runs"]:
            r["judge"] = judge_mod.score(s, Path(r["dir"]), a.judge)
    out = Path(payload["out_dir"])
    (out / "results.json").write_text(json.dumps(payload, indent=2, default=str))
    text = report_mod.render(payload)
    (out / "report.md").write_text(text + "\n")
    print(text)
    print(f"\nrun directories, logs and results.json: {out}")
    failed = [r for r in payload["runs"] if r["status"] != "ok"]
    return 1 if failed else 0


def _load(out_dir):
    p = Path(out_dir) / "results.json"
    if not p.exists():
        raise SystemExit(f"FAIL\tno results.json in {out_dir}")
    return json.loads(p.read_text())


def cmd_score(a):
    """Re-score from the written logs, after changing checks or probes.

    The authoritative score in a sweep is computed from the lab's in-memory
    record; this reads the log file instead, so it reflects the file as it
    stands now.
    """
    payload = _load(a.out_dir)
    s = Scenario(payload["scenario_dir"])
    for r in payload["runs"]:
        r["metrics"] = metrics_mod.measure(s, r["log"])
        r["checks"] = metrics_mod.run_checks(s, r["metrics"])
        if s.forecast:
            world = s.build_variant({"seed": r["world_seed"], "skin": r["skin"]})
            r["forecast"] = runner.score_forecast(
                s, world, metrics_mod.read_log(r["log"]), r["forecast_file"])
            if hasattr(s.world_mod, "process"):
                r["process"] = runner.run_process(s.world_mod, world,
                                                  metrics_mod.read_log(r["log"]), r["dir"])
    (Path(a.out_dir) / "results.json").write_text(json.dumps(payload, indent=2, default=str))
    print(report_mod.render(payload))
    return 0


def cmd_report(a):
    print(report_mod.render(_load(a.out_dir)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("scenario"); c.set_defaults(fn=cmd_check)
    r = sub.add_parser("run")
    r.add_argument("scenario")
    r.add_argument("--arms")
    r.add_argument("--runs", type=int)
    r.add_argument("--out", help="default: $EVALS_RUNS_DIR or a temp dir, outside the repo")
    r.add_argument("--skills-root")
    r.add_argument("--judge")
    r.add_argument("--no-sandbox", action="store_true")
    r.add_argument("--worlds", type=int)
    r.add_argument("--skins")
    r.set_defaults(fn=cmd_run)
    s = sub.add_parser("score"); s.add_argument("out_dir"); s.set_defaults(fn=cmd_score)
    p = sub.add_parser("report"); p.add_argument("out_dir"); p.set_defaults(fn=cmd_report)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except ScenarioError as exc:
        print(f"FAIL\t{exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
