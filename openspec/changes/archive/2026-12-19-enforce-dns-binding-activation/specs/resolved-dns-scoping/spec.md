# Resolved DNS Scoping — Delta

## ADDED Requirements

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
