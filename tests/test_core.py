import json
import os
import tempfile
import unittest

from prunewatch.core import Neuron, SubnetParams, analyze, owner_immune_uids, simulate_registrations
from prunewatch.diff import diff_snapshots
from prunewatch.report import build_site


def mk(uid, emission, reg, coldkey=None, hotkey=None, **kw):
    return Neuron(uid=uid, hotkey=hotkey or f"hk{uid}", coldkey=coldkey or f"ck{uid}", emission_rao=emission,
                  block_at_registration=reg, **kw)


def params(**kw):
    base = dict(netuid=1, block=100_000, immunity_period=1000, owner_immune_neuron_limit=1, min_non_immune_uids=2,
                max_uids=8, owner_hotkey="owner", owner_coldkey="owner_ck")
    base.update(kw)
    return SubnetParams(**base)


class PruneRules(unittest.TestCase):
    def test_lowest_emission_non_immune_is_next(self):
        ns = [mk(i, 100 + i, 90_000) for i in range(8)]
        ns[3] = mk(3, 5, 90_000)
        rep = analyze(ns, params())
        self.assertEqual(rep.next_pruned_uid, 3)
        self.assertTrue(rep.full)

    def test_immune_neuron_is_skipped_even_with_zero_emission(self):
        ns = [mk(i, 100 + i, 90_000) for i in range(8)]
        ns[0] = mk(0, 0, 99_500)  # registered 500 blocks ago < 1000
        ns[5] = mk(5, 1, 90_000)
        rep = analyze(ns, params())
        self.assertEqual(rep.next_pruned_uid, 5)
        row0 = next(r for r in rep.neurons if r.uid == 0)
        self.assertEqual(row0.status, "immune")
        self.assertEqual(row0.immunity_blocks_left, 500)
        self.assertIsNone(row0.prune_rank)

    def test_immunity_boundary_is_exclusive(self):
        p = params()
        ns = [mk(i, 100, 90_000) for i in range(8)]
        ns[2] = mk(2, 0, p.block - p.immunity_period)  # exactly immunity_period old -> no longer immune
        self.assertEqual(analyze(ns, p).next_pruned_uid, 2)

    def test_tie_broken_by_older_registration_then_uid(self):
        ns = [mk(i, 100, 90_000) for i in range(8)]
        ns[6] = mk(6, 0, 95_000)
        ns[4] = mk(4, 0, 91_000)  # same emission, older registration
        self.assertEqual(analyze(ns, params()).next_pruned_uid, 4)
        ns[7] = mk(7, 0, 91_000)  # same emission and registration, higher uid
        self.assertEqual(analyze(ns, params()).next_pruned_uid, 4)

    def test_owner_immune_never_pruned(self):
        ns = [mk(i, 100 + i, 90_000) for i in range(8)]
        ns[1] = mk(1, 0, 50_000, coldkey="owner_ck", hotkey="owner")
        rep = analyze(ns, params())
        self.assertNotEqual(rep.next_pruned_uid, 1)
        self.assertEqual(next(r for r in rep.neurons if r.uid == 1).status, "owner-immune")

    def test_owner_limit_protects_oldest_owner_neurons(self):
        ns = [mk(i, 100, 90_000) for i in range(8)]
        ns[1] = mk(1, 0, 60_000, coldkey="owner_ck", hotkey="owner")
        ns[2] = mk(2, 0, 55_000, coldkey="owner_ck")  # older owner neuron
        ns[3] = mk(3, 0, 70_000, coldkey="owner_ck")
        p1 = params(owner_immune_neuron_limit=1)
        self.assertEqual(owner_immune_uids(ns, p1), {1})  # owner hotkey goes first
        p2 = params(owner_immune_neuron_limit=2)
        self.assertEqual(owner_immune_uids(ns, p2), {1, 2})

    def test_fallback_prunes_immune_when_few_non_immune(self):
        # min_non_immune_uids = 2: with 3 non-immune, pruning one leaves 2 -> fallback to immune neurons.
        ns = [mk(i, 5, 99_900) for i in range(8)]  # all immune, emission 5
        ns[0] = mk(0, 50, 90_000)
        ns[1] = mk(1, 10, 90_000)
        ns[2] = mk(2, 20, 90_000)
        ns[6] = mk(6, 3, 99_950)  # immune but lowest emission among immune
        rep = analyze(ns, params())
        self.assertTrue(rep.fallback_active)
        self.assertEqual(rep.non_immune_count, 3)
        self.assertEqual(rep.next_pruned_uid, 6)

    def test_no_fallback_when_enough_non_immune(self):
        ns = [mk(i, 0, 99_900) for i in range(8)]
        for i in range(4):
            ns[i] = mk(i, 10 + i, 90_000)
        rep = analyze(ns, params())
        self.assertFalse(rep.fallback_active)
        self.assertEqual(rep.next_pruned_uid, 0)

    def test_not_full_has_no_registrations_to_reach(self):
        ns = [mk(i, i, 90_000) for i in range(5)]
        rep = analyze(ns, params(max_uids=8))
        self.assertFalse(rep.full)
        self.assertTrue(all(r.registrations_to_reach is None for r in rep.neurons))

    def test_simulation_replaces_in_order(self):
        ns = [mk(i, 100 + i, 90_000 - i) for i in range(8)]
        sim = simulate_registrations(ns, params(), 3)
        self.assertEqual([s["pruned_uid"] for s in sim], [0, 1, 2])
        # original list is not mutated
        self.assertEqual(ns[0].hotkey, "hk0")


def snap_record(block, neurons):
    p = params(block=block)
    return {"params": p.__dict__, "neurons": [n.__dict__ for n in neurons]}


class DiffAndReport(unittest.TestCase):
    def test_diff_detects_replacement(self):
        a = [mk(i, 100 + i, 90_000) for i in range(8)]
        b = [mk(i, 100 + i, 90_000) for i in range(8)]
        b[0] = mk(0, 0, 100_050, hotkey="newcomer")
        old = {"block": 100_000, "network": "finney", "subnets": {"1": snap_record(100_000, a)}}
        new = {"block": 100_100, "network": "finney", "subnets": {"1": snap_record(100_100, b)}}
        d = diff_snapshots(old, new)
        s = d["subnets"][0]
        self.assertEqual(len(s["replaced"]), 1)
        self.assertEqual(s["replaced"][0]["uid"], 0)
        self.assertEqual(s["replaced"][0]["new_hotkey"], "newcomer")

    def test_report_is_self_contained(self):
        a = [mk(i, 100 + i, 90_000) for i in range(8)]
        snap = {"block": 100_000, "network": "finney", "fetched_at_unix": 0, "subnets": {"1": snap_record(100_000, a)}, "errors": {}}
        with tempfile.TemporaryDirectory() as d:
            path = build_site(snap, d)
            html = open(path, encoding="utf-8").read()
        self.assertIn("PruneWatch", html)
        self.assertNotIn("__DATA__", html)
        self.assertNotIn("http://", html.split("<script")[0].replace("http://www.w3", ""))
        data = html.split('<script id="data" type="application/json">')[1].split("</script>")[0]
        parsed = json.loads(data)
        self.assertEqual(parsed["subnets"][0]["next"], 0)


if __name__ == "__main__":
    unittest.main()
