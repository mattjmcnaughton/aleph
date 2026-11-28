# Request access

Status: Built
Updated: 2026-11-28

Aleph's sign-up is closed, following accanto's
[TDD 25](https://github.com/mattjmcnaughton/accanto/blob/main/docs/tdds/25-access-requests.md).
A signed-out visitor sees the same landing page at `/`, but its buttons became a
**Request access** form that asks for an email. Nothing about a request admits
anyone: the operator approves an email by adding it to `ALLOWED_EMAILS`.

## Rules

| Rule | Where it is enforced | Verified by |
| --- | --- | --- |
| A first sign-in creates an Account only when its verified email is in `ALLOWED_EMAILS` (`*` admits anyone) or an admin domain. | `authz.may_create_account`, called by `AuthService.sign_in` before provisioning | `tests/unit/test_authz.py`, `tests/integration/test_access_requests.py`, `test_auth_keycloak.py` |
| An existing Account is never checked, so everyone who signed up before keeps their access. | `AuthService.sign_in` checks only when no Account matches `(issuer, subject)` | `tests/integration/test_access_requests.py` |
| A refused web sign-in gets no Account and no session; the callback sends it to `/?access=not_approved`, the landing page saying so, with the form. | `routers/auth.auth_callback` | `tests/integration/test_access_requests.py` |
| A refused native bearer token is `403`. | `dependencies._resolve_bearer_user` | `tests/integration/test_access_requests.py` |
| An Access request is an email only, lowercased, stored once. | DTO normalizes; unique column; `ON CONFLICT DO NOTHING` | `tests/integration/test_access_requests.py` |
| The answer is `202 {"requested": true}` for a new, repeated or trapped request, so the form says nothing about who uses Aleph. A filled hidden `website` field is answered but not stored. | `routers/v1/access_requests.py` | `tests/integration/test_access_requests.py` |
| At most `ACCESS_REQUESTS_PER_HOUR` (default 100) new rows an hour, across everyone; past it, `429`. The count is read without a lock, so a burst can pass it by the number in flight. | `services/access_requests.py` | `tests/integration/test_access_requests.py` |
| The email is never logged or put on a span. | No log field or span attribute carries it | Code review |

## Approving someone

1. List the requests, oldest first, one JSON line each:

   ```sh
   flyctl ssh console -a aleph-prod-mattjmcnaughton -C "python -m aleph.jobs.access_requests"
   ```

2. Add the email to the `ALLOWED_EMAILS` secret (comma-separated; this replaces
   the whole value, so include the emails already there):

   ```sh
   flyctl secrets set -a aleph-prod-mattjmcnaughton ALLOWED_EMAILS='a@example.com,b@example.com'
   ```

   Setting a secret restarts the machines. Their next sign-in creates the
   Account. Aleph sends no email; tell them yourself.

Removing an email from `ALLOWED_EMAILS` does not remove an Account it already
created.

## Data

Migration `0035_access_requests` adds `access_requests` (`id`, `email` unique,
`created_at`, `updated_at`). Additive: the previous release never reads it. The
downgrade drops the requests.

## Left out

- Approving in the app and emailing anyone: like accanto, approval is the
  allowlist for now.
- Per-IP limits: the app trusts no forwarded address, so a global cap is the
  honest bound.
