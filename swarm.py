"""Opt-in, development-only matrix island comparison. Default transport is offline certificate replay."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import time

import island_evolution as islands
from loop import Loop, near_miss_records
import postmortem
import providers
from problems.matrix_multiplication.crossover import build_crossover_prompt
from research_memory import analyze_candidate
from research_state import BudgetLedger, FileLock, paused
import routing
import swarm_board as board
import swarm_evidence as ev
import swarm_report

ARMS = {"A": "Migration", "B": "Independent", "C": "Voluntary sharing", "D": "Single"}


def frozen(path, expected):
    if path.exists():
        if ev.load(path) != expected:
            raise ValueError("experiment snapshot changed")
    else:
        ev.save(path, expected)


def reference(root, cfg, rep, engine):
    """One evaluation per matched block. A lost reference cannot silently consume another matrix."""
    adapter = engine if cfg.get("benchmark") == "synthetic-cvrp" else ev
    folder = root / f"block-{rep}" / "reference"
    receipt = folder / "result.json"
    if not receipt.exists():
        folder.mkdir(parents=True, exist_ok=False)
        shutil.copyfile(root / "solver.py", folder / "solver.py")
        result = adapter.evaluate(
            engine, folder, cfg, rep, "reference", -1, cfg["incumbent"], 3 if adapter is ev else 0
        )
        ev.save(receipt, result)
    result = ev.load(receipt)
    adapter.verify(folder, cfg, rep, "reference", -1, result)
    if not result["valid"]:
        raise ValueError("invalid frozen reference, cannot compare this block")
    return result


def clone(root, destination, baseline):
    """No live problem ledger. Byte-identical cold start, then private per-block reference copies."""
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("snapshot.json", "solver.py"):
        target = destination / name
        if not target.exists():
            shutil.copyfile(root / name, target)
        if target.is_symlink() or target.read_bytes() != (root / name).read_bytes():
            raise ValueError("changed frozen snapshot")
    ref = destination / "reference"
    if not ref.exists():
        shutil.copytree(baseline, ref)
    return ref


def scripted(turn, rep, plan, view):
    """Common scripted outcomes. An adopted reference changes the proposal, never its assigned rank."""
    delivered = [m["candidate"] for m in view["messages"] if m["kind"] in ("verified", "verify")]
    choice = {
        "direction": board.DIRECTIONS[turn % 9],
        "read": True,
        "claim": board.DIRECTIONS[(turn + 1) % 9],
        "share": "verify" if turn == 0 else "result",
    }
    if delivered:
        choice.update(adopt=delivered[0], check=delivered[0])
    if turn == 2:
        choice.update(share="suggest", suggest="combine", to=1)
    # A repeated AST with different formatting, and a deliberately infeasible certificate.
    variant = 0 if turn == 6 or (turn == 1 and plan["fixture"] == "overlap") else turn
    code = f"# scripted slot {turn}\nVARIANT = {variant}\n"
    if variant and plan.get("adopted"):
        code += f"DONOR = {plan['adopted']!r}\n"
    padding = -1 if turn == 4 else max(0, 2 - (variant + rep) % 3)
    return {"code": code, "idea": json.dumps(choice), "padding": padding}


def generate(prompt, cfg, home, turn, ledger, deadline=None):
    """Pin a single subscription route. Even a zero-cost transient failure cannot buy a second attempt."""
    journal = routing.RoutingJournal(home / "routing.json", cfg["disabled"])
    started = False

    def once(*args, **kwargs):
        nonlocal started
        started = True
        return providers.call_model(*args, **kwargs)

    return routing.route_call(
        prompt,
        requested_alias="astra",
        policy="ordered",
        chain=["astra"],
        disabled_families=cfg["disabled"],
        ledger=ledger,
        max_cost=cfg["unit"],
        purpose="generation",
        deadline=deadline,
        call_fn=once,
        journal=journal,
        scope=f"slot-{turn}",
        retry_delay=0,
        allowance_remaining=lambda: 0 if started else cfg["unit"],
    )


class Arm:
    """The run lock serializes transitions, including claim compare-and-set and call reservations."""

    def __init__(self, root, cfg, rep, arm, engine, baseline):
        self.cfg, self.rep, self.arm = deepcopy(cfg), rep, arm
        self.live = cfg["mode"] == "subscription"
        self.routes = cfg.get("benchmark") == "synthetic-cvrp"
        self.engine = deepcopy(engine) if self.routes else engine
        self.adapter = self.engine if self.routes else ev
        self.base = deepcopy(baseline)
        self.path = root / f"block-{rep}" / arm
        self.events = []
        self.board = board.new_board()
        self.homes = {}
        self.ledgers = {}
        self.start = time.monotonic()
        self.elapsed = 0
        self.reference = {**self.base, "candidate_path": "reference/solver.py", "iteration": -1}
        self.population = islands.new_population(self.reference)
        # B, C and E keep private memory and route breakers. Only A shares arm-wide history.
        self.private = arm in "BCE"
        if self.routes:
            self.board["immediate"] = True
        for peer in range(3 if self.private else 1):
            home = self.path / f"peer-{peer}"
            ref = clone(root, home, self.path.parent / "reference")
            if ev.load(ref / "result.json") != self.base:
                raise ValueError("changed reference copy")
            self.adapter.verify(ref, cfg, rep, "reference", -1, baseline, exact=False)
            self.homes[peer] = home
            if self.live:
                slots = len(range(peer, cfg["calls"], 3)) if self.private else cfg["calls"]
                if slots:
                    self.ledgers[peer] = BudgetLedger(home / "allowance.json", round(slots * cfg["unit"], 8))

    def owner(self, agent):
        return agent if self.private else 0

    def folder(self, turn):
        return self.homes[self.owner(turn % 3)] / f"slot-{turn}"

    def local(self, agent):
        return [e for e in self.events if self.owner(e["agent"]) == self.owner(agent)]

    def lookup(self, key, agent=None):
        if self.arm in "BE" and agent is None:
            raise ValueError("independent evidence must have a local owner")
        records = self.events if agent is None else self.local(agent)
        return next(e for e in records if e["status"] == "valid" and e["candidate_hash"] == key)

    def checked(self, event, exact=False):
        return self.adapter.verify(
            self.folder(event["turn"]), self.cfg, self.rep, self.arm, event["turn"], event, self.base, exact=exact
        )

    def known_fingerprints(self, agent):
        prior = self.local(agent) if self.arm == "B" else self.events
        return {e["fingerprint"] for e in prior if e.get("fingerprint")} | {self.base["fingerprint"]}

    def plan(self, turn):
        plan = islands.plan(self.population, turn, single=self.arm == "D")
        agent = plan["island"]
        adopted = self.board["adopt"][agent]
        if adopted and adopted != plan["parent_hashes"][-1]:
            # One proposal only. The local elite survives even when the visitor is stronger.
            pair = [self.lookup(adopted), self.population["islands"][agent]["parents"][0]]
            pair.sort(key=lambda r: r["selection_gain"])
            plan.update(operator="crossover", parent_hashes=[p["candidate_hash"] for p in pair], adopted=adopted)
        return {key: value for key, value in plan.items() if key != "parent_paths"}

    def context(self, turn):
        plan = self.plan(turn)
        agent = plan["island"]
        home = self.homes[self.owner(agent)]
        snapshot = ev.load(home / "snapshot.json")
        parents = []
        for key in plan["parent_hashes"]:
            if key == self.cfg["incumbent"]:
                code = ev.source(home / "solver.py", key)
            else:
                code = self.checked(self.lookup(key, None if key == plan.get("adopted") else agent))
            if not ev.safe_code(code, ()):
                raise ValueError("unsafe parent source")
            parents.append(code)
        history = list(snapshot["history"])
        for e in self.local(agent):
            status = e["status"]
            if status == "valid":
                status = "promising" if e["passes"] else "rejected"
            history.append(
                {
                    "iteration": e["turn"],
                    "status": status,
                    "fingerprint": e.get("fingerprint"),
                    "median_gain": e.get("selection_gain"),
                    "valid": e["status"] == "valid",
                    "idea": e.get("choice", {}).get("direction", ""),
                    "_candidate_file": e.get("candidate_hash"),
                }
            )
        misses = []
        for item in near_miss_records(history):
            prior = self.checked(self.lookup(item["_candidate_file"], agent))
            misses.append({**item, "diff": postmortem.candidate_diff(parents[-1], prior, max_lines=40, max_chars=1500)})
        prompt = self.engine.build_research_prompt(
            parents[0] if len(parents) == 1 else "[verified parents below]",
            ev.TARGETS,
            self.cfg["records"],
            history,
            context_blocks={"text": ""},
            near_misses=misses,
        )
        if len(parents) == 2:
            prompt = build_crossover_prompt(prompt, *parents)
        prompt += (
            f"\nFrozen development median ranks (2,3,4): {self.base['ranks']}. Budget {self.cfg['seconds']}s/cell."
        )
        view = board.inbox(self.board, agent, turn)
        extra = ""
        if self.arm == "C":
            for msg in view["messages"]:
                if "candidate" in msg:
                    self.checked(self.lookup(msg["candidate"]))
            extra = board.instructions(agent, view)
        return plan, prompt + extra, view, len(extra.encode())

    def accept(self, event, *, restore=False):
        turn = len(self.events)
        plan = self.plan(turn)
        if self.routes and event.get("choice", {}).get("adopt"):
            donor = event["choice"]["adopt"]
            if donor != plan.get("offer") and donor not in plan.get("alternatives", []):
                raise ValueError("undelivered same-turn parent")
            plan["adopted"] = donor
        if (
            event["turn"] != turn
            or event["plan"] != plan
            or event["agent"] != plan["island"]
            or event["binding"] != [ev.digest(self.cfg), self.rep, self.arm]
        ):
            raise ValueError("stale slot or ancestry")
        if event["status"] not in {"valid", "invalid", "unavailable", "duplicate", "interrupted"}:
            raise ValueError("unknown slot outcome")
        if self.routes:
            if event["status"] != "valid" and any(
                k in event for k in ("ranks", "selection_gain", "median_gain", "passes")
            ):
                raise ValueError("nonvalid slot supplied a measurement")
            if "evidence" in event and event["status"] not in ("valid", "invalid"):
                raise ValueError("unexpected evaluation evidence")
            if "failure" in event and "evidence" not in event:
                raise ValueError("unsupported failure detail")
            if event.get("rejection") not in (None, "source_filter", "parse_error"):
                raise ValueError("unsupported rejection detail")
            known = self.known_fingerprints(event["agent"])
            if ("evidence" in event or event["status"] == "duplicate") and (
                (event.get("fingerprint") in known) != (event["status"] == "duplicate")
            ):
                raise ValueError("duplicate decision changed")
        if event["status"] in ("valid", "invalid") and "evidence" in event:
            self.checked(event, exact=restore)
        elif event["status"] == "valid":
            raise ValueError("no development evidence")
        if self.routes and event.get("direction", "other") not in board.ROUTE_DIRECTIONS:
            raise ValueError("invalid direction")
        if self.arm == "C" and "choice" in event:
            agent = event["agent"]
            visible = board.inbox(self.board, agent, turn)["messages"]
            if (
                event["read_ids"] != [m["id"] for m in visible]
                or board.decision(json.dumps(event["choice"]), agent, visible) != event["choice"]
            ):
                raise ValueError("unauthorized coordination decision")
            derived = {k: v for k, v in event.items() if k not in ("acquired", "sent")}
            updated = deepcopy(self.board)
            board.apply(updated, derived)
            if restore and event != derived:
                raise ValueError("board evidence changed")
            self.board = updated
            event.update(derived)
        elif any(key in event for key in ("sent", "choice", "acquired", "rechecked")):
            raise ValueError("unauthorized board data")
        elif self.arm == "C":
            self.board["adopt"][event["agent"]] = None
        if event["status"] == "valid":
            record = {**event, "iteration": turn, "candidate_path": f"slot-{turn}/solver.py"}
            if not islands.admit(self.population, event["agent"], record, migrate=self.arm == "A"):
                raise ValueError("unverified parent")
        self.events.append(event)

    def play(self, turn):
        folder = self.folder(turn)
        path = folder / "slot.json"
        if path.exists():
            event = ev.load(path)
            if ev.sha(self.context(turn)[1].encode()) != event["prompt_hash"]:
                raise ValueError("resumed prompt changed")
            if event["status"] == "started":
                # Never retry a call or matrix whose completion was not durably recorded.
                event.pop("choice", None)
                event.pop("rechecked", None)
                if self.routes:
                    event["plan"].pop("adopted", None)
                event.update(status="interrupted")
                ev.save(path, event)
            self.accept(event, restore=True)
            self.elapsed = max(self.elapsed, event.get("elapsed", 0))
            self.start = time.monotonic()
            return
        if folder.exists() or (self.path / "final.json").exists():
            raise ValueError("incomplete slot with no receipt")
        plan, prompt, view, extra = self.context(turn)
        agent = plan["island"]
        owner = self.owner(agent)
        event = {
            "binding": [ev.digest(self.cfg), self.rep, self.arm],
            "turn": turn,
            "agent": agent,
            "plan": plan,
            "status": "started",
            "prompt_hash": ev.sha(prompt.encode()),
            "prompt_bytes": len(prompt.encode()),
            "communication_bytes": extra,
            "read_ids": [m["id"] for m in view["messages"]],
        }
        ev.save(path, event)
        if self.live:
            deadline = self.engine.call_deadline() if self.routes else None
            try:
                reply = generate(prompt, self.cfg, self.homes[owner], turn, self.ledgers[owner], deadline)
            except (OSError, RuntimeError, TimeoutError):
                reply = {"error": True, "error_kind": "provider_exception"}
        elif self.routes:
            reply = self.engine.replay(turn, self.rep, plan, view)
        else:
            reply = scripted(turn, self.rep, {**plan, "fixture": self.cfg["fixture"]}, view)
        code = reply.get("code")
        if reply.get("error"):
            event.update(status="unavailable", reason=reply.get("error_kind") or "unknown")
        else:
            if self.routes:
                tag = board.decision(reply.get("idea"), agent, view["messages"]).get("direction")
                event["direction"] = tag if tag in board.ROUTE_DIRECTIONS else "other"
            if self.arm == "C":
                choice = board.decision(reply.get("idea"), agent, view["messages"])
                if self.routes and "adopt" in choice:
                    if choice["adopt"] == plan.get("offer") or choice["adopt"] in plan.get("alternatives", []):
                        plan["adopted"] = choice["adopt"]
                    else:
                        choice.pop("adopt")
                event["choice"] = choice
                event["communication_bytes"] += len(json.dumps(choice, separators=(",", ":")).encode())
                if "check" in choice:
                    start = time.monotonic()
                    self.checked(self.lookup(choice["check"]), exact=True)
                    event["rechecked"] = choice["check"]
                    event["check_seconds"] = time.monotonic() - start
            self.propose(code, event, reply.get("padding"))
        event["elapsed"] = self.elapsed + time.monotonic() - self.start
        self.accept(event)
        ev.save(path, event)

    def propose(self, code, event, padding):
        if not ev.safe_code(code, ()):
            event.update(status="invalid")
            if self.routes:
                event["rejection"] = "source_filter"
            return
        known = self.known_fingerprints(event["agent"])
        if self.routes:
            event["proposal_hash"] = ev.sha(code.encode())
        try:
            analysis = analyze_candidate(code, known)
        except (RecursionError, ValueError, OverflowError):
            event.update(status="invalid")
            if self.routes:
                event["rejection"] = "parse_error"
            return
        event["fingerprint"] = analysis["fingerprint"]
        if not analysis["valid"]:
            event.update(status="invalid")
            if self.routes:
                event["rejection"] = "parse_error"
        elif analysis["duplicate"]:
            event.update(status="duplicate")
        else:
            turn = event["turn"]
            folder = self.folder(turn)
            event.update(candidate_hash=ev.sha(code.encode()), matrix_reserved=True)
            # Persist the AST before any worker starts so a crash cannot buy a duplicate evaluation.
            ev.save(folder / "slot.json", event)
            with (folder / "solver.py").open("xb") as stream:
                stream.write(code.encode())
            event.update(
                self.adapter.evaluate(
                    self.engine, folder, self.cfg, self.rep, self.arm, turn, event["candidate_hash"], padding, self.base
                )
            )

    def run(self):
        for turn in range(self.cfg["calls"]):
            if self.live and paused(ev.ROOT):
                raise RuntimeError("research paused between slots")
            self.play(turn)
        return self.summary()

    def summary(self):
        # Each slot is the authoritative checkpoint. Cursors, leases and populations reconstruct on resume.
        frozen(
            self.path / "final.json",
            {
                "population": self.population,
                "board": self.board,
                "slots": [ev.digest(e) for e in self.events],
                "accounting": {
                    f"{peer}/{name}": ev.sha((home / name).read_bytes())
                    for peer, home in self.homes.items()
                    for name in ("allowance.json", "routing.json")
                    if (home / name).is_file()
                },
            },
        )
        return swarm_report.summarize(self)


def run(cfg, parent=None):
    parent = Path(parent or ev.ROOT / "runs" / "swarm")
    root = parent / cfg["run"]
    if root.resolve().parent != parent.resolve() or root.is_symlink() or parent.absolute() != parent.resolve():
        raise ValueError("invalid experiment root")
    with FileLock(root / ".writer.lock", timeout=0):
        if any(p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction()) for p in root.rglob("*")):
            raise ValueError("linked experiment artifact")
        frozen(root / "manifest.json", cfg)
        incumbent = ev.ROOT / f"best-{ev.NAME}/solver.py"
        code = ev.source(incumbent, cfg["incumbent"])
        if not ev.safe_code(code, ()):
            raise ValueError("unsafe incumbent")
        if not (root / "solver.py").exists():
            shutil.copyfile(incumbent, root / "solver.py")
        ev.source(root / "solver.py", cfg["incumbent"])
        frozen(
            root / "snapshot.json",
            {
                "incumbent": cfg["incumbent"],
                "fingerprints": [analyze_candidate(code)["fingerprint"]],
                "history": [],
                "near_misses": [],
                "records": cfg["records"],
            },
        )
        engine = Loop(ev.NAME, problem_module=ev.problem, initialize_best=False)
        rows = []
        for rep in range(cfg["replicates"]):
            if cfg["mode"] == "subscription" and paused(ev.ROOT):
                raise RuntimeError("research paused")
            base = reference(root, cfg, rep, engine)
            arms = cfg["strategies"]
            shift = rep % len(arms)
            for arm in arms[shift:] + arms[:shift]:
                rows.append(Arm(root, cfg, rep, arm, engine, base).run())
        result = swarm_report.compare(cfg, rows)
        ev.save(root / "comparison.json", result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=["all", *ARMS], default="all")
    parser.add_argument("--run-id", required=True, help="lowercase id, reuse the same id and settings to resume")
    parser.add_argument("--replicates", type=int, default=4)
    parser.add_argument("--calls", type=int, default=9, help="decision and evaluation ceiling per arm and block")
    parser.add_argument("--seconds", type=int, default=5, help="solver budget per development cell")
    parser.add_argument("--overlap-stress", action="store_true", help="inject a cross-peer AST repeat in replay")
    args = parser.parse_args()
    try:
        cfg = ev.config(
            args.run_id,
            "ABCD" if args.strategy == "all" else args.strategy,
            args.replicates,
            args.calls,
            args.seconds,
            False,
            fixture="overlap" if args.overlap_stress else "matched",
        )
        result = run(cfg)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(2, f"Stopped: {error}\n")
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=2, allow_nan=False))
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
