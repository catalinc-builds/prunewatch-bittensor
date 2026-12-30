"""PruneWatch command-line interface."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from . import __version__
from .chain import load_snapshot, save_snapshot, snapshot, to_core
from .core import analyze, simulate_registrations
from .diff import diff_snapshots

BLOCKS_PER_HOUR = 300  # ~12 s blocks


def _eprint(*a):
    print(*a, file=sys.stderr)


def _get_snapshot(args, netuids: Optional[list[int]] = None) -> dict:
    if getattr(args, "snapshot", None):
        snap = load_snapshot(args.snapshot)
        if netuids is not None:
            missing = [n for n in netuids if str(n) not in snap["subnets"]]
            if missing:
                raise SystemExit(f"snapshot {args.snapshot} has no data for subnet(s): {missing}")
        return snap

    def prog(i, total, nid):
        if not args.quiet and (i == total or i % 10 == 0):
            _eprint(f"  fetched {i}/{total} subnets")

    if not args.quiet:
        _eprint(f"Reading {args.network} ...")
    return snapshot(args.network, netuids, progress=prog, block=getattr(args, "block", None))


def _alpha(rao: int) -> str:
    return f"{rao / 1e9:.6f}"


def _short(k: str) -> str:
    return k[:6] + "…" + k[-4:] if k and len(k) > 12 else k


def cmd_overview(args) -> int:
    snap = _get_snapshot(args)
    rows = []
    for nid in sorted(snap["subnets"], key=int):
        ns, p = to_core(snap["subnets"][nid])
        rep = analyze(ns, p)
        immune = sum(1 for r in rep.neurons if r.status == "immune")
        rows.append((p, rep, immune))
    if args.json:
        print(json.dumps([
            {
                "netuid": p.netuid, "name": p.name, "uids": rep.num_uids, "max_uids": p.max_uids, "full": rep.full,
                "immunity_period": p.immunity_period, "immune": im, "non_immune": rep.non_immune_count,
                "fallback_active": rep.fallback_active, "next_pruned_uid": rep.next_pruned_uid if rep.full else None,
                "registration_allowed": p.registration_allowed,
            } for p, rep, im in rows], indent=2))
        return 0
    print(f"PruneWatch overview · {snap.get('network')} · block {snap.get('block')} · {len(rows)} subnets")
    print(f"{'netuid':>6}  {'name':<22} {'uids':>9}  {'full':<4} {'immunity':>8} {'immune':>6} {'nonimm':>6}  {'next pruned':<11} reg")
    for p, rep, im in rows:
        nxt = str(rep.next_pruned_uid) if rep.full and rep.next_pruned_uid is not None else ("-" if rep.full else "free slots")
        reg = "" if p.registration_allowed is None else ("open" if p.registration_allowed else "closed")
        print(f"{p.netuid:>6}  {(p.name or '')[:22]:<22} {rep.num_uids:>4}/{p.max_uids:<4}  {'yes' if rep.full else 'no':<4} {p.immunity_period:>8} {im:>6} {rep.non_immune_count:>6}  {nxt:<11} {reg}")
    if snap.get("errors"):
        _eprint(f"warning: {len(snap['errors'])} subnet(s) could not be read: {snap['errors']}")
    return 0


def cmd_subnet(args) -> int:
    snap = _get_snapshot(args, [args.netuid])
    ns, p = to_core(snap["subnets"][str(args.netuid)])
    rep = analyze(ns, p)
    sim = simulate_registrations(ns, p, args.simulate) if args.simulate else []
    if args.json:
        out = rep.to_dict()
        if sim:
            out["simulation"] = sim
        print(json.dumps(out, indent=2))
        return 0
    immune = sum(1 for r in rep.neurons if r.status == "immune")
    print(f"Subnet {p.netuid} · {p.name} · {snap.get('network')} · block {p.block}")
    print(f"  slots {rep.num_uids}/{p.max_uids} ({'full' if rep.full else 'not full'}) · immunity period {p.immunity_period} blocks"
          f" · owner-immune limit {p.owner_immune_neuron_limit} · min non-immune {p.min_non_immune_uids}")
    print(f"  immune now {immune} · non-immune {rep.non_immune_count} · fallback {'ON' if rep.fallback_active else 'off'}")
    if p.netuid == 0:
        print("  note: root network (netuid 0) registration differs from subnet pruning; treat this order as indicative only")
    if rep.full:
        print(f"  next registration would prune UID {rep.next_pruned_uid}")
    else:
        print(f"  subnet not full: new registrations take free slots; once full, the first prune would be UID {rep.next_pruned_uid}")
    print(f"  rule: {rep.next_pruned_reason}")
    rows = sorted(rep.neurons, key=lambda r: (r.prune_rank is None, r.prune_rank or 0, r.uid))
    if args.uid is not None or args.hotkey:
        rows = [r for r in rows if (args.uid is not None and r.uid == args.uid) or (args.hotkey and r.hotkey == args.hotkey)]
        if not rows:
            print("  no matching neuron")
            return 1
    else:
        rows = rows[: args.top]
    print()
    print(f"{'prune#':>6} {'uid':>4}  {'hotkey':<13} {'status':<12} {'emission α':>12} {'incentive':>9} {'val':<3} {'imm. left':>9}  risk")
    for r in rows:
        left = f"{r.immunity_blocks_left} (~{r.immunity_blocks_left / BLOCKS_PER_HOUR:.1f}h)" if r.status == "immune" else ""
        val = ("V!" if r.inactive_validator else "V") if r.validator_permit else ""
        print(f"{(r.prune_rank if r.prune_rank is not None else '-'):>6} {r.uid:>4}  {_short(r.hotkey):<13} {r.status:<12} {_alpha(r.emission_rao):>12} {r.incentive:>9.4f} {val:<3} {left:>9}  {r.risk}")
    if sim:
        print()
        print(f"What-if: next {len(sim)} registrations, assuming nothing else changes (no epoch emission updates):")
        for s in sim:
            if s["pruned_uid"] is None:
                print(f"  #{s['step']}: {s.get('note')}")
            else:
                print(f"  #{s['step']}: UID {s['pruned_uid']} ({_short(s['pruned_hotkey'])}) is replaced")
    return 0


def cmd_hotkey(args) -> int:
    if args.snapshot:
        snap = load_snapshot(args.snapshot)
    else:
        from .chain import netuids_for_hotkey

        nets = netuids_for_hotkey(args.network, args.hotkey)
        if not nets:
            print(f"{args.hotkey} is not registered on any subnet")
            return 1
        snap = _get_snapshot(args, nets)
    found = 0
    for nid in sorted(snap["subnets"], key=int):
        ns, p = to_core(snap["subnets"][nid])
        if not any(n.hotkey == args.hotkey for n in ns):
            continue
        rep = analyze(ns, p)
        for r in rep.neurons:
            if r.hotkey != args.hotkey:
                continue
            found += 1
            rank = r.prune_rank if r.prune_rank is not None else "-"
            extra = ""
            if r.status == "immune":
                extra = f", immunity ends in {r.immunity_blocks_left} blocks (~{r.immunity_blocks_left / BLOCKS_PER_HOUR:.1f} h)"
            reach = f", pruned after ~{r.registrations_to_reach} more registration(s) if nothing changes" if r.registrations_to_reach else ""
            print(f"subnet {nid} ({p.name}) UID {r.uid}: {r.status}, prune rank {rank}, risk {r.risk}{extra}{reach}"
                  f"{'' if rep.full else ' [subnet not full]'}")
    if not found:
        print(f"{args.hotkey} not found in the snapshot")
        return 1
    return 0


def cmd_snapshot(args) -> int:
    nets = [int(x) for x in args.netuids.split(",")] if args.netuids else None
    snap = load_snapshot(args.snapshot) if args.snapshot else snapshot(args.network, nets, block=args.block)
    if nets is not None and args.snapshot:
        snap = dict(snap, subnets={k: v for k, v in snap["subnets"].items() if int(k) in nets})
    save_snapshot(snap, args.output)
    print(f"saved block {snap.get('block')} · {len(snap['subnets'])} subnets -> {args.output}")
    return 0


def cmd_diff(args) -> int:
    d = diff_snapshots(load_snapshot(args.old), load_snapshot(args.new))
    if args.json:
        print(json.dumps(d, indent=2))
        return 0
    print(f"Diff · blocks {d['block_before']} -> {d['block_after']}")
    shown = 0
    for s in d["subnets"]:
        changed = s["replaced"] or s["joined"] or s["left"] or s["next_pruned_before"] != s["next_pruned_after"]
        if not changed and not args.all:
            continue
        shown += 1
        print(f"subnet {s['netuid']} ({s['name']}): {len(s['replaced'])} UID(s) replaced, {len(s['joined'])} joined, {len(s['left'])} left;"
              f" next pruned {s['next_pruned_before']} -> {s['next_pruned_after']}")
        for x in s["replaced"]:
            print(f"    UID {x['uid']}: {_short(x['old_hotkey'])} replaced by {_short(x['new_hotkey'])}")
    if not shown:
        print("no registrations or replacements between the two snapshots")
    return 0


def cmd_report(args) -> int:
    from .report import build_site

    snap = _get_snapshot(args)
    path = build_site(snap, args.output)
    print(f"wrote {path} (block {snap.get('block')}, {len(snap['subnets'])} subnets)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="prunewatch", description="Bittensor deregistration-risk monitor (read-only, public chain data).")
    ap.add_argument("--version", action="version", version=f"prunewatch {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--network", default="finney", help="finney (mainnet), test, or a ws:// endpoint (default: finney)")
    common.add_argument("--snapshot", help="use a saved snapshot instead of querying the chain")
    common.add_argument("--block", type=int, help="read historical state at this block (default: latest)")
    common.add_argument("-q", "--quiet", action="store_true", help="no progress messages")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("overview", parents=[common], help="one line per subnet: fullness, immunity, next pruned UID")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_overview)

    s = sub.add_parser("subnet", parents=[common], help="pruning order and risk for one subnet")
    s.add_argument("netuid", type=int)
    s.add_argument("--top", type=int, default=15, help="rows to show (default 15)")
    s.add_argument("--uid", type=int, help="show only this UID")
    s.add_argument("--hotkey", help="show only this hotkey")
    s.add_argument("--simulate", type=int, default=0, metavar="K", help="what-if: show which UIDs the next K registrations would replace")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_subnet)

    s = sub.add_parser("hotkey", parents=[common], help="deregistration risk of one hotkey on every subnet it is registered on")
    s.add_argument("hotkey")
    s.set_defaults(func=cmd_hotkey)

    s = sub.add_parser("snapshot", parents=[common], help="save chain state to a JSON file for offline use or later diffs")
    s.add_argument("-o", "--output", required=True)
    s.add_argument("--netuids", help="comma-separated list (default: all subnets)")
    s.set_defaults(func=cmd_snapshot)

    s = sub.add_parser("diff", help="compare two snapshots: replaced UIDs, joins, next-pruned changes")
    s.add_argument("old")
    s.add_argument("new")
    s.add_argument("--all", action="store_true", help="also list unchanged subnets")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_diff)

    s = sub.add_parser("report", parents=[common], help="generate a static HTML dashboard")
    s.add_argument("-o", "--output", default="site", help="output directory (default: site)")
    s.set_defaults(func=cmd_report)
    return ap


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except SystemExit:
        raise
    except Exception as e:
        _eprint(f"error: {type(e).__name__}: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
