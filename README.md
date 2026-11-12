<p align="center">
  <img src="branding/nrt-icon.png" alt="nrt" width="128">
</p>

<p align="center"><em>not a real token</em></p>

**nrt** is a closed-loop virtual economy for registering and trading digital art.
Students upload original artwork, each image is fingerprinted with SHA-256 and becomes
a unique 1-of-1 asset, and assets are bought and sold for internal tokens that have
no real-world value.

The point of the project is the economy engine underneath: no double-spending,
no double-ownership, and a full, tamper-evident history of every token movement
and every change of ownership.

> Senior Project, Computer Science Department — Fall 2026.
> Advisor: Pr. Michael Lewis.

## How it works

```
React web app ──HTTPS/JSON──► FastAPI REST API
                                 ├─ Auth      (registration, email verification, MFA, roles)
                                 ├─ Wallet    (balances, transfers, issuance)
                                 ├─ Ledger    (double-entry records + hash chain)
                                 ├─ Assets    (upload, SHA-256 fingerprint, duplicates)
                                 ├─ Market    (listings, atomic purchase)
                                 └─ Admin     (economy monitoring)
                                        │
                                        ▼
                         PostgreSQL (ACID transactions, row-level locks)
```

- **Atomic purchase:** debit buyer, credit seller, transfer ownership and close the
  listing in one database transaction, with `SELECT … FOR UPDATE` row locks.
- **Double-entry ledger:** every transaction's entries sum to zero, so tokens only
  move; they enter circulation only through admin issuance.
- **Hash chain:** each ledger transaction stores the hash of the previous one, so any
  retroactive edit is detectable.

## Repository layout

```
backend/     FastAPI app (app/api, app/services, app/models) and tests
frontend/    React + Vite web app
branding/    Logo, colours and type
docker-compose.yml   Local PostgreSQL
```

## Getting started

Requirements: Python 3.12+, Node.js 20+, Docker Desktop.

```bash
# 1. Database
docker compose up -d

# 2. Backend  (http://localhost:8000/docs)
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env
python -m app.init_db
uvicorn app.main:app --reload

# 3. Frontend  (http://localhost:5173)
cd frontend
npm install
npm run dev
```

Run backend tests with `pytest` from `backend/`. Some ledger tests expect an empty
database, so once you have run the demo seed, point the tests at a separate one:

```bash
docker compose exec db psql -U provena -c "CREATE DATABASE provena_test;"   # once
DATABASE_URL=postgresql+psycopg://provena:provena@localhost:5432/provena_test pytest
```

### Demo data

```bash
cd backend
python -m app.seed
```

Creates demo users (all with password `nrt-demo-2026`), registers the sample artworks
in `frontend/public/art` as real fingerprinted assets, lists some for sale, adds
friendships and runs one purchase. Log in as `demo@university.edu`; without SMTP the
6-digit login code is printed in the backend log. `nrt_admin@university.edu` is an
administrator and can open the economy monitor from the settings menu.

### Web pages

| Path            | What it does                                                       |
|-----------------|--------------------------------------------------------------------|
| `/`             | Landing page (signed out)                                          |
| `/explore`      | Marketplace: search, filters (new, affordable, friends' picks), grid/list (UC-08) |
| `/asset/:id`    | Asset detail: buy with confirmation, list/reprice/remove, fingerprint, ownership history (UC-07, 09, 10, 12) |
| `/create`       | Upload: SHA-256 pre-check, duplicate warning, register (UC-06)     |
| `/friends`      | Friend requests and friends' collections                           |
| `/wallet`       | Balance, ledger history, token transfer with confirmation (UC-03, 04) |
| `/cart`         | Cart (browser-local); each item is bought in its own atomic purchase |
| `/me`, `/u/:nickname` | Collections (UC-11)                                          |
| `/admin`        | Economy monitor and token issuance, admins only (UC-05, 13)        |

Light/dark theme: the sun/moon button in the header, or Light / Dark / Auto in the
settings menu. The choice is saved in the browser.

The [authentication API walkthrough](backend/AUTH_API.md) describes registration,
email verification, MFA login, bearer tokens, role checks and local email setup.

## Team

| Member               | Fall 2026 focus                              |
|----------------------|----------------------------------------------|
| Yernazar Shukenov    | Ledger engine, asset & marketplace API       |
| Daulet Anarbekov     | Ledger engine, frontend                      |
| Batyrkhan Akiyanov   | Asset & marketplace API, frontend            |
| Islam Mukhambetkali  | Auth & identity                              |
| Ansar Mukhatayev     | Ledger engine, auth & identity               |
