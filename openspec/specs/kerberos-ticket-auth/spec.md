# kerberos-ticket-auth Specification

## Purpose

Governs how this role authenticates Kerberos-dependent CLI queries (`ipa` commands): tickets are minted into pre-cleared, per-purpose scratch credential caches with `community.general.krb_ticket` and consumed via `KRB5CCNAME`, never acquired in-shell into the ambient credential cache.

## Requirements

### Requirement: Kerberos CLI queries authenticate via scratch-cache tickets
Tasks that run Kerberos-authenticated CLI queries SHALL authenticate with a ticket minted by `community.general.krb_ticket` into a per-purpose scratch credential cache, consumed via `environment: KRB5CCNAME:`. No task of this role SHALL invoke `kinit` or `kdestroy` in a shell command.

#### Scenario: CA certificate queries carry a scratch cache instead of kinit
- **WHEN** the role runs the FreeIPA CA serial-number and CA-certificate retrieval queries
- **THEN** each query task's environment contains `KRB5CCNAME` pointing at the role's scratch cache path, and no task in the role executes `kinit` or `kdestroy`

#### Scenario: Client ambient ticket survives role execution
- **WHEN** a valid ticket exists in the client's ambient Kerberos credential cache before the role runs
- **THEN** that ticket is still present and valid after converge completes

### Requirement: Ticket acquisition is pre-cleared, single per purpose, and never reports change
The scratch cache SHALL be deleted immediately before minting so a stale or expired ticket is never reused, the ticket SHALL be minted once per purpose and shared by all queries of that purpose, and the cache-directory, pre-clear, and `krb_ticket` tasks SHALL report no change (`changed_when: false`), with `no_log` on any password-mode mint.

#### Scenario: Stale ticket is never reused
- **WHEN** the role runs and a credential cache file already exists at the scratch cache path
- **THEN** the file is removed before `community.general.krb_ticket` mints a fresh ticket into it

#### Scenario: Reconverge reports zero changed for ticketing tasks
- **WHEN** the role is re-run on an already-configured host
- **THEN** the scratch cache directory, pre-clear, and ticket-acquisition tasks all report ok, never changed

### Requirement: Privileged password-mode tickets are minted on the FreeIPA server
Tickets for privileged principals minted in password mode SHALL be minted on the FreeIPA server host (`delegate_to` the idm host), and the queries consuming them SHALL run on that same host, so the realm admin password is never piped through a shell on a joined client.

#### Scenario: Admin password never reaches a client shell
- **WHEN** the role acquires the `admin` ticket for CA certificate retrieval
- **THEN** the `krb_ticket` task and both consuming `ipa` query tasks target the idm host, and no client-side task passes `company_realm_password` as shell input

### Requirement: CA anchor installation behavior is preserved
The ticketing refactor SHALL not change observable CA-certificate handling: the role continues to install the currently VALID FreeIPA CA certificate at `/etc/pki/ca-trust/source/anchors/ipa-ca.pem` (mode `0644`, root-owned) and triggers the CA-trust update handler only when the file content changes.

#### Scenario: CA anchor still installed and idempotent after refactor
- **WHEN** the role converges on a client whose CA anchor already matches the server's certificate
- **THEN** the certificate write task reports ok and no CA-trust update is triggered, and on a first converge the anchor file is written with the VALID CA certificate
