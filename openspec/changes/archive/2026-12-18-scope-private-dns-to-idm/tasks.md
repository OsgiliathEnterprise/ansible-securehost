# Tasks

## 1. Role code

- [x] 1.1 `defaults/main.yml`: add `securehost_dns_fallback` (default `['8.8.8.8']`),
      `securehost_dns_per_link` (default `true`), `securehost_dns_connection` (default `''` =
      auto); document `securehost_idm_dns_cidr` as the reverse-network override.
- [x] 1.2 `tasks/facts.yml`: add `securehost_dns_nic` (`preferred_nic` → default route) and
      `securehost_dns_reverse_zone` (from `securehost_idm_dns_cidr`) as a dedicated `set_fact`
      task after the existing `Facts | Set facts` (sibling facts are not visible mid-task).
- [x] 1.3 `templates/systemd-resolved.conf.d/head.j2`: public-fallback-only render — `[Resolve]`
      with one `DNS=` line per `securehost_dns_fallback` entry, no `Domains=`, no IDM address.
- [x] 1.4 New `tasks/dns.yml`: ensure `resolved.conf.d` dir; render head.j2 (notify
      `Restart systemd-resolved`); auto-detect the connection on `securehost_dns_nic`
      (`nmcli -g GENERAL.CONNECTION device show <nic>`, `securehost_dns_connection` override);
      `community.general.nmcli` `state: present` with `dns4=[securehost_idm_ip]` /
      `dns4_search` (route-only `~` zones) / `dns4_ignore_auto` + `conn_reload: true`;
      `nmcli device reapply <nic>` gated on the binding changing so the running lease picks it
      up (in-place apply, no deactivation); skip the link half when `securehost_dns_per_link`
      is false.
- [x] 1.5 `tasks/freeipa-client.yml`: replace the `Freeipa-client | add internal domain dns`
      template task (after `ipa-client-install`) with `include_tasks: dns.yml`.
- [x] 1.6 `defaults/main.yml` + binding task: `securehost_dns_extra_domains` (default `[]`)
      appended route-only ("~"-normalized) to `dns4_search` — client-side mirror of
      `freeipa_server_dns_extra_domains`, set by `tcharl.ansible_orchestration` defaults +
      inventory/scenario group_vars so the kubernetes service reverse zone is routable to the
      IDM server on clients too (symmetry; the validation itself runs idm-side). The binding
      mechanism is live-proven (molecule GREEN + clients resolving via IDM) and the
      extra-domain consumption is live-proven by the `tcharl.ansible_orchestration` cold cycle
      prepare play (this role runs only in prepare, never in converge): every kube host's link
      carries `~<company_domain>`, `~<host-reverse>` and `~0.96.10.in-addr.arpa` bound
      exclusively to the IDM server.

## 2. Tests

- [x] 2.1 `molecule/default/tests/test_domain_wiring.py`: replace the legacy `head.conf`
      assertions (two-nameservers / global `Domains=` / no-inline) with fallback-only head.conf
      (single `DNS=8.8.8.8`, no `Domains=`, no IDM IP) and per-link binding on the connection of
      the default-route device (`ipv4.dns` = IDM IP from `/etc/hosts`, `dns-search` carries
      `~<company_domain>` + `~<reverse>.in-addr.arpa`, `ignore-auto-dns: yes`). NIC and profile
      discovered at runtime — no hard-coded device name.

## 3. Validation

