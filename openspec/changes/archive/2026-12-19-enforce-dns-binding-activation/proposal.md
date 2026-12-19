# Proposal

## Why

The per-link DNS binding writes the profile correctly but its activation path is provably
ineffective: the binding notifies the `Activate managed NetworkManager connection` handler,
which runs `community.general.nmcli state: up` — plain `nmcli con up`, which NetworkManager
no-ops on an already-active connection. The stored profile (ipv4.dns=IDM, route-only
`~`-domains, ignore-auto-dns) is therefore never guaranteed to reach the running resolver:
the live link can keep the DHCP resolver, silently un-scoping the private namespace. The
identical defect was caught in production-adjacent CI for the sibling role
`tcharl.freeipa_server` by its live-state test (`test_resolved_live_state_scoped`); securehost
has no live-state test at all, so its kube-host links are in exactly that unproven state —
contract correct on paper, live enforcement luck-dependent.

## What Changes

- `tasks/dns.yml`: add a change-gated activation task using `nmcli device reapply <nic>`
  (the only NM call that pushes an updated profile onto the active device without a
  disconnect), with an `|| nmcli con up <conn>` fallback for the not-yet-active case.
- Repurpose the `Activate managed NetworkManager connection` handler: reapply-based instead
  of `state: up`, so the notify path and the in-file activation agree.
- Add a molecule live-state test mirroring the freeipa_server one: bound link's live
  `resolvectl dns` equals the IDM server and its live `resolvectl domain` equals the
  configured route-only set; global pool carries the public fallback and never a route-only
  domain.
- No variable, default, or interface changes; no breaking behavior — steady-state
  reconvergence never reaches the new task (gated on the binding reporting changed).

## Capabilities

### New Capabilities

(none)

### Modified Capabilities

- `resolved-dns-scoping`: adds the requirement that the binding is not only stored on the
  profile but enforced on the LIVE resolver state of the bound link, activated via
  `nmcli device reapply` (con-up no-op insufficient), verified by a live-state molecule test.
