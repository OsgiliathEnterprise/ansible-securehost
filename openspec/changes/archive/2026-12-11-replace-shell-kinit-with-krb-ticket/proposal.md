# Proposal

## Why

`tasks/freeipa-client.yml` authenticates its two `ipa cert-find`/`ipa cert-show` queries with in-shell `kdestroy` + `echo '<password>' | kinit admin`. That pipes the realm admin password through a client shell, wipes the host's ambient Kerberos credential cache (destroying any ticket a human or other automation holds), and re-mints a ticket on every one of the two tasks. The monorepo has since standardized on `community.general.krb_ticket` minting per-purpose scratch caches, consumed via `environment: KRB5CCNAME:` (exemplar: `tcharl.ansible_nameserver/tasks/delete-outdated-ptr.yml`); this role is the last documented `kinit` exception in the monorepo AGENTS.md and converting it closes that gap.

## What Changes

- In `tasks/freeipa-client.yml`, remove the in-shell `kdestroy`/`kinit admin` from the "Get FreeIPA CA certificate serial number" and "Retrieve FreeIPA CA certificate" tasks; the shell pipelines keep only the read-only `ipa` query and authenticate via `environment: KRB5CCNAME:` pointing at a scratch cache.
- Add a ticket-acquisition trio before those tasks, following the nameserver exemplar: ensure a root-owned `0700` scratch cache directory, pre-clear the cache file (`state: absent`, `changed_when: false`), then mint the `admin` ticket with `community.general.krb_ticket` (`no_log`, `changed_when: false`) once on the FreeIPA server (`delegate_to` the idm host). Both queries then authenticate with that single ticket; the query tasks are delegated to the idm host so the admin password never flows to a client for ticketing.
- Add the scratch cache directory and cache file path as derived facts in `tasks/facts.yml` (per the monorepo "derived values live in facts.yml" rule), replacing the two duplicated inline kinit derivations.
- Add `community.general` to `requirements-collections.yml` (the only collection manifest; standalone/monorepo files list roles only).
- Keep each `ipa` query as `shell` (no native module reads arbitrary `ipa cert-find` fields) and add the shell-exception comment stating why, per the monorepo shell exception rule.
- Non-goals: the testinfra tests (`molecule/default/tests/test_kerberos.py`, `test_ipa_server.py`) keep their `kinit` usage — there `kinit` is the subject under test, proving the joined client can authenticate, not an authentication mechanism of the role. No change to molecule scenarios, defaults, or the CA-anchor install behavior.

## Capabilities

### New Capabilities

- `kerberos-ticket-auth`: Kerberos-authenticated CLI queries in this role authenticate with `community.general.krb_ticket`-minted, pre-cleared, per-purpose scratch credential caches consumed via `KRB5CCNAME`, never with in-shell `kinit` into the ambient cache; privileged password-mode tickets are minted on the FreeIPA server.

### Modified Capabilities

<!-- None: role-idempotence requirements (read-only tasks stay changed_when: false, zero-changed reconverge) still hold verbatim under the new ticketing mechanism; securehost-verification requirements are unaffected (tests untouched). -->

## Impact

- Affected files: `tasks/freeipa-client.yml` (two shell tasks + new ticket trio), `tasks/facts.yml` (new cache-path facts), `requirements-collections.yml` (new `community.general` collection).
- Dependencies: `community.general` collection (already used by sibling roles `tcharl.ansible_nameserver`, `tcharl.ansible_orchestration`, `tcharl.fedora_cockpit`, `tcharl.ceph`, so tooling and CI already exercise it); `ansible.posix`/`ansible.utils`/`freeipa.ansible_freeipa` unchanged.
- Runtime: requires `kinit` binary and root on the idm host (already true — it runs FreeIPA); no new packages on clients.
- Idempotence: the new tasks are ephemeral-state operations marked `changed_when: false`, preserving the `role-idempotence` zero-changed-reconverge guarantee; the ambient-cache `kdestroy` side effect on clients disappears.
- Validation gate: full molecule cycle on the host-OS-matched scenario (`destroy → converge-monorepo → verify-monorepo` plus reconverge for idempotence).
