# Authentication API walkthrough

Run `uvicorn app.main:app --reload` from `backend/`. Open
<http://localhost:8000/docs> to try the routes. The Vite development server already
proxies `/api` to FastAPI, so frontend requests can use relative URLs.

## HTTP contract

All request bodies are JSON. Codes must be six-character strings, including any
leading zeros. Registration accepts email, nickname and password; login uses email
and password. The configured institutional domain defaults to `university.edu`.

| Method and path | Request | Success |
| --- | --- | --- |
| `POST /api/auth/register` | `{"email":"student@university.edu","nickname":"student","password":"correct horse"}` | 201: `{"next_step":"verify_email","message":"Verification code sent"}` |
| `POST /api/auth/verify` | `{"email":"student@university.edu","code":"123456"}` | 200: user profile with `id`, `email`, `nickname`, `role`, `status` |
| `POST /api/auth/login` | `{"email":"student@university.edu","password":"correct horse"}` | 200: `{"next_step":"mfa","message":"Login code sent"}` |
| `POST /api/auth/mfa` | `{"email":"student@university.edu","code":"654321"}` | 200: `{"access_token":"...","token_type":"bearer","expires_in":3600}` (expiry is configurable) |
| `GET /api/auth/me` | Header: `Authorization: Bearer <access_token>` | 200: current user profile |

The example codes above are placeholders. Use the actual code sent by the backend.
Email verification activates the account and creates its funded wallet, but does
not log the user in. Login alone also does not issue a token: completing MFA is
required. After MFA, send the token in the Authorization header on protected requests.

Errors use `{"detail":"message"}`, except request validation errors, whose
`detail` is FastAPI's array of field errors:

- **400:** registration rejected (including duplicate active account), or invalid email verification code.
- **401:** incorrect password/MFA code, expired or invalid bearer token, missing token, or inactive account.
- **403:** authenticated user lacks the route's required role.
- **422:** missing/invalid request fields or unexpected fields such as `role`.
- **503:** configured SMTP delivery failed; retry registration or login to request a fresh code.

## How the code connects

1. `app/api/auth_schemas.py` defines input and output fields. The browser cannot
   choose a role, and responses never include password hashes or verification codes.
2. `app/api/auth.py` receives HTTP requests, obtains a database session through
   `get_db`, calls the service, and translates service errors into HTTP responses.
3. `app/services/auth_service.py` owns registration, password hashing, code
   validation, wallet activation and JWT creation. Account activation remains one
   transaction. New codes invalidate older codes of the same purpose; codes expire
   and are single use. Email-verification codes cannot be used as login MFA codes.
4. `app/api/dependencies.py` extracts a bearer token, validates its signature and
   expiry, and loads an active user from PostgreSQL. Role guards use the current
   database role, so demotion takes effect on the next request even for an old token.
5. `app/api/admin.py` attaches the administrator guard to all its routes. Missing
   authentication returns 401; regular users and moderators receive 403. Admins
   currently reach the existing 501 placeholders: issuance and monitoring API
   implementation are separate work. The reusable moderator guard permits admins
   and moderators when moderation routes are added.

FR-005 is the password step; FR-006 requires MFA before token issuance; FR-007
rejects invalid factors; FR-008 uses stored roles and reusable role guards; FR-009
blocks regular users at the admin HTTP boundary.

## Development email and SMTP

Without `SMTP_HOST`, codes are printed in the backend terminal with the label
`LOCAL DEVELOPMENT ONLY`. This supports local frontend integration but does not
prove ownership of a real email inbox. Do not use that mode for deployed accounts.

For real delivery, set `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_FROM`, and, when
required, `SMTP_USERNAME` and `SMTP_PASSWORD` in the ignored `backend/.env`.
`SMTP_STARTTLS` defaults to true with certificate validation; disable it only for a
local development mail catcher. This implementation supports SMTP with STARTTLS,
not implicit TLS on port 465. SMTP delivery tests use mocks; a real mail server
must be configured and checked separately. Restart the backend after changing settings.

Keep `JWT_SECRET` private and use a long random value instead of `change-me` before
sharing a running server. Tokens expire after `ACCESS_TOKEN_TTL_MINUTES` (default
60). For now, logout means discarding the token in the frontend; there is no
refresh-token or server-side logout endpoint. Rate limiting and MFA attempt limits
remain follow-up work before public deployment.

## Verification

Run `python -m pytest -q -ra` from `backend/` with local PostgreSQL running. Database
tests use outer transactions and roll back test data. The API tests exercise the
full registration-to-MFA flow, one-time activation, invalid and expired factors,
token validation, current-user lookup and administrative permission checks.

There are no new database columns and no migration is required for these changes.