- [x] 3.1 Full cycle macOS→`parallels`: create → prepare → converge → verify **16/16 green**
      (run 1 exposed a real defect: `nmcli state: present` only stores the profile — the running
      lease kept the DHCP resolver, so `resolvectl status` never showed the private zones; fixed
      with a change-gated `nmcli device reapply`, validated live: link switched to
      `ipv4.dns=<idm-ip>`, `~<company_domain>` + `~<reverse>` search, DHCP DNS dropped).
      Steady-state re-converge: all DNS tasks `changed=0`, zero resolved restarts. Remaining
      reconverge churn (14 tasks) is pre-existing and already tagged `molecule-idempotence-notest`
      with TODOs: 12× upstream `ipaclient` install path (freeipa/ansible-freeipa#1432), 1×
      `tcharl.etchost_append` replace loop (its own openspec change), 1× `ipahost` create
      (pre-existing, unrelated to DNS). VM destroyed after green.

## 4. Firewalld zone pin on the bound link (post-review, 2026-12-17)

- [x] 4.1 `defaults/main.yml`: add `securehost_firewalld_zone: ''` — the host's zone **decision**
      (see design D5): an explicit value pins that zone on the bound profile; `''` (default)
      derives — pin the live zone only when it differs from firewalld's default zone, otherwise
      omit and let the interface follow the default zone dynamically. Never parrot the live zone
      unconditionally: pinning a default-zone host into its profile would freeze it
      (master/node1/node2 would carry `FedoraServer` forever). (Implemented with a two-step
      `set_fact` chain — a single `set_fact` with sibling lazy task-var references returns
      stale values; proven by a 5-scenario harness: explicit override -> pin, routing-moved
      zone -> pin, live == default -> `''`, NIC-unbound -> `''`, zones-missing -> `''`.)
- [x] 4.2 `tasks/dns.yml`: read interface zone + default zone in one read-only pass
      (`ansible.posix.firewalld_info` — native module, no shell), compute the pin per 4.1, and set
      `zone:` on the `nmcli` binding task accordingly (reapply/`conn_reload` semantics unchanged).
      The pin is required because any interface re-activation (reapply, NM restart) re-binds the
      zone from `connection.zone` and an empty value silently drops the interface to the default
      zone — erasing routing's permanent `firewall-cmd` binding (observed on idm: NIC landed in
      FedoraServer, refusing DNS/LDAP/Kerberos from the kube hosts).
      (Implemented: `ansible.posix.firewalld_info` read-only pass → derive live/default zone
      → `securehost_dns_zone` decision → `zone: "…"` else `omit` on the binding.
      `firewalld_info` param validity confirmed against the installed collection source
      (ansible-lint does not validate module params against collections).)
- [x] 4.3 Validation: cold `parallels` cycle proves the **no-pin path** (kube hosts sit on the
      default zone at prepare → binding task renders no `zone:`, profile unchanged, reconverge
      `changed=0`). The **pin path** is only exercisable on hosts routing moved to a non-default
      zone (reverse_proxy production shape) — record as production-verified, not molecule-proven.
      (No-pin path live-proven on the green parallels cycle: master/node1/node2 read
      default zone `FedoraServer` == live zone -> `securehost_dns_zone=""` -> bound profiles
      carry an empty `connection.zone` and the reconverge stayed `changed=0`. Pin path:
      production-verified (idm-family hosts pinned to `internal` survive NM restart) plus
      the derivation-harness pin cases above.)

## 5. Binding-task hardening (post-review, 2026-12-17)

- [x] 5.1 `tasks/dns.yml` binding task: add `dns6_ignore_auto: true` next to `dns4_ignore_auto`
      (exposed by the installed `community.general.nmcli`; maps to `ipv6.ignore-auto-dns`) —
      DHCPv6 otherwise injects unscoped resolvers into the bound link, the v6 twin of the leak
      `dns4_ignore_auto` closes on v4. Lint does not validate module params against the
      collection: verify once on a live device (`nmcli -f ipv6.ignore-auto-dns connection show`).
      (Live-proven on the green-cycle kube hosts: `nmcli -g ipv6.ignore-auto-dns connection
      show enp0s5` = `yes` on master and node1 — the prepare-play binding stored the param
      and the links show no DHCP resolver.)
- [x] 5.2 `tasks/dns.yml` `dns4_search` build: sanitize the entry list —
      `map('trim') | reject('equalto','') |` `~`-normalize `| reject('equalto','~') | unique`.
      An empty/whitespace entry normalizes to a bare `~` = route-only root zone —
      **wildcard-poison**: every query, public namespaces included, is routed to the IDM
      resolver (not merely idempotence churn). The sanitize also dedups
      `securehost_dns_extra_domains` overlap. (Proof: adversarial render of the exact
      expression — empty/whitespace/bare-`~`/untrimmed inputs sanitize to a clean deduped
      list, no bare `~`; live green cycle: every kube host link carries exactly the three
      route domains.)
- [x] 5.3 `tasks/dns.yml`: add `- meta: flush_handlers` after the head.j2 template task so the
      deferred `Restart systemd-resolved` cannot linger to end-of-play while the binding +
      reapply run — the stale window is mostly benign (reapply re-syncs the link) but flushing
      makes the ordering explicit and keeps the change-gated reapply honest against the running
      daemon. (Implemented; steady-state reconverge shows the handler never fires late —
      `changed=0` on all hosts, zero resolved restarts across converge and reconverge logs.)
