"""Compare two PruneWatch snapshots: registrations, replacements (deregistrations) and risk changes."""
from __future__ import annotations

from .chain import to_core
from .core import analyze


def _index(record: dict) -> dict[int, dict]:
    return {n["uid"]: n for n in record["neurons"]}


def diff_subnet(old: dict, new: dict) -> dict:
    o, n = _index(old), _index(new)
    replaced, joined, left = [], [], []
    for uid in sorted(set(o) | set(n)):
        a, b = o.get(uid), n.get(uid)
        if a and b and a["hotkey"] != b["hotkey"]:
            replaced.append({"uid": uid, "old_hotkey": a["hotkey"], "new_hotkey": b["hotkey"], "new_registered_at": b["block_at_registration"]})
        elif b and not a:
            joined.append({"uid": uid, "hotkey": b["hotkey"]})
        elif a and not b:
            left.append({"uid": uid, "hotkey": a["hotkey"]})
    ro = analyze(*to_core(old))
    rn = analyze(*to_core(new))
    old_rows = {r.uid: r for r in ro.neurons}
    risk_changes = []
    replaced_uids = {x["uid"] for x in replaced}
    for r in rn.neurons:
        prev = old_rows.get(r.uid)
        if prev is None or r.uid in replaced_uids:
            continue
        if prev.prune_rank != r.prune_rank or prev.status != r.status:
            risk_changes.append(
                {
                    "uid": r.uid,
                    "hotkey": r.hotkey,
                    "status_before": prev.status,
                    "status_after": r.status,
                    "rank_before": prev.prune_rank,
                    "rank_after": r.prune_rank,
                }
            )
    return {
        "netuid": new["params"]["netuid"],
        "name": new["params"].get("name", ""),
        "block_before": old["params"]["block"],
        "block_after": new["params"]["block"],
        "replaced": replaced,
        "joined": joined,
        "left": left,
        "next_pruned_before": ro.next_pruned_uid,
        "next_pruned_after": rn.next_pruned_uid,
        "risk_changes": risk_changes,
    }


def diff_snapshots(old: dict, new: dict) -> dict:
    out = {
        "network": new.get("network"),
        "block_before": old.get("block"),
        "block_after": new.get("block"),
        "subnets": [],
    }
    for nid in sorted(set(old["subnets"]) & set(new["subnets"]), key=int):
        out["subnets"].append(diff_subnet(old["subnets"][nid], new["subnets"][nid]))
    out["subnets_added"] = sorted((int(x) for x in set(new["subnets"]) - set(old["subnets"])))
    out["subnets_removed"] = sorted((int(x) for x in set(old["subnets"]) - set(new["subnets"])))
    return out
