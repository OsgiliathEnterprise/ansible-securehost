# Proposal

## Why

The drop-in deployed by `Freeipa-client | add internal domain dns` sets a **global** `[Resolve]`
block: `DNS=<idm ip>` + `DNS=8.8.8.8` + `Domains=~<company_domain> ~<reverse>.in-addr.arpa`.
systemd-resolved assigns those routing domains to **every** global server — including the public
resolver — and treats 8.8.8.8's authoritative NXDOMAIN for a publicly registered company domain as
a valid winning answer (parallel query, no failover, negative-cached). Internal resolution breaks:
this caused the production worker NotReady cascade (kube-proxy could not resolve
`master.internal.osgiliath.net`, breaking the CNI chain). Molecule masks the defect because
`.test` is unregistered and yields SERVFAIL, which does trigger failover.

## What Changes

- **BREAKING** (resolver contract): the client's private namespace (company domain + private
  reverse zone) is served by the IDM DNS server **only**. The public resolver is never a candidate
  for it.
- The binding moves to the only mechanism that expresses it: **per-link** NetworkManager
  configuration on the client's managed connection — `ipv4.dns` = IDM IP, `ipv4.dns-search` =
  route-only (`~`-prefixed) private zones, `ipv4.ignore-auto-dns` = yes — applied after
  `ipa-client-install` (which otherwise rewrites the link's DNS state).
- `/etc/systemd/resolved.conf.d/head.conf` becomes public-fallback-only: `DNS=` lines from
  `securehost_dns_fallback` (default `8.8.8.8`) and **nothing else** — no `Domains=`, no IDM
  address.
- The binding is **hardware-independent**: client NIC/IP, IDM IP and reverse zone are derived from
  existing facts (`preferred_nic`/default route, `securehost_idm_ip`, `securehost_idm_dns_cidr`);
  no interface name is hard-coded. Everything remains overridable: `securehost_dns_connection`,
  `securehost_idm_dns_cidr`, `securehost_dns_per_link`, `securehost_dns_fallback` — so any
  topology (different NICs, subnets, upstreams) works transparently or with explicit overrides.
- Idempotent + content-gated: profile push self-gates (module idempotence), resolved restarts
  only when the drop-in actually changes.

## Impact

- Affected specs: `resolved-dns-scoping` (client side of the contract shared with
  `tcharl.freeipa_server`)
- Affected code: `tasks/freeipa-client.yml`, `tasks/dns.yml` (new), `tasks/facts.yml`,
  `defaults/main.yml`, `templates/systemd-resolved.conf.d/head.j2`,
  `molecule/default/tests/test_domain_wiring.py`
- Companion changes: `tcharl.freeipa_server/scope-private-dns-to-idm` (server side),
  `tcharl.ansible_orchestration/harden-join-gate-and-dns-contract` (cross-host contract)
