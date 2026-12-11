# Tasks

## 1. Dependency and facts

- [x] 1.1 Add `community.general` to `requirements-collections.yml` and verify with `ansible-galaxy collection install -r requirements-collections.yml` (or the role's lint gate) that the collection resolves.
- [x] 1.2 Add the scratch-cache facts to `tasks/facts.yml` per design D3 — `securehost_scratch_cache_dir` and `securehost_ca_cert_ccache` (path includes `{{ inventory_hostname }}` to survive parallel converges) — and verify the role's syntax check passes (`ansible-playbook --syntax-check` via the molecule lint/tox env) and a converge shows the Facts tasks ok. *(Implementation note: the two facts require two separate `set_fact` tasks — a value cannot reference a sibling key of the same task; confirmed by converge.)*

## 2. Ticket acquisition in tasks/freeipa-client.yml

- [x] 2.1 Before the CA serial task, add the nameserver-exemplar trio — ensure `securehost_scratch_cache_dir` (`state: directory`, root, mode `0700`), pre-clear `securehost_ca_cert_ccache` (`state: absent`, `changed_when: false`), mint `admin` with `community.general.krb_ticket` (`password: company_realm_password`, `cache_name: securehost_ca_cert_ccache`, `delegate_to` idm host, `become: true`, `no_log: "{{ secure_logs }}"`, `changed_when: false`) — with a header comment citing the scratch-cache pattern, and verify converge runs the three tasks ok/never-changed and the cache file exists on the idm host afterwards.

## 3. Query rewrite (no shell kinit)

- [x] 3.1 In "Freeipa-client | Get FreeIPA CA certificate serial number": delete the `kdestroy`/`kinit` lines, add `environment: KRB5CCNAME: "{{ securehost_ca_cert_ccache }}"`, add `delegate_to` the idm host, keep `retries`/`until`/`changed_when: false`/`no_log`, and add the shell-exception comment (no native module for `ipa cert-find` field extraction) per design D5 — verify converge reports the task ok with a non-empty serial `stdout` and `grep -rn 'kinit\|kdestroy' tasks/` returns no matches.
- [x] 3.2 In "Freeipa-client | Retrieve FreeIPA CA certificate": same transformation (`KRB5CCNAME` env, `delegate_to` idm, shell-exception comment, no minting retries per design D4) — verify converge writes `/etc/pki/ca-trust/source/anchors/ipa-ca.pem` on the client with the VALID CA content and the existing "Install FreeIPA CA anchor certificate" copy task is unchanged.
- [x] 3.3 Remove the stale "##### Commands for testing / #### kinit admin" comment block above the CA tasks (dead reference to the removed mechanism) and verify `grep -rn 'kinit' tasks/` is empty.

## 4. Integration verification

- [x] 4.1 Run the full molecule cycle on the host-OS-matched scenario (macOS: `uv tool run --python 3.13 --with tox tox -e destroy -- --scenario-name=parallels` → `converge-monorepo` → `verify-monorepo`) and verify verify-stage passes, including the existing Kerberos testinfra tests (`test_kerberos.py` still proves ambient `kinit` works, unaffected by the refactor).
- [x] 4.2 Reconverge for idempotence (`converge-monorepo` a second time, or `idempotence-monorepo` if the scenario supports it) and verify all-changed=0 for the role's tasks — the new dir/pre-clear/`krb_ticket` tasks must report ok, never changed, satisfying the `kerberos-ticket-auth` and `role-idempotence` requirements.

## Workflow follow-up

- Update the shell-exception sentence in the monorepo `ansible/roles/AGENTS.md` to drop `tcharl.ansible_securehost` from the "kinit: still shell" list (outside this change's allowed edit root; coordinate with the monorepo repo).
- Archive the change after review requirements are satisfied and verify the archived specs land `kerberos-ticket-auth` under `openspec/specs/`.
