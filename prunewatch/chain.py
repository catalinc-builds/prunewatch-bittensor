"""Read-only access to public Bittensor chain data (no wallet, no API key)."""
from __future__ import annotations

import gzip
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from .core import Neuron, SubnetParams

SNAPSHOT_VERSION = 1


def _rao(balance) -> int:
    if balance is None:
        return 0
    if hasattr(balance, "rao"):
        return int(balance.rao)
    return int(balance)


def connect(network: str = "finney"):
    import bittensor as bt

    return bt.Subtensor(network=network)


def _storage_u16(st, name: str, netuid: int, default: int) -> int:
    try:
        from bittensor._generated import storage as S

        v = st.query(getattr(S.SubtensorModule, name), [netuid])
        return int(v) if v is not None else default
    except Exception:
        return default


def fetch_subnet(st, netuid: int, block: Optional[int] = None) -> dict:
    """Fetch one subnet metagraph and return a JSON-serialisable snapshot record."""
    kw = {"commitments": False}
    mg = st.subnets.metagraph(netuid, block=block, **kw) if block is not None else st.subnets.metagraph(netuid, **kw)
    if mg is None:
        raise ValueError(f"subnet {netuid} does not exist")
    raw = mg.raw or {}
    neurons = []
    for n in mg.neurons:
        neurons.append(
            {
                "uid": int(n.uid),
                "hotkey": n.hotkey,
                "coldkey": n.coldkey,
                "emission_rao": _rao(n.emission),
                "block_at_registration": int(n.block_at_registration),
                "incentive": round(float(n.incentive), 9),
                "dividends": round(float(n.dividends), 9),
                "validator_permit": bool(n.validator_permit),
                "active": bool(n.active),
                "last_update": int(n.last_update),
                "stake_rao": _rao(n.total_stake),
            }
        )
    burn = raw.get("burn")
    params = {
        "netuid": int(mg.netuid),
        "block": int(mg.block),
        "immunity_period": int(raw.get("immunity_period", 4096)),
        "owner_immune_neuron_limit": _storage_u16(st, "ImmuneOwnerUidsLimit", netuid, 1),
        "min_non_immune_uids": _storage_u16(st, "MinNonImmuneUids", netuid, 10),
        "max_uids": int(mg.max_uids),
        "owner_hotkey": mg.owner_hotkey or "",
        "owner_coldkey": mg.owner_coldkey or "",
        "name": mg.name or "",
        "tempo": int(mg.tempo),
        "activity_cutoff": int(raw["activity_cutoff"]) if raw.get("activity_cutoff") is not None else None,
        "registration_allowed": bool(raw["registration_allowed"]) if raw.get("registration_allowed") is not None else None,
        "burn_rao": int(burn) if isinstance(burn, int) else (_rao(burn) if burn is not None else None),
    }
    return {"params": params, "neurons": neurons}


def snapshot(network: str = "finney", netuids: Optional[list[int]] = None, progress=None, workers: int = 6, block: Optional[int] = None) -> dict:
    """Snapshot subnets at one block. Uses a small pool of connections (the SDK serialises calls per connection)."""
    st = connect(network)
    head = int(st.block)
    block = head if block is None else int(block)
    if block > head:
        raise ValueError(f"block {block} is ahead of the chain head {head}")
    if netuids is None:
        netuids = sorted(int(s.netuid) for s in st.subnets.all(block=block))
    subnets: dict = {}
    errors: dict = {}
    local = threading.local()
    done = 0
    lock = threading.Lock()

    def work(nid: int):
        nonlocal done
        try:
            if workers <= 1:
                client = st
            else:
                if not hasattr(local, "st"):
                    local.st = connect(network)
                client = local.st
            rec = fetch_subnet(client, nid, block=block)
            with lock:
                subnets[str(nid)] = rec
        except Exception as e:  # keep going; record the failure
            with lock:
                errors[str(nid)] = f"{type(e).__name__}: {e}"[:300]
        with lock:
            done += 1
            if progress:
                progress(done, len(netuids), nid)

    if workers <= 1 or len(netuids) <= 1:
        for nid in netuids:
            work(nid)
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, netuids))
    return {
        "snapshot_version": SNAPSHOT_VERSION,
        "network": network,
        "block": block,
        "fetched_at_unix": int(time.time()),
        "subnets": dict(sorted(subnets.items(), key=lambda kv: int(kv[0]))),
        "errors": errors,
    }


def load_snapshot(path: str) -> dict:
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    if "subnets" not in data:
        raise ValueError(f"{path} is not a PruneWatch snapshot")
    return data


def save_snapshot(data: dict, path: str) -> None:
    if path.endswith(".gz"):
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
    else:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))


def to_core(record: dict) -> tuple[list[Neuron], SubnetParams]:
    p = SubnetParams(**record["params"])
    ns = [Neuron(**n) for n in record["neurons"]]
    return ns, p


def netuids_for_hotkey(network: str, hotkey: str) -> list[int]:
    st = connect(network)
    return [int(x) for x in st.neurons.netuids_for_hotkey(hotkey)]
