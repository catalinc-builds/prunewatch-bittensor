"""PruneWatch core: reproduce the chain's deregistration (pruning) choice from a metagraph snapshot.

The logic follows the description of get_neuron_to_prune in the Bittensor docs
(https://www.bittensor.com/docs/hyperparameters/immunity-period and
https://www.bittensor.com/docs/hyperparameters/owner-immune-neuron-limit):

* A neuron is age-immune while current_block - registration_block < immunity_period.
* Owner-immune UIDs: the subnet owner's hotkey (if it holds a UID) plus the owner's
  coldkey neurons, oldest registration first, up to owner_immune_neuron_limit.
  These are never pruned.
* When the subnet is full, a new registration prunes the lowest-emission non-immune neuron;
  ties go to the older registration, then the lower UID.
* Fallback: if pruning a non-immune neuron would leave min_non_immune_uids or fewer
  non-immune neurons, the chain prunes the lowest-emission age-immune neuron instead.
* If no candidate exists, registration fails.

This module is pure Python and has no network dependency, so it is unit-testable offline.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Iterable, Optional

STATUS_OWNER_IMMUNE = "owner-immune"
STATUS_IMMUNE = "immune"
STATUS_PRUNABLE = "prunable"

RISK_NEXT = "next"
RISK_HIGH = "high"
RISK_MEDIUM = "medium"
RISK_LOW = "low"
RISK_PROTECTED = "protected"


@dataclass
class Neuron:
    uid: int
    hotkey: str
    coldkey: str
    emission_rao: int
    block_at_registration: int
    incentive: float = 0.0
    dividends: float = 0.0
    validator_permit: bool = False
    active: bool = False
    last_update: int = 0
    stake_rao: int = 0


@dataclass
class SubnetParams:
    netuid: int
    block: int
    immunity_period: int
    owner_immune_neuron_limit: int = 1
    min_non_immune_uids: int = 10
    max_uids: int = 256
    owner_hotkey: str = ""
    owner_coldkey: str = ""
    name: str = ""
    tempo: int = 0
    activity_cutoff: Optional[int] = None
    registration_allowed: Optional[bool] = None
    burn_rao: Optional[int] = None


@dataclass
class NeuronRisk:
    uid: int
    hotkey: str
    coldkey: str
    status: str
    emission_rao: int
    incentive: float
    dividends: float
    validator_permit: bool
    registered_blocks_ago: int
    immunity_blocks_left: int
    prune_rank: Optional[int]  # 1 = pruned first among current candidates
    risk: str
    registrations_to_reach: Optional[int]  # new registrations (on a full subnet) before this UID is pruned, if nothing changes
    inactive_validator: bool = False


@dataclass
class SubnetReport:
    params: SubnetParams
    num_uids: int
    full: bool
    non_immune_count: int
    fallback_active: bool
    next_pruned_uid: Optional[int]
    next_pruned_reason: str
    neurons: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def owner_immune_uids(neurons: Iterable[Neuron], p: SubnetParams) -> set[int]:
    neurons = list(neurons)
    ordered: list[int] = []
    owner_hk = next((n for n in neurons if p.owner_hotkey and n.hotkey == p.owner_hotkey), None)
    if owner_hk is not None:
        ordered.append(owner_hk.uid)
    owned = sorted(
        (n for n in neurons if p.owner_coldkey and n.coldkey == p.owner_coldkey),
        key=lambda n: (n.block_at_registration, n.uid),
    )
    for n in owned:
        if n.uid not in ordered:
            ordered.append(n.uid)
    limit = max(0, int(p.owner_immune_neuron_limit))
    return set(ordered[:limit])


def is_age_immune(n: Neuron, p: SubnetParams) -> bool:
    return (p.block - n.block_at_registration) < p.immunity_period


def prune_order_key(n: Neuron):
    return (n.emission_rao, n.block_at_registration, n.uid)


def analyze(neurons: Iterable[Neuron], p: SubnetParams) -> SubnetReport:
    neurons = sorted(neurons, key=lambda n: n.uid)
    owner_imm = owner_immune_uids(neurons, p)
    status: dict[int, str] = {}
    for n in neurons:
        if n.uid in owner_imm:
            status[n.uid] = STATUS_OWNER_IMMUNE
        elif is_age_immune(n, p):
            status[n.uid] = STATUS_IMMUNE
        else:
            status[n.uid] = STATUS_PRUNABLE

    non_immune = [n for n in neurons if status[n.uid] == STATUS_PRUNABLE]
    age_immune = [n for n in neurons if status[n.uid] == STATUS_IMMUNE]
    # Pruning one non-immune neuron leaves len(non_immune) - 1; fallback if that is <= min_non_immune_uids.
    fallback = (len(non_immune) - 1) <= p.min_non_immune_uids
    if not fallback:
        candidates = sorted(non_immune, key=prune_order_key)
        reason = "lowest emission among non-immune neurons"
    else:
        candidates = sorted(age_immune, key=prune_order_key)
        reason = (
            f"fallback: only {len(non_immune)} non-immune neurons, so pruning one would leave "
            f"<= min_non_immune_uids ({p.min_non_immune_uids}); the lowest-emission immune neuron is pruned"
        )
        if not candidates and non_immune:
            candidates = sorted(non_immune, key=prune_order_key)
            reason = "fallback condition met but no immune candidate; lowest-emission non-immune neuron shown"
    if not candidates:
        reason = "no prunable candidate (registration would fail with NoNeuronIdAvailable)"

    num_uids = len(neurons)
    full = num_uids >= p.max_uids
    rank = {n.uid: i + 1 for i, n in enumerate(candidates)}
    ncand = len(candidates)

    rows: list[NeuronRisk] = []
    for n in neurons:
        st = status[n.uid]
        age = p.block - n.block_at_registration
        left = max(0, p.immunity_period - age) if st == STATUS_IMMUNE else 0
        r = rank.get(n.uid)
        if st == STATUS_OWNER_IMMUNE:
            risk = RISK_PROTECTED
        elif r is None:
            # Not a current candidate (immune while fallback is off, or non-immune while fallback is on).
            risk = RISK_LOW if st == STATUS_IMMUNE else RISK_MEDIUM
        else:
            frac = r / ncand if ncand else 1.0
            if r == 1:
                risk = RISK_NEXT
            elif frac <= 0.10:
                risk = RISK_HIGH
            elif frac <= 0.30:
                risk = RISK_MEDIUM
            else:
                risk = RISK_LOW
        inactive_val = False
        if n.validator_permit and p.activity_cutoff is not None:
            inactive_val = (p.block - n.last_update) > p.activity_cutoff
        rows.append(
            NeuronRisk(
                uid=n.uid,
                hotkey=n.hotkey,
                coldkey=n.coldkey,
                status=st,
                emission_rao=n.emission_rao,
                incentive=n.incentive,
                dividends=n.dividends,
                validator_permit=n.validator_permit,
                registered_blocks_ago=age,
                immunity_blocks_left=left,
                prune_rank=r,
                risk=risk,
                registrations_to_reach=r if (r is not None and full) else None,
                inactive_validator=inactive_val,
            )
        )

    return SubnetReport(
        params=p,
        num_uids=num_uids,
        full=full,
        non_immune_count=len(non_immune),
        fallback_active=fallback,
        next_pruned_uid=candidates[0].uid if candidates else None,
        next_pruned_reason=reason,
        neurons=rows,
    )


def simulate_registrations(neurons: Iterable[Neuron], p: SubnetParams, k: int) -> list[dict]:
    """Simulate k new registrations on a full subnet, assuming nothing else changes.

    Each new registrant takes the pruned UID, is registered at the current block (immune for
    immunity_period blocks) and starts with zero emission. Emission changes between epochs are
    NOT modelled, so this is a what-if, not a forecast.
    """
    neurons = [Neuron(**asdict(n)) for n in neurons]
    out = []
    for step in range(1, k + 1):
        rep = analyze(neurons, p)
        if not rep.full:
            out.append({"step": step, "pruned_uid": None, "pruned_hotkey": None, "note": "subnet not full: free slot used"})
            continue
        if rep.next_pruned_uid is None:
            out.append({"step": step, "pruned_uid": None, "pruned_hotkey": None, "note": "no candidate"})
            break
        victim = next(n for n in neurons if n.uid == rep.next_pruned_uid)
        out.append({"step": step, "pruned_uid": victim.uid, "pruned_hotkey": victim.hotkey})
        victim.hotkey = f"new-registrant-{step}"
        victim.coldkey = f"new-registrant-{step}"
        victim.emission_rao = 0
        victim.block_at_registration = p.block
        victim.incentive = 0.0
        victim.dividends = 0.0
        victim.validator_permit = False
    return out
