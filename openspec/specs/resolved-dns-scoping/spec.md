# Resolved DNS Scoping

## Purpose

Defines how IPA client hosts scope private DNS resolution: the IDM DNS server is the exclusive
responder for the company domain and its private reverse zone, reached through a per-link
NetworkManager binding applied after ipa-client-install, while the systemd-resolved drop-in
contributes only a public fallback for everything else.

## Requirements

### Requirement: Client private namespace resolves exclusively via the IDM server

Every IPA client host SHALL route lookups for the company domain and the private subnet's reverse
zone **exclusively** to the IDM DNS server. The public fallback resolver MUST NEVER be a candidate
for the private namespaces: a `resolved.conf.d` drop-in assigns routing domains to every global
server, so a global `Domains=` entry naming the private namespaces is forbidden — for a publicly
registered company domain the public resolver returns a valid NXDOMAIN and no failover to IDM
occurs (the production worker NotReady cascade).

Scoping SHALL be achieved through per-link configuration applied **after** `ipa-client-install`
(which otherwise rewrites the link's DNS state): the managed NetworkManager connection carries
`ipv4.dns` = the IDM server IP, `ipv4.dns-search` = `~<company_domain>` and
`~<reversed-zone>.in-addr.arpa` (route-only), and `ipv4.ignore-auto-dns` enabled — persisted in
the connection profile.

#### Scenario: Resolver binds the private zones to IDM only

- **WHEN** a test runs `resolvectl status` on a converged client
- **THEN** the company domain and the private reverse zone appear bound to the link served by the
  IDM IP, and neither namespace appears against the public fallback server

#### Scenario: Profile carries the binding

- **WHEN** a test inspects the NetworkManager connection attached to the client's exposed NIC
- **THEN** `ipv4.dns` is the IDM IP, `ipv4.dns-search` carries the `~`-scoped company domain and
  reverse zone, and `ipv4.ignore-auto-dns` is `yes`

#### Scenario: Unqualified name resolution preserved

- **WHEN** a process on the client resolves an unqualified hostname
- **THEN** search-list resolution against the company domain still succeeds through the IDM
  server, matching the previously working configuration's behavior

### Requirement: Client global drop-in contributes only the public fallback

`/etc/systemd/resolved.conf.d/head.conf` on the client SHALL contain only the public fallback:
one `DNS=` line per entry of `securehost_dns_fallback` (default: the single address `8.8.8.8`),
**no** `Domains=` line, no IDM address. Public resolution MUST keep working through it.

#### Scenario: head.conf is public-fallback-only

- **WHEN** a test inspects the drop-in on a converged client
- **THEN** it contains exactly the `DNS=` lines for the fallback server(s) and no `Domains=` line
  and no IDM address

#### Scenario: Legacy global-domains drop-in is superseded

- **WHEN** the role converges on a client still carrying the previously deployed head.conf with
  the global `Domains=` line and the IDM `DNS=` entry
- **THEN** the template rewrites head.conf to the public-fallback-only content and
  `Restart systemd-resolved` fires exactly once for that transition

### Requirement: Client scoping is topology-portable

The binding SHALL be derived from facts — IDM IP from the existing `securehost_idm_ip` fact, NIC
from `preferred_nic` falling back to the default-route interface, reverse zone from
`securehost_idm_dns_cidr` (default: the /24 containing the IDM IP), connection profile
auto-detected from the NIC — so clients on any hardware/NIC/subnet converge **without
DNS-specific configuration**. Each derivation SHALL have an explicit override:
`securehost_dns_connection`, `securehost_idm_dns_cidr`, `securehost_dns_fallback`, and
`securehost_dns_per_link: false` (link not managed by NetworkManager — the fallback-only drop-in
still converges). No interface or connection name SHALL be hard-coded in the role.

#### Scenario: Foreign hardware converges transparently

- **WHEN** the role converges on a client whose NIC is named differently (e.g. `ens3`,
  `enp0s6`, `bridge_enp5s0`) on a different subnet, with no DNS variables set beyond
  `company_domain` and the idm group
- **THEN** the binding lands on that client's actual connection with the IDM IP and the correct
  reverse zone, with no operator-provided NIC or connection name

#### Scenario: Opt-out keeps the host usable

- **WHEN** an inventory sets `securehost_dns_per_link: false`
- **THEN** no NetworkManager profile is modified, the fallback-only drop-in still converges, and
  the run completes without failure

### Requirement: Client scoping is persistent and content-gated

Re-converging on an already-scoped client SHALL change neither the drop-in nor the connection
profile and restart systemd-resolved zero times; a change to the private CIDR, the company
domain, or the fallback list updates the affected artifacts and restarts resolved at most once.

#### Scenario: Re-convergence is a no-op

- **WHEN** the role is re-converged on an already-scoped client
- **THEN** the drop-in and the NetworkManager connection report unchanged and systemd-resolved is
  not restarted

### Requirement: Binding is enforced on the live resolver, not only on the profile

After a convergence in which the binding changed, the RUNNING systemd-resolved state — not
just the stored NetworkManager profile — MUST present the contract on the bound link.
Storing the profile is necessary but not sufficient: activation that no-ops on an
already-active connection MUST NOT be relied upon, and the link MUST be re-activated through
a mechanism that pushes the stored profile onto the active device without a
connectivity-disrupting disconnect.

#### Scenario: Active connection receives the updated profile

- **WHEN** the binding task changes the profile of a connection that is already active on
  its device
- **THEN** the live `resolvectl dns` for that device is exactly the IDM server (a retained
  DHCP resolver is a failure) and the live `resolvectl domain` for that device is exactly
  the configured route-only domain set

#### Scenario: Activation does not disrupt the session

- **WHEN** the updated profile is pushed to the active device
- **THEN** the device keeps its address and the SSH control path survives (no
  disconnect/reconnect cycle is used to force activation)

#### Scenario: Steady-state reconvergence never activates

- **WHEN** a convergence runs in which the binding task reports no change
- **THEN** the activation handler is skipped entirely and the DNS scope (drop-in, connection
  binding) reports unchanged

#### Scenario: Live state is verified by the test suite

- **WHEN** the molecule verifier runs against a converged instance
- **THEN** a test asserts the live per-link DNS, live per-link domains, and the global pool
  (fallback present, no route-only domain), mirroring the profile-level assertions
