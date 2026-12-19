# Design

## Context

Client hosts get their private namespace from the IDM DNS server, but the legacy drop-in made it a
best-effort co-tenant of the public resolver:

- A `resolved.conf.d` drop-in cannot bind a domain to one server: `[Resolve] DNS=` entries all
  share the single global `Domains=` list; resolved queries global servers in parallel and treats
  an authoritative **NXDOMAIN as a valid winning answer** — no failover, negative-cached to the SOA
  MINIMUM. With a publicly registered `company_domain` the public resolver shadows the private
  zone on every client (production NotReady cascade).
- Per-server domain binding exists **only per-link** (NetworkManager `ipv4.dns` +
  `ipv4.dns-search` `~` route-only entries, or `systemd.network` equivalents).
- `ipa-client-install` itself rewrites the link's DNS/search state, so the binding must be applied
  **after** the client enrollment task, not before.

## Goals / Non-Goals

**Goals**

- Single responder per namespace on every IPA client: IDM for `{{ company_domain }}` + the private
  reverse zone; the public fallback (Google by default) for the rest.
- Portable: works on any host/NIC/subnet with zero DNS-specific configuration; everything
  overridable for exotic topologies.
- Idempotent steady state: reconverge all-changed=0, no resolved restarts.

**Non-Goals**

- Server-side (idm host) binding — companion `tcharl.freeipa_server` change.
- DNSSEC/DNSOverTLS/stub-listener tuning.
- Split-horizon public publishing (reverse-proxy layer, separate concern).

## Decisions

### D1 — Per-link exclusive binding after enrollment

`tasks/dns.yml`, included from `tasks/freeipa-client.yml` where the legacy drop-in task lived
(after `ipa-client-install`):

- `ipv4.dns` = `securehost_idm_ip` (existing fact: resolved from the idm host's network facts).
- `ipv4.dns-search` = `~{{ company_domain }} ~<reverse>.in-addr.arpa` (route-only; preserves
  unqualified-name search behavior against the private zone only).
- `ipv4.ignore-auto-dns` = yes (DHCP cannot add unscoped servers to the link).

*Alternative (rejected)*: global `Domains=~zone` in the drop-in — the exact production failure.

### D2 — Fallback-only drop-in

`head.conf` renders `[Resolve]` with one `DNS=` per `securehost_dns_fallback` entry (default
`['8.8.8.8']`), no `Domains=`, no IDM IP. Template diff drives the existing
`Restart systemd-resolved` handler (content-gated).

### D3 — Facts-derived, override-ready (portability)

| Derivation | Source fact | Override |
|---|---|---|
| IDM server IP | `securehost_idm_ip` (existing) | — (topology declares idm) |
| Client NIC | `preferred_nic` → default route (`securehost_dns_nic` fact) | — |
| Connection profile | attached to the NIC (`nmcli -g connection.name device show <nic>`) | `securehost_dns_connection` |
| Reverse network | `securehost_idm_dns_cidr` (default: `/24` of `securehost_idm_ip`) | same variable |
| Public fallback | `securehost_dns_fallback` (default `['8.8.8.8']`) | same variable |
| Link management | enabled | `securehost_dns_per_link: false` |

Reverse-zone string (`securehost_dns_reverse_zone`) is computed once in `tasks/facts.yml` per the
monorepo "derived values live in facts" rule; octet-aligned prefixes only.

### D4 — `community.general.nmcli`, `state: present` + `conn_reload: true` + change-gated reapply

Idempotence by construction; profile pushed only on change. Never `state: absent` on the active
profile; module type vocabulary (`ethernet`) — never NM settings names (`802-3-ethernet`).
`state: present` alone only updates the **stored profile**: NetworkManager keeps the running
lease (DHCP resolver included) until the connection is re-activated — molecule run 1 caught this
(`resolvectl status` still showed the DHCP DNS). The binding task is followed by
`nmcli device reapply <nic>` gated on the binding having changed: reapply pushes the updated
profile into the live device in place — no deactivate/activate cycle, so no SSH blip — and is
skipped entirely in steady state.

### D5 — Zone decision belongs to this role; routing is the implementer (2026-12-17 review)

Separation of concerns: `tcharl.ansible_routing` is a pure route implementor (firewalld zones,
services, ports, sources, masquerade, default route — firewalld-only, never NetworkManager). The
policy choice — *which zone is secure enough for this host to talk to idm* — sits with the role
that owns the host's identity relationship to idm, i.e. this role (and `tcharl.freeipa_server`
for idm's own link). Consequence: the role that pushes the NM profile is the same role that
states `connection.zone` on it — which is exactly the role whose reapply would otherwise clobber
routing's permanent binding.

Mechanism (tasks 4.1–4.2): decide, don't parrot. `securehost_firewalld_zone` explicit → pin it;
`''` (default) → pin the live zone **only when live ≠ firewalld default zone**, else omit so the
interface follows the default zone dynamically. A mirror-style "always pass the live zone" was
rejected: it freezes default-zone hosts (the `FedoraServer` pin) and turns a transient runtime
state into permanent profile state. The bootstrap concern (reading a zone a previous run clobbered)
is dissolved by play order: in `osgiliath-configure.yml` routing re-establishes the runtime binding
with `immediate: true` before securehost reads it.

Vocabulary constraint: **built-in firewalld zones only** (`trusted`, `internal`, `public`, `dmz`) —
the installed `ansible.posix` has no `firewalld_config` and `firewalld` cannot create zones;
trimming a built-in is done with service removals (`state: disabled`), which the module supports.
Corollary keeping the pin's blast radius small: source-scoped trust (`enabled_sources`) is
unaffected by interface re-activation — only interface-bound whitelist zones (`internal` rows of
the platform policy map) ever needed a `connection.zone` pin.

## Risks / Trade-offs

- **`ipa-client-install` later in a different run rewrites the link** — acceptable: next
  converge restores the profile (module diff), same self-healing as the drop-in; the change-gated
  reapply re-applies it to the live device in the same pass.
- **Link re-activation blip** on profile push — avoided: reapply is in-place, no deactivate;
  DHCP lease preserved (`dns4_ignore_auto` only drops the injected resolver, not the address).
- **Clients whose default route is not the IDM-served link** (multi-NIC) — bind the profile
  matching `preferred_nic`; documented inventory escape hatch.
