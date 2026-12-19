# Tasks

## 1. Activation mechanism

- [x] 1.1 Rewrite handler `Activate managed NetworkManager connection` in
      `handlers/main.yml`: replace `community.general.nmcli state: up` with
      `ansible.builtin.shell: nmcli device reapply {{ securehost_dns_nic }} || nmcli con up
      "{{ securehost_dns_conn }}"` (+ shell-exception comment citing the con-up no-op
      evidence and reapply semantics).
- [x] 1.2 Confirm `tasks/dns.yml` keeps the single activation implementation: binding task
      still notifies the handler, existing `flush_handlers` unchanged, no twin task added.

## 2. Live-state verification

- [x] 2.1 Add `test_resolved_live_state_scoped` to the molecule tests (all scenarios share
      the test file): runtime default-route device + connection discovery, `resolvectl dns` /
      `resolvectl domain` parsing tolerant of `Link <n> (<dev>):` rendering, assertions per
      design D3 (live link DNS == IDM server, live link domains == stored route-only set,
      global fallback present, no route-only domain in global; global DNS set containment
      only).
- [x] 2.2 Keep the existing profile-level tests unchanged; ensure the new test shares no
      state with them.

## 3. Lint

- [x] 3.1 `tox -e lint` green (yamllint + flake8 + ansible-lint) — no line-length regressions
      in the test file (79-char limit, no `l` variables).

## 4. Verification

- [ ] 4.1 Full molecule cycle `destroy → converge-monorepo → verify-monorepo` on the
      host-OS-matched scenario (macOS → parallels) green, with the new live-state test
      passing on a cold instance (the profile stored during THIS convergence is proven live).
- [ ] 4.2 Reconverge idempotence: second converge changed=0 — activation task skipped (gate
      not reached), no resolved restarts.
- [ ] 4.3 Destroy VMs after green (rule 8).
