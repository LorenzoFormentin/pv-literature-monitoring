# ADR 0005 – Demo authentication

- Status: accepted
- Date: 2026-12-03
- Ticket: T06

## Decisions

- **One shared passphrase** (`DEMO_PASSPHRASE`) for both roles; the operator picks `user` or `superadmin` from a
  dropdown when signing in. No accounts, no user table. The screen comes with T10.
- **Session:** HS256 JWT (PyJWT) in the `lm_session` cookie, `httpOnly`, `SameSite=Lax`, 8 hours. Not `Secure`:
  DEV is plain HTTP.
- **Endpoints:** `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`. Protect routes with `require_user` or
  `require_superadmin` from `app/auth.py`.
- **Closed by default:** an empty passphrase or a `JWT_SECRET` shorter than 32 characters answers 503.
- **Audit:** `session.signed_in` and `session.signed_out`, with the session id. A sign-in that cannot be recorded
  fails. Failed attempts are not recorded: no operator is identified.

## Limits

- Anyone with the passphrase can choose `superadmin`; the audit trail records the role, not the person (plan 12).
- No limit on attempts: acceptable while ports are bound to `127.0.0.1`.
- Signing out removes the cookie; a copied token stays valid until it expires.
