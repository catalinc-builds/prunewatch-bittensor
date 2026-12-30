"""Static HTML dashboard generated from a snapshot (no server, no external assets)."""
from __future__ import annotations

import html
import json
import os
from datetime import datetime, timezone

from .chain import to_core
from .core import analyze

BLOCKS_PER_DAY = 7200  # ~12 s blocks


def _short(k: str) -> str:
    return k[:6] + "…" + k[-4:] if k and len(k) > 12 else k


def build_site(snap: dict, out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    subnets = []
    for nid in sorted(snap["subnets"], key=int):
        rec = snap["subnets"][nid]
        ns, p = to_core(rec)
        rep = analyze(ns, p)
        rows = []
        for r in sorted(rep.neurons, key=lambda r: (r.prune_rank is None, r.prune_rank or 0, r.uid)):
            rows.append(
                {
                    "uid": r.uid,
                    "hotkey": r.hotkey,
                    "hk": _short(r.hotkey),
                    "status": r.status,
                    "emission": r.emission_rao / 1e9,
                    "incentive": r.incentive,
                    "permit": r.validator_permit,
                    "imm_left": r.immunity_blocks_left,
                    "rank": r.prune_rank,
                    "risk": r.risk,
                    "inactive_val": r.inactive_validator,
                }
            )
        immune = sum(1 for r in rep.neurons if r.status == "immune")
        subnets.append(
            {
                "netuid": p.netuid,
                "name": p.name,
                "uids": rep.num_uids,
                "max_uids": p.max_uids,
                "full": rep.full,
                "immunity_period": p.immunity_period,
                "immune": immune,
                "non_immune": rep.non_immune_count,
                "fallback": rep.fallback_active,
                "next": rep.next_pruned_uid,
                "reason": rep.next_pruned_reason,
                "reg_allowed": p.registration_allowed,
                "burn": (p.burn_rao / 1e9) if p.burn_rao is not None else None,
                "rows": rows,
            }
        )
    fetched = datetime.fromtimestamp(snap.get("fetched_at_unix", 0), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    meta = {"network": snap.get("network"), "block": snap.get("block"), "fetched": fetched, "errors": snap.get("errors", {})}
    payload = json.dumps({"meta": meta, "subnets": subnets}, separators=(",", ":")).replace("</", "<" + chr(92) + "/")
    page = TEMPLATE.replace("__DATA__", payload)
    path = os.path.join(out_dir, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    return path


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PruneWatch: Bittensor deregistration risk</title>
<style>
:root{--bg:#0f131a;--panel:#171d28;--fg:#e8ecf2;--mut:#98a3b5;--line:#263041;--red:#f0645a;--amber:#f5b43c;--green:#46c878;--blue:#5aaaf8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{padding:18px 28px;border-bottom:1px solid var(--line);display:flex;gap:18px;align-items:baseline;flex-wrap:wrap}
header h1{margin:0;font-size:24px}header .tag{color:var(--mut)}
main{display:grid;grid-template-columns:minmax(440px,0.85fr) minmax(640px,1.4fr);gap:14px;padding:14px 18px}
@media(max-width:1000px){main{grid-template-columns:1fr}}
section{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px;overflow:auto;max-height:calc(100vh - 130px)}
h2{margin:0 0 10px;font-size:17px}input{background:#0c1017;color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 10px;margin-bottom:10px;width:100%}
table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{padding:5px 6px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--mut);font-weight:600;position:sticky;top:0;background:var(--panel);cursor:pointer}td.l,th.l{text-align:left}
tr.sub{cursor:pointer}tr.sub:hover,tr.sel{background:#1f2838}
.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600}
.next{background:#5a1f1c;color:#ffb3ad}.high{background:#5a3a14;color:#ffd08a}.medium{background:#3d3a16;color:#f1e58a}.low{background:#173d28;color:#9be6b8}.protected{background:#17304d;color:#a6d0ff}
.immune{color:var(--blue)}.prunable{color:var(--fg)}.owner-immune{color:var(--green)}
.note{color:var(--mut);font-size:13px;margin:6px 0 10px}.cards{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.card{background:#0c1017;border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-width:110px}.card b{display:block;font-size:18px}.card span{color:var(--mut);font-size:12px}
footer{padding:10px 28px;color:var(--mut);font-size:12.5px}
</style></head><body>
<header><h1>PruneWatch</h1><span class="tag">Bittensor deregistration-risk monitor · <span id="meta"></span></span></header>
<main>
<section><h2>Subnets</h2><input id="q" placeholder="Filter by netuid or name">
<table id="subs"><thead><tr><th>ID</th><th class="l">Name</th><th>UIDs</th><th>Immunity</th><th>Immune</th><th>Next pruned</th></tr></thead><tbody></tbody></table></section>
<section><h2 id="dtitle">Subnet detail</h2><div id="cards" class="cards"></div><div id="reason" class="note"></div>
<input id="hk" placeholder="Find a hotkey or UID in this subnet">
<table id="neurons"><thead><tr><th>Prune #</th><th>UID</th><th class="l">Hotkey</th><th class="l">Status</th><th>Emission (α)</th><th>Incentive</th><th>Validator</th><th>Immunity left (blocks)</th><th class="l">Risk</th></tr></thead><tbody></tbody></table></section>
</main>
<footer>Pruning order reproduced from public chain data using the documented <code>get_neuron_to_prune</code> rules (lowest emission among non-immune UIDs, immunity period, owner-immune UIDs, min-non-immune fallback). Rank 1 is the UID that would be replaced by the next registration if the subnet is full and nothing else changes. Static snapshot; regenerate with <code>prunewatch report</code>.</footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
document.getElementById('meta').textContent=`${D.meta.network} · block ${D.meta.block} · fetched ${D.meta.fetched}`;
let sel=null, sortKey=null, sortAsc=true;
const fmt=(x,d=4)=>x==null?'–':Number(x).toFixed(d);
function renderSubs(){
  const q=document.getElementById('q').value.trim().toLowerCase();
  const tb=document.querySelector('#subs tbody');tb.innerHTML='';
  let list=D.subnets.filter(s=>!q||String(s.netuid)===q||(s.name||'').toLowerCase().includes(q));
  if(sortKey){list=list.slice().sort((a,b)=>{const x=a[sortKey],y=b[sortKey];return (x>y?1:x<y?-1:0)*(sortAsc?1:-1)})}
  for(const s of list){
    const tr=document.createElement('tr');tr.className='sub'+(sel===s.netuid?' sel':'');
    tr.innerHTML=`<td>${s.netuid}</td><td class="l">${esc(s.name)}</td><td>${s.uids}/${s.max_uids}</td><td>${s.immunity_period}</td><td>${s.immune}</td><td>${s.full?(s.next??'–'):'<span class="note">free slots</span>'}</td>`;
    tr.onclick=()=>{sel=s.netuid;renderSubs();renderDetail()};tb.appendChild(tr);
  }
}
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function renderDetail(){
  const s=D.subnets.find(x=>x.netuid===sel);if(!s)return;
  document.getElementById('dtitle').textContent=`Subnet ${s.netuid} · ${s.name}`;
  document.getElementById('cards').innerHTML=[['Slots',`${s.uids}/${s.max_uids}`],['Immunity period',s.immunity_period],['Immune now',s.immune],['Non-immune',s.non_immune],['Next pruned UID',s.full?(s.next??'none'):'free slots'],['Reg. burn (τ)',fmt(s.burn)]].map(([k,v])=>`<div class="card"><b>${esc(v)}</b><span>${k}</span></div>`).join('');
  document.getElementById('reason').textContent=(s.netuid===0?'Root network (netuid 0): shown for completeness; root registration differs from subnet pruning, so treat this order as indicative only. ':'')+(s.full?'':'Subnet is not full, so new registrations take free slots and nobody is pruned yet. The order below applies once it fills. ')+'Rule applied: '+s.reason+'.';
  const f=document.getElementById('hk').value.trim().toLowerCase();
  const tb=document.querySelector('#neurons tbody');tb.innerHTML='';
  for(const r of s.rows){
    if(f&&!(String(r.uid)===f||r.hotkey.toLowerCase().includes(f)))continue;
    const tr=document.createElement('tr');
    tr.innerHTML=`<td>${r.rank??'–'}</td><td>${r.uid}</td><td class="l" title="${esc(r.hotkey)}">${esc(r.hk)}</td><td class="l ${r.status}">${r.status}</td><td>${fmt(r.emission,6)}</td><td>${fmt(r.incentive)}</td><td>${r.permit?(r.inactive_val?'permit, inactive':'permit'):''}</td><td>${r.status==='immune'?r.imm_left:''}</td><td class="l"><span class="pill ${r.risk}">${r.risk}</span></td>`;
    tb.appendChild(tr);
  }
}
document.getElementById('q').oninput=renderSubs;document.getElementById('hk').oninput=renderDetail;
const keys=['netuid','name','uids','immunity_period','immune','next'];
document.querySelectorAll('#subs th').forEach((th,i)=>th.onclick=()=>{const k=keys[i];sortAsc=sortKey===k?!sortAsc:true;sortKey=k;renderSubs()});
const full=D.subnets.find(s=>s.full&&s.netuid!==0)||D.subnets.find(s=>s.netuid!==0);sel=(full||D.subnets[0]||{}).netuid;renderSubs();renderDetail();
</script></body></html>
"""
