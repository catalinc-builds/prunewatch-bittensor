# HackQuest submission: PruneWatch

Hackathon: 2026 Bittensor Global Hackathon, https://hackquest.io/en/hackathons/2026-Bittensor-Global-Hackathon
Track: **Developer Tools & Infrastructure** (Track 2)

**Status: NOT submitted.** Final submission closes 19 January 2027, 15:59 UTC (17:59 Bucharest time; the page lists it as 23:59 UTC+8).

## Links

- GitHub repository: https://github.com/catalinc-builds/prunewatch-bittensor
- Live dashboard (GitHub Pages, static snapshot at mainnet block 9,833,943): https://catalinc-builds.github.io/prunewatch-bittensor/
- Demo video (1:55, captioned MP4, GitHub release asset): https://github.com/catalinc-builds/prunewatch-bittensor/releases/download/v0.1/prunewatch-demo.mp4

## Form fields

**Project name:** PruneWatch

**Tagline / one-line intro:** See which Bittensor UIDs are next to be deregistered, before it happens.

**Selected track:** Developer Tools & Infrastructure

**Short description:** PruneWatch is a read-only CLI and static dashboard that reproduces the chain's deregistration (pruning) rules from public Bittensor chain data. For every subnet it shows which UID the next registration would replace, the full pruning order, which neurons are still immune and for how long, owner-immune UIDs, and whether the min-non-immune fallback applies. Miners can check their own hotkey, and snapshot diffs show which UIDs were replaced between two blocks.

**Project description:**

When a Bittensor subnet is full, every new registration deregisters an existing neuron: the lowest-emission neuron that is not protected by the immunity period or by owner immunity, with a fallback to immune neurons when too few non-immune neurons remain. Miners usually discover this only after they lose their slot, and the rule is spread across hyperparameters and chain logic that are hard to inspect by hand.

PruneWatch makes that rule visible. It reads metagraphs and pruning hyperparameters from public RPC endpoints (no wallet, no API key, no transactions) and re-implements the documented get_neuron_to_prune logic. It provides:

- `prunewatch overview`: one line per subnet with fullness, immunity period, immune count and the next UID to be pruned.
- `prunewatch subnet N`: the pruning order with risk labels, immunity time left, and a what-if simulation of the next K registrations.
- `prunewatch hotkey <ss58>`: deregistration risk of one hotkey on every subnet it is registered on.
- `prunewatch snapshot` / `prunewatch diff`: save chain state (optionally at a historical block) and compare two points in time to see which UIDs were replaced.
- `prunewatch report`: a static HTML dashboard that can be hosted anywhere, including GitHub Pages.

All commands can run offline from saved snapshots; two real mainnet snapshots about 10 days apart are included. The pruning logic has 12 offline unit tests.

Limitations are documented in the README: the rank is a snapshot and changes as emissions change, and root (netuid 0) is shown as indicative only.

**Short pitch / go-to-market (written summary):**

Target users are miners and validators who pay registration burns and lose them when deregistered, subnet operators who tune immunity_period and owner immunity, and tooling builders who want deregistration risk as data. PruneWatch starts as a free open-source CLI and dashboard. Next steps: scheduled snapshots with alerts (for example a webhook or Telegram message when a watched hotkey enters the top of the pruning order), integration into miner deployment scripts and monitoring stacks, and a hosted dashboard refreshed every epoch. Distribution would go through the Bittensor developer community, subnet Discords and ecosystem tooling lists. A hosted alerting tier for operators running many hotkeys is the natural paid option; the CLI stays open source.

**GitHub repository:** https://github.com/catalinc-builds/prunewatch-bittensor

**Demo video:** https://github.com/catalinc-builds/prunewatch-bittensor/releases/download/v0.1/prunewatch-demo.mp4

**Prototype:** CLI in the repository; live dashboard at https://catalinc-builds.github.io/prunewatch-bittensor/

**Testnet NetUID:** not required for Track 2.

**Pre-existing work:** none. Built during the hackathon with AI assistance, disclosed in the README.

## Checkpoints

- Checkpoint #1 (project proposal, closed 9 Dec 2026) and #2 (working prototype, closed 25 Dec 2026) were missed.
- Checkpoint #3 (Build in Public, X post) is open until 15 Jan 2027, 15:59 UTC (17:59 Bucharest). It asks for a post on X from the participant's account with project name, track, a short summary, a visual, and #Bittensor #BittensorHackathon, then the post URL in the Typeform https://xsxo494365r.typeform.com/to/EJg4wU9k. Not done.
