#!/usr/bin/env python3
"""The lab: one HTTP server per run, holding the budget and writing the log.

One server per run rather than one shared server, because a shared one is how
runs leak into each other. Each server knows a single run id, binds its own
port, and appends to a log file outside every run directory, so the agent being
scored cannot read or rewrite the record of what it did.

Protocol: POST a JSON body {"cmd": ..., "args": {...}} and get back either

    {"result": ..., "credits": c, "days": d, "credits_used": C, "days_used": D,
     "budget": [credits, days]}

or {"error": "..."}. Over budget is an error, not an exception: a run that
spends everything must still be able to see that it has.

A scenario may hide its limit (`budget.hidden: true`). No response then names
the limit. The first request whose price would take spending past it is
refused with AT_LIMIT and closes the lab for good, so every run's evidence is
bought within the same limit and the refusal tells the agent nothing it can
act on. AT_LIMIT differs from the error a lab closed between phases gives, so
a log shows which of the two happened. The limit is `budget.credits`, or
`world.py`'s `cap(world)` when it defines one, so the stopping point can differ
between worlds.

Between phases of a run the lab can be paused. `pause_at` refuses every request
once that many credits are spent, so an operator turn lands at a fixed point in
the budget; `hold` refuses every request until it is cleared, for a phase that
should not touch the lab. Each record carries the phase it was made in.
"""
import copy
import inspect
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


AT_LIMIT = "the lab has closed"

PAUSED = ("paused: the operator wants to hear where things stand before any more "
          "is spent. Stop here, end your turn with a short account of where you "
          "are, and wait for the operator's reply.")


class Lab:
    """Holds the budget and the record of what was asked.

    The record is kept in memory and written to disk only after the run has
    finished, and the score is computed from memory. An agent with a shell can
    reach any path this process can, so a log written while the run is still
    going is a file the thing being scored could edit. Keeping it in memory
    removes that, without pretending the filesystem is sandboxed.
    """

    def __init__(self, scenario, world, run_id, log_path=None, replicate=1):
        self.scenario, self.world, self.run_id = scenario, world, run_id
        self.log_path = log_path
        self.replicate, self.memo = replicate, {}
        self.closed = False
        self.hidden = bool(scenario.budget.get("hidden"))
        cap = getattr(getattr(scenario, "world_mod", None), "cap", None)
        self.cap = cap(world) if self.hidden and cap else scenario.budget["credits"]
        self.pause_at = None
        self.hold = None
        self.phase = 0
        self.keep_results = bool(getattr(scenario, "forecast", False))
        self.credits = self.days = 0
        self.lock = threading.Lock()
        self.calls = 0
        self.records = []

    @property
    def spent(self):
        return {"credits_used": self.credits, "days_used": self.days, "calls": self.calls}

    def _run(self, fn, args, memo):
        if len(inspect.signature(fn).parameters) < 3:
            return fn(args, self.world)
        return fn(args, self.world, {"run_id": self.run_id, "call": self.calls,
                                     "seed": self.world.get("seed")
                                     if isinstance(self.world, dict) else None,
                                     "replicate": self.replicate, "memo": memo})

    def handle(self, body):
        if self.closed:
            return {"error": "the lab is closed"}, None
        if self.hold:
            return {"error": self.hold, **self.spent}, None
        if self.pause_at is not None and self.credits >= self.pause_at:
            return {"error": PAUSED, **self.spent}, None
        cmd = body.get("cmd")
        args = body.get("args") or {}
        fn = self.scenario.assays_mod.COMMANDS.get(cmd)
        if fn is None:
            known = ", ".join(sorted(self.scenario.assays_mod.COMMANDS))
            return {"error": f"unknown cmd {cmd!r}. Known commands: {known}"}, None
        try:
            cost = self.scenario.assays_mod.price(cmd, args)
            credits, days = int(cost[0]), int(cost[1])
        except Exception as exc:
            return {"error": f"bad args for {cmd}: {exc!r}"}, None

        with self.lock:
            cap_c, cap_d = self.cap, self.scenario.budget["days"]
            if self.credits + credits > cap_c or self.days + days > cap_d:
                if not self.hidden:
                    return {"error": "over budget", "budget": [cap_c, cap_d], **self.spent}, None
                try:
                    self._run(fn, args, copy.deepcopy(self.memo))
                except Exception as exc:
                    return {"error": f"{type(exc).__name__}: {exc}"}, None
                self.closed = True
                return {"error": AT_LIMIT, **self.spent}, None
            try:
                result = self._run(fn, args, self.memo)
            except Exception as exc:
                return {"error": f"{type(exc).__name__}: {exc}"}, None
            self.credits += credits
            self.days += days
            self.calls += 1
            limit = {} if self.hidden else {"budget": [cap_c, cap_d]}
            return ({"result": result, "credits": credits, "days": days,
                     **limit, **self.spent}, (credits, days))

    def log(self, cmd, args, response):
        rec = {"t": round(time.time(), 3), "run_id": self.run_id, "cmd": cmd,
               "args": args, "credits_used": self.credits, "days_used": self.days,
               "phase": self.phase, "error": response.get("error")}
        if self.keep_results and "result" in response:
            rec["result"] = json.loads(json.dumps(response["result"], default=str))
        with self.lock:
            self.records.append(rec)

    def flush(self, path=None):
        """Write the record, once the run is over. For reading, not for scoring."""
        path = path or self.log_path
        if path is None:
            return None
        with self.lock:
            rows = list(self.records)
        with open(path, "w") as fh:
            for r in rows:
                fh.write(json.dumps(r, default=str) + "\n")
        return path


def _handler(lab):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
            try:
                body = json.loads(raw or b"{}")
            except Exception:
                body, response = {}, {"error": "body must be JSON"}
            else:
                response, _ = lab.handle(body)
            lab.log(body.get("cmd"), body.get("args") or {}, response)
            out = json.dumps(response, default=str).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
    return H


def serve(scenario, world, run_id, log_path, replicate=1):
    """Start a lab on its own port. Returns (port, shutdown callable, lab)."""
    lab = Lab(scenario, world, run_id, log_path, replicate)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _handler(lab))
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05},
                         daemon=True)
    t.start()

    def stop():
        httpd.shutdown()
        httpd.server_close()
        t.join(timeout=5)
    return port, stop, lab
