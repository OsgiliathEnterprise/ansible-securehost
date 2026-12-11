# Design

## Context

`tasks/freeipa-client.yml` currently carries two shell tasks (lines ~72 and ~91) that each run `kdestroy 2>/dev/null || true; echo '{{ company_realm_password }}' | kinit admin` followed by an `ipa cert-find`/`ipa cert-show` pipeline, locally on the client with `become: true`. They are the only remaining task-file `kinit` users in this role (AGENTS.md documents them as the standing exception) and the only consumers of the ambient ticket cache. `community.general` is not yet in `requirements-collections.yml`. The monorepo has three prior generations of the replacement pattern; `tcharl.ansible_nameserver/tasks/delete-outdated-ptr.yml` is the AGENTS.md exemplar (ensure cache dir → pre-clear cache → `community.general.krb_ticket` → CLI with `environment: KRB5CCNAME:`).

## Goals / Non-Goals

**Goals:**
- Zero `kinit`/`kdestroy` invocations in `tasks/` (testinfra tests excluded — see Non-Goals).
- One admin ticket per converge serves both CA queries; the client's ambient ticket cache is never touched.
- The refactor is invisible to `role-idempotence`: every new task reports ok, never changed, on reconverge.

**Non-Goals:**
- No change to `molecule/default/tests/test_kerberos.py` / `test_ipa_server.py` — there `kinit` is the test subject, not an auth mechanism.
- No generalization into a shared ticketing include (see D2) and no migration of other roles' ticketing.
- No change to the CA anchor copy task, handlers, or defaults.

## Decisions

### D1: Mint on the idm host and delegate both queries there
The `krb_ticket` task and both `ipa` query tasks `delegate_to: "{{ groups[idm_group] | first }}"` with `become: true`, matching the nameserver and cockpit exemplars (orchestration's static gate requires password-mode call sites to mint on the FreeIPA server). The queries are read-only RPCs whose only output is `stdout` consumed by the client-side anchor `copy` task, so delegation changes nothing observable on the client.
**Alternative considered:** minting locally on the client (smaller diff, no new delegation) — rejected: it pipes the realm admin password through a client shell and diverges from every exemplar; the client is also untrusted relative to idm.

### D2: Inline the nameserver-style trio instead of vendoring `_krb_ticket.yml`
This role has a single ticket purpose, so the three tasks (ensure dir, pre-clear, mint) are written inline in `freeipa-client.yml` following the exemplar.
**Alternative considered:** copying `tcharl.ansible_orchestration/tasks/_krb_ticket.yml` — rejected: its machinery (keytab/password mutual exclusion, slug derivation, assert block) exists for 10+ call sites; vendoring it here would duplicate an abstraction this role doesn't need yet, and roles are separate repos so importing it is impossible.

### D3: One ticket, purpose `ca-cert`, named per consuming client
Both queries consume one ticket minted once before them. Cache path facts live in `tasks/facts.yml` (monorepo rule: derived values computed once): `securehost_scratch_cache_dir` (e.g. `/tmp/securehost`) and `securehost_ca_cert_ccache` = `{{ securehost_scratch_cache_dir }}/{{ inventory_hostname }}-ca-cert.ccache`. The `inventory_hostname` component is load-bearing: clients in the same play converge in parallel and would otherwise pre-clear each other's cache file on the shared idm host (cockpit's `/tmp/{{ cockpit_enrolled_hostname }}-ca-provision.ccache` uses the same per-consumer naming).
**Alternative considered:** principal+purpose naming (`admin.ca-cert.ccache`, orchestration's scheme) — rejected for this call site: it collides across parallel clients minting the same principal for the same purpose.

### D4: Retries stay on the queries only; minting fails fast
The `retries: 3` / `delay: 5` / `until: rc == 0` guards remain on the two query tasks. The `krb_ticket` task gets no retries: a failed ticket mint is a hard precondition failure (KDC down, wrong password), not transient query noise, and the exemplar likewise does not retry minting.

### D5: Shell tasks stay shell, with the shell-exception comment
No native module reads arbitrary `ipa cert-find`/`cert-show` fields (`freeipa.ansible_freeipa.ipacert` handles issuance, not retrieval), so the pipelines stay `ansible.builtin.shell` per the shell exception rule, and each gains a comment stating why. Each keeps its existing `changed_when: false`, `become: true`, and `no_log` policy (`secure_logs` on the serial query, `true` on the cert query); only the `kdestroy`/`kinit` lines leave and `environment: KRB5CCNAME:` arrives.

### D6: `community.general` added to `requirements-collections.yml` only
That file is the sole collection manifest (`requirements-standalone.yml`/`requirements-monorepo.yml` list roles only). The collection is already exercised by sibling roles, so no CI changes are needed.

## Risks / Trade-offs

- [Parallel converges sharing one cache file on idm] → per-consumer `inventory_hostname` component in the cache name (D3); the pre-clear then only races with itself.
- [Scratch dir/mint run as root on idm, leaving `/tmp/securehost` behind] → acceptable ephemeral state: mode `0700`, root-owned, cache file pre-cleared every run; identical residue to the nameserver/cockpit exemplars.
- [`krb_ticket` shells to `kinit -c`, which cannot create the cache's parent directory] → the ensure-directory task (mode `0700`, root) precedes minting, as the exemplar comments require.
- [Delegating queries to idm assumes `ipa` CLI + keytab present there] → guaranteed: idm runs FreeIPA server; the same host already answers the `ipahost` delegated task in this file.
- [Minting without retries turns transient KDC blips into hard failures] → accepted trade-off (D4); molecule's prepare phase guarantees the KDC is up before converge.

## Migration Plan

Pure task-internal refactor with no persistent state changes: deploy by merging; rollback by `git revert`. Validation gate: `destroy → converge-monorepo → verify-monorepo` on the host-OS-matched scenario plus a reconverge for idempotence (the `role-idempotence` zero-changed guarantee is the regression net for the new `changed_when: false` tasks).
