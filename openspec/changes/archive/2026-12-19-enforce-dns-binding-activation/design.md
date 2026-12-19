# Design

## Context

See proposal.md — Why. The binding in `tasks/dns.yml` notifies
`Activate managed NetworkManager connection` (handlers/main.yml), which runs
`community.general.nmcli state: up`. Source-verified: the module's `state == 'up'` branch only
executes `nmcli con up <conn>`; NetworkManager treats activating an already-active connection
on its device as a no-op, so stored profile changes never reach the running resolver. The
sibling role `tcharl.freeipa_server` hit exactly this in CI (profile correct, live link kept
the DHCP resolver) and fixed it with a change-gated `nmcli device reapply` task.

Constraints:
- Activation must not disconnect the SSH control path (molecule and production operate over
  the bound NIC).
- Steady-state reconvergence must remain changed=0 (role-idempotence spec).
- No native Ansible module covers "push stored profile onto active device": the shell
  exception comment is required by the monorepo practices.

## Goals / Non-Goals

**Goals**
- Live `resolvectl` state on the bound link provably equals the stored binding after any
  converge that changed it.
- One activation mechanism, used by both the in-file path and the handler, that works on an
  active connection.
- A molecule live-state test that would have caught the CI failure class.

**Non-Goals**
- No change to the binding content, sanitization, zone-pin decision, or defaults.
- No orchestration-role changes (it has no nmcli usage; it inherits via the securehost
  dependency and is covered when securehost is fixed).

## Decisions

1. **`nmcli device reapply <nic> || nmcli con up "<conn>"` in one shell task**, gated on the
   binding task's `changed` plus the same guards as the binding (`dns_per_link`, non-empty
   conn). `device reapply` is the only NM call that pushes an updated profile onto the active
   device without a disconnect; the `con up` fallback covers the not-yet-active device.
   `changed_when: true` is truthful under the change-gate (steady-state never reaches the
   task) — documented in the shell-exception comment. Alternative rejected: `nmcli device
   modify` (duplicates the whole binding logic at a second call site — divergence-prone).
2. **Handler repurposed, not deleted**: `Activate managed NetworkManager connection` runs the
   same reapply command (its `securehost_dns_conn` / `securehost_dns_nic` context is already
   in scope). Deleting the notify and relying on a mid-file task alone was rejected because
   the handler+flush pattern is the role's established deferred-activation idiom (design D3/D4
   of the archived scope change); keeping one command body in the handler and a twin in the
   file risks drift — so the binding keeps notifying the handler and the file only flushes,
   i.e. **single implementation lives in handlers/main.yml**; the in-file task list gains no
   twin. (Chosen shape: handler = reapply || con up; binding task keeps
   `notify: Activate managed NetworkManager connection`; existing flush stays.)
3. **Live-state test** mirrors `test_resolved_live_state_scoped` from freeipa_server
   (`molecule/*/tests/`): default-route device discovery at runtime, `resolvectl dns`/`domain`
   parsing tolerant of the `Link <n> (<dev>):` rendering, assertions: live link DNS ==
   stored ipv4.dns (IDM ip), live link domains == stored route-only set (all `~`-prefixed),
   global pool contains the fallback and no `~` domain. Never assert an exact global DNS set
   (platform DHCP legitimately joins the default pool — containment only).

## Risks / Trade-offs

- `device reapply` requires NM ≥ 1.12 — all supported boxes (Fedora 43/44) exceed it.
- A transiently unconnected device makes `reapply` fail → the `|| con up` fallback activates
  instead; hard failure only if both fail, which is a genuinely broken link.
- Live-state test is sensitive to a stale resolved daemon — that is the point (the
  trailing-whitespace defect class), not a flake source.

## Migration Plan

Forward-only; no state migration. Old converges' stored profiles remain valid — the next
changed convergence pushes them live.

## Open Questions

None.
