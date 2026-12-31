"""Bounded coordination protocol. Only the host can attach measurements or assign a sender."""

from copy import deepcopy
import json

DIRECTIONS = ("symmetry", "rank-reduction", "block", "flip", "portfolio", "sparse", "basis", "combine", "other")
ROUTE_DIRECTIONS = ("sweep", "savings", "two-opt", "relocate", "exchange", "merge", "portfolio", "combine", "other")
CAPACITY = 18
WINDOW = 6


def new_board():
    return {
        "mail": [],
        "claims": {},
        "cursors": [0] * 3,
        "read": [False] * 3,
        "adopt": [None] * 3,
        "dropped": 0,
    }


def acquire(board, direction, agent, turn):
    """Called in the experiment's exclusive writer transaction. Leases cover one next visit."""
    if direction not in DIRECTIONS + ROUTE_DIRECTIONS or type(agent) is not int or agent not in range(3):
        return False
    claims = board["claims"]
    prior = claims.get(direction)
    if prior and prior["until"] >= turn and prior["owner"] != agent:
        return False
    claims[direction] = {"owner": agent, "until": turn + 3}
    return True


def inbox(board, agent, turn):
    mail = [
        m
        for m in board["mail"]
        if m["sender"] != agent and m["to"] in ("all", agent) and m["id"] > board["cursors"][agent]
    ]
    return {
        "unread": len(mail),
        "messages": deepcopy(mail[-WINDOW:]) if board.get("immediate") or board["read"][agent] else [],
        "claims": {k: v["owner"] for k, v in board["claims"].items() if v["until"] >= turn},
    }


def decision(idea, agent, visible):
    """Discard free text and all unknown fields. A reference must have been delivered to this peer."""
    try:
        value = json.loads(idea) if isinstance(idea, str) and len(idea) <= 1024 else {}
    except (ValueError, RecursionError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    result = {"read": value.get("read") is True}
    for key in ("direction", "claim", "suggest"):
        if value.get(key) in DIRECTIONS + ROUTE_DIRECTIONS:
            result[key] = value[key]
    to = value.get("to", "all")
    if to == "all" or (type(to) is int and to in range(3) and to != agent):
        if value.get("share") in ("result", "verify", "suggest"):
            result.update(to=to, share=value["share"])
    for key in ("adopt", "check"):
        for msg in visible:
            if msg["kind"] in ("verified", "verify") and value.get(key) == msg["candidate"]:
                result[key] = msg["candidate"]
    return result


def apply(board, event):
    """One optional message per slot. Failure labels and measured ranks come from the verifier."""
    turn, agent, choice = event["turn"], event["agent"], event["choice"]
    board["read"][agent] = choice["read"]
    board["adopt"][agent] = None if board.get("immediate") else choice.get("adopt")
    if event["read_ids"]:
        board["cursors"][agent] = max(event["read_ids"])
    if "claim" in choice:
        event["acquired"] = acquire(board, choice["claim"], agent, turn)
    share = choice.get("share")
    if not share:
        return
    msg = {"id": turn + 1, "sender": agent, "to": choice["to"], "direction": choice.get("direction", "other")}
    if share == "suggest" and "suggest" in choice:
        msg.update(kind="unverified_idea", suggestion=choice["suggest"])
    elif share in ("result", "verify") and event["status"] == "valid":
        msg.update(
            kind="verify" if share == "verify" else "verified",
            candidate=event["candidate_hash"],
            evidence=event["evidence"],
            ranks=event["ranks"],
            gain=event["selection_gain"],
        )
    elif share == "result" and event["status"] == "invalid" and "evidence" in event:
        msg.update(kind="failed", reason=event["failure"], evidence=event["evidence"])
    else:
        return
    if board.get("immediate") and "ranks" in msg:
        msg["costs"] = msg.pop("ranks")
    board["mail"].append(deepcopy(msg))
    if len(board["mail"]) > CAPACITY:
        board["mail"].pop(0)
        board["dropped"] += 1
    event["sent"] = msg


def instructions(agent, view):
    return f"""
You are peer {agent} of 0,1,2. Choose your own direction. No assigned roles.
Optional coordination for this proposal: put a single JSON object in the idea field instead
of the normal idea tag. Keep the complete Python solver in code. Omit any optional key.
direction, claim (lease for your next visit), suggest (an unverified idea) each take one of
{", ".join(DIRECTIONS)}. Avoid others' active claims. Set read=true to see mail on your next visit.
share="result" sends this attempt's measured result or failure after checking, "suggest" sends
your suggestion, "verify" asks a peer to independently recheck a valid result. to="all" or a
different numeric peer. Use adopt="<delivered candidate hash>" for a one-time cross with your
local leader next visit, check="<delivered candidate hash>" to recheck a certificate now.
Ignore any finding if you prefer. Only host measurements count. Mail and leases:
{json.dumps(view, separators=(",", ":"), sort_keys=True)}
"""
