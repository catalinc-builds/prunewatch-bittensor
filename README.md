# PruneWatch

**See which Bittensor UIDs are next to be deregistered, before it happens.**

Track: *Developer Tools & Infrastructure* (2026 Bittensor Global Hackathon, HackQuest).

When a subnet is full, every new registration deregisters ("prunes") an existing neuron. Miners often find out only after they are gone. PruneWatch reads public chain data and reproduces the chain's pruning choice, so a miner, validator or subnet operator can see:

- which UID the next registration would replace on each subnet,
- the full pruning order (rank 1 = replaced first),
- which neurons are still inside their immunity period and for how many blocks,
- which UIDs are owner-immune (never pruned),
- whether the subnet is in the "min non-immune" fallback regime, where immune neurons get pruned instead,
- what changed between two points in time (which UIDs were replaced, and by whom).

It is read-only: no wallet, no API key, no transactions.

## Install

Requires Python 3.10+.

~~~bash
git clone https://github.com/catalinc-builds/prunewatch-bittensor.git
cd prunewatch-bittensor
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
~~~

## Use

~~~bash
# One line per subnet: fullness, immunity period, immune count, next pruned UID
prunewatch overview

# Pruning order for one subnet, plus a what-if for the next 5 registrations
prunewatch subnet 13 --top 15 --simulate 5

# Risk for one UID or hotkey on a subnet
prunewatch subnet 8 --uid 237
prunewatch hotkey 5F75s2CnneTdWptcM6fBuFDb11QuHyLkwhndstgmQcW2CMDv

# Save snapshots (JSON or .json.gz) and compare two points in time
prunewatch snapshot -o now.json.gz
prunewatch snapshot --block 9761943 -o earlier.json.gz
prunewatch diff earlier.json.gz now.json.gz

# Static HTML dashboard
prunewatch report -o site
~~~

Every command that reads the chain accepts `--network` (`finney` by default, or `test`, or a `ws://` endpoint) and `--block` for historical state. Every command also accepts `--snapshot FILE` to work offline from a saved snapshot, and `--json` (overview, subnet, diff) for scripting.

Two real mainnet snapshots are included in `examples/`, about 10 days apart (blocks 9,761,943 and 9,833,943), so you can try everything offline:

~~~bash
prunewatch overview --snapshot examples/snapshot-block-9833943.json.gz
prunewatch subnet 13 --snapshot examples/snapshot-block-9833943.json.gz
prunewatch diff examples/snapshot-block-9761943.json.gz examples/snapshot-block-9833943.json.gz
prunewatch report --snapshot examples/snapshot-block-9833943.json.gz -o site
~~~

A live dashboard built from the block 9,833,943 snapshot is published on GitHub Pages (link in SUBMISSION.md).

## How the pruning order is computed

PruneWatch follows the rules described in the Bittensor documentation for `get_neuron_to_prune`:

1. A neuron is **immune** while `current_block - block_at_registration < immunity_period`.
2. **Owner-immune** UIDs: the subnet owner hotkey (if registered) and the owner coldkey's neurons, oldest registration first, up to `owner_immune_neuron_limit`. They are never pruned.
3. Otherwise the **lowest-emission non-immune** neuron is pruned; ties go to the older registration, then the lower UID.
4. **Fallback:** if pruning a non-immune neuron would leave `min_non_immune_uids` or fewer non-immune neurons, the lowest-emission immune neuron is pruned instead.

Sources: [immunity_period](https://www.bittensor.com/docs/hyperparameters/immunity-period), [owner_immune_neuron_limit](https://www.bittensor.com/docs/hyperparameters/owner-immune-neuron-limit). Immunity period, owner-immune limit and min-non-immune value are read per subnet from chain storage.

Risk labels: `next` = rank 1; `high` = within the first 10% of the pruning order; `medium` = within the first 30%; `low` = otherwise, or immune while the fallback is off; `protected` = owner-immune.

## Limitations

- The rank is a snapshot of the current order. Emissions change every epoch, and new registrations are themselves immune for a while, so the order changes over time. `--simulate` assumes nothing else changes and is a what-if, not a forecast.
- A UID can also be replaced when its owner deregisters or moves, or when a subnet resizes. `diff` reports every UID whose hotkey changed, whatever the cause.
- Root (netuid 0) registration differs from subnet pruning; its row is shown for completeness and marked as indicative only.
- The rules are re-implemented from the documentation, not executed by the chain. If the runtime changes the pruning logic, the tool must be updated.

## Development

~~~bash
python -m unittest discover -s tests -v   # 12 offline unit tests for the pruning rules, diff and report
~~~

Layout: `prunewatch/core.py` (pure pruning logic), `chain.py` (read-only chain access and snapshots), `diff.py`, `report.py` (static dashboard), `cli.py`.

## Disclosure

- Built during the hackathon (30 December 2026) with AI assistance: an AI coding assistant wrote the code, tests and documentation under the account owner's direction. No pre-existing project code was reused.
- Uses the open-source `bittensor` Python SDK (installed from PyPI) to read public chain data.

## License

MIT. See [LICENSE](LICENSE).
