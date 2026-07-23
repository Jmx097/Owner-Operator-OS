# Founder Cockpit G2 controlled launch checklist

> **Containment status:** these artifacts are preparation only. They do not authorize
> service changes, configuration installation, database migration, route exposure, or
> physical device pairing. Never reset servers as part of this checklist.

## 0. Evidence and operator approval gate (mandatory)

1. Record the date, operator, change ticket, approved maintenance window, rollback
   owner, and the exact reviewed artifact revision.
2. Run `scripts/verify_deployment.sh --preflight` and attach its output. An absent
   Founder Cockpit listener or stopped units are **expected before activation**, not
   an error by themselves.
3. Review the proposed unit identity, dedicated `StateDirectory` (mode `0700`), `UMask=0077`, database path, EnvironmentFile permissions,
   network binding (`127.0.0.1:4320`), Nginx named-limit-zone declarations, and the
   G2 device authentication policy. Keep credentials out of shell history and logs.
   **Security prerequisite:** before activation, the operator must migrate any current
   root-service secret embedded in a unit into a `0600` EnvironmentFile or credential,
   and select non-root service identities only after validating required filesystem
   permissions. This repository does not change live units.
4. **STOP. Obtain explicit written Operator approval before any** `daemon-reload`,
   `enable`, `restart`, or `reload nginx` **action.** This repository neither performs
   nor recommends automatic invocation of those actions.

## 1. Controlled implementation after approval

Perform only the separately approved change procedure, one component at a time:

- Install reviewed copies of the example unit/drop-ins after replacing every
  placeholder with approved values. Do not reuse a service user, a production path,
  or an environment file by assumption.
- Preserve local-only Cockpit binding. Apply the Nginx route snippet only in the
  approved glasses server context after creating the named rate/connection zones; it
  proxies public `/v1/` only to the loopback bridge (`127.0.0.1:8787`). Cockpit
  (`127.0.0.1:4320`) is never publicly proxied.
- G2 target API is bridge `/v1/`, including unauthenticated `/v1/health`; device
  Authorization is forwarded only to the bridge. The bridge alone applies durable
  device binding and per-device limits. Do not trust arbitrary client X-Forwarded-For.
- **G2 `/v0/` is legacy and stays blocked** until an explicit legacy-token and policy
  decision is approved. Do not make v0 a default compatibility route.
- Make one change, perform the approved daemon action, then capture status and logs
  with the normal privileged operating procedure. Do not reset a server to recover
  from an unexpected result.

## 2. Database migration gate

1. Identify the migration and confirm it is required; no live migration is implied
   by this launch checklist.
2. Run it first against an isolated **test database** using a representative backup
   and record schema/application checks.
3. Obtain migration-specific approval, take and verify a restorable **backup**, then
   schedule the **production migration** in its own maintenance window.
4. Apply production migration once, verify schema/version and read-only application
   behavior, and keep the tested rollback/restore procedure available. Stop on any
   mismatch; do not improvise data repair.

## 3. Controlled test matrix

| Gate | Method | Expected result | Stop / rollback trigger |
|---|---|---|---|
| Process containment | `--preflight` | no unintended listener; unit states understood | unknown active process or port |
| Local liveness | local `/healthz` after approved start | HTTP 200 only on loopback | non-200 or external bind |
| Local authentication | environment-only `FOUNDER_COCKPIT_G2_TOKEN` with `--local` | authenticated `/v1/brief` is HTTP 200 | 401/5xx or token exposure |
| Route containment | approved external probe | `/healthz` and authenticated `/v1/` only | any unapproved route exposed |
| Legacy containment | request `/v0/` without legacy exception | HTTP 404 | v0 reachable |
| Request cap/limits | bounded request and 16k-body checks | 16k Nginx cap, rate/connection controls, 35s proxy limits | bypass or timeout anomaly |
| Resource containment | opt-in `load_check.py` against test install | recorded status/latency/max RSS | ceilings approached or errors |

Before a remote test, export—not command-line pass—the token and public URL:
`FOUNDER_COCKPIT_G2_TOKEN` and `FOUNDER_COCKPIT_G2_PUBLIC_URL`. The verifier discards
response bodies and does not print credentials. `load_check.py` sends no traffic by
default; use `--execute --base-url <approved-test-url> --install-id <approved-id>` only
within the approved window. Its sole route is `/healthz`.

## 4. Physical app pairing (last gate)

The physical app pairing step is permitted **only after public auth health and live route
response have both been verified**: an authenticated public `/v1/brief` response must
be HTTP 200 and the intended live `/v1/` route must be confirmed through the approved
Nginx path. Confirm `/v0/` remains 404 first. Pair exactly one approved device, verify
claims/device identity and least privilege, then repeat the authenticated read-only
probe. Do not pair while auth, public routing, or containment is uncertain.

## 5. Rollback / containment

1. Stop the change at the first failed gate; preserve timestamps, status codes, and
   redacted logs. Never include a token or reset the server.
2. With explicit incident/change authority, remove the new route exposure first;
   return the Cockpit to its prior stopped/unexposed state through the approved
   operational procedure.
3. Revert only the reviewed configuration/unit/drop-in change. Do not roll back a
   database by guesswork: use the pre-verified backup/restore procedure and migration
   owner.
4. Re-run read-only preflight, confirm loopback/public containment, revoke the paired
   device credential if it was issued, and document the final state before retry.
