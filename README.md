# WasteWise Analytics

AI-powered, web-based waste volume forecasting for **DLH DKI Jakarta**.
It predicts municipal solid waste (MSW) volumes across Jakarta's 44 kecamatan
on a 7 to 30 day rolling horizon, so fleet and workforce planning can happen
*ahead of* demand spikes instead of reacting to them.

Built for the **AI Open Innovation Challenge 2026** (Team WasteWise
Analytics: Ferdinand Manurung, Farrel Basayev Al-Ghiffari, Tyo Naufal
Asyarif, President University).

**Live demo:** https://wastewise.ferdinandmanurung.xyz

The demo is served from a local machine through a Cloudflare Tunnel (see
[Domain and public access](#domain-and-public-access)), so it is only online
while that machine is running. It uses synthetic data (see
[Honesty about data sources](#honesty-about-data-sources)).

## Architecture

![WasteWise Analytics architecture](docs/architecture.png)

*Vector version: [docs/architecture.svg](docs/architecture.svg)*

**Request path (top of the diagram).** A browser resolves
`wastewise.ferdinandmanurung.xyz` through Cloudflare DNS and connects over
HTTPS to Cloudflare's edge, which terminates TLS. The edge forwards the
request through a named tunnel to `cloudflared` on the host machine, which
passes it to the `frontend` container (nginx, port 80). nginx serves the
React build and proxies `/api/` to the `backend` container (FastAPI, port
8000), which talks to PostgreSQL and reads model files from `ml_artifacts/`.

**Training path (bottom of the diagram).** Training runs inside the backend
container, started by `scripts/run_training.py`, the admin retrain endpoint,
or the monthly scheduler (day 1, 02:00 Asia/Jakarta). Ingestion fills the
waste, weather and event tables, feature engineering builds the 23 base
features, Prophet adds a per-kecamatan holiday effect as feature 24, XGBoost
is cross-validated and fitted, and the registry saves the model files and
marks the new run as active. Forecast points are not stored at training
time; the inference engine computes them per request.

## What it does

- **Forecast**: district-level daily volume predictions on a 7/14/30-day
  horizon with 95% confidence intervals, from XGBoost with a Prophet
  holiday-effect feature (target RMSE <= 0.15, benchmark 0.147 per
  Prasetiyo et al. 2023).
- **Heatmap**: interactive Leaflet map of all 44 kecamatan, colour-graded by
  risk level.
- **Man-hour and fleet panel**: workforce hours and truck counts required
  per kecamatan per day (1.8 tonnes per worker-hour, DLH standard).
- **Event calendar**: national holidays, Idul Fitri, Car Free Day, concerts
  and other crowd events as an explicit, editable predictive feature, not
  just historical volume extrapolation.
- **Simulator**: planners enter a hypothetical or permitted crowd event
  (type, size, duration, location) and get waste, TPS and fleet estimates.
- **CSV export**: forecast data in a format DLH's existing scheduling
  workflows can consume.
- **Settings and data source status**: which data sources are live or
  synthetic, the active model version and RMSE, and an admin-triggered
  manual retrain.

**Backend** (`backend/`): FastAPI, SQLAlchemy and PostgreSQL, XGBoost and
Prophet, JWT auth (admin, planner, viewer roles), rate limiting, a monthly
retrain scheduler. 10 routers, 20 business endpoints.

**Frontend** (`frontend/`): React 19, TypeScript, Vite, Tailwind v4, React
Router, TanStack Query, Zustand, Leaflet, Recharts. 8 routes (login and 7
dashboard pages) behind a token-based auth guard.

## Quick start (Docker)

Requires Docker Desktop (or Docker Engine with the Compose plugin). On
Windows, start Docker Desktop first and wait until it says "Engine running".

```bash
# 1. Create the backend config and set a real SECRET_KEY
cp backend/.env.example backend/.env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste into SECRET_KEY=

# 2. Build and start db, backend and frontend
docker compose up --build -d

# 3. First boot has an empty database: seed it, train the first model, create an admin
docker compose exec backend python scripts/seed_db.py
docker compose exec backend python scripts/run_training.py
docker compose exec backend python scripts/create_admin.py
```

Then open http://localhost and log in with the admin account from step 3.
The API docs are at http://localhost:8000/docs.

Notes:

- `docker-compose.override.yml` is picked up automatically. It mounts
  `backend/ml_artifacts` into the backend container so trained model files
  survive container re-creation (see [Troubleshooting](#troubleshooting)).
- `backend/.env` is read when the container is created. After editing it,
  run `docker compose up -d --force-recreate backend`. A plain
  `docker compose restart` does **not** re-read it.
- `relation "forecast_runs" does not exist` in the db logs on the very first
  boot is expected: the tables are created by `seed_db.py`.

## Manual setup (development)

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # fill in SECRET_KEY at minimum
```

Set `DATABASE_URL` in `.env` to point at your PostgreSQL. The default in
`.env.example` uses the Docker hostname `db`; for a local database use
`localhost`:

```
DATABASE_URL=postgresql://wastewise:wastewise_dev@localhost:5432/wastewise
```

```bash
python scripts/seed_db.py         # tables, 6 municipalities, 44 kecamatan, national events
python scripts/run_training.py    # ingest data (synthetic by default) and train the first model
python scripts/create_admin.py    # first admin user
uvicorn app.main:app --reload --port 8000
```

Use Python 3.12. `numpy==1.26.4` is pinned and does not support 3.13+.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Opens on http://localhost:5173 with `/api` proxied to `localhost:8000` (see
`vite.config.ts`), so no separate CORS setup is needed for local dev.

### Creating the first user

`POST /api/v1/auth/users` is admin-only, so the first account is created
directly against the database:

```bash
docker compose exec backend python scripts/create_admin.py            # Docker
python scripts/create_admin.py --email admin@example.com --full-name "Admin"   # manual
```

The script asks for a password (minimum 8 characters) and refuses to
overwrite an existing email.

Roles: `admin` (full access, including retrain and user creation),
`planner` (manage events, run simulations, everything except retrain and
user admin), `viewer` (read-only).

## Domain and public access

The public address `wastewise.ferdinandmanurung.xyz` is a subdomain of
`ferdinandmanurung.xyz`.

| Piece | Where it lives |
|---|---|
| Domain registration | gen.xyz |
| DNS zone (free plan) | Cloudflare, nameservers set at the registrar |
| `wastewise` record | CNAME to `<tunnel-id>.cfargotunnel.com`, proxied, created by `cloudflared tunnel route dns` |
| TLS certificate | issued and renewed by Cloudflare |
| Tunnel | named tunnel `wastewise`, run by `cloudflared` on the host machine |

The tunnel only needs an **outbound** connection from the host, so no router
port forwarding or public IP is required. It forwards to `http://localhost:80`
(the nginx frontend), and nginx already proxies `/api/` to the backend, so
the browser only talks to one origin and no CORS change is needed.

### One-time setup

1. Add `ferdinandmanurung.xyz` to a Cloudflare account (free plan) and set
   the two Cloudflare nameservers at the registrar. Wait until the zone shows
   **Active** (minutes to about 24 hours).
2. Install the connector. On Windows: `winget install -e --id Cloudflare.cloudflared`.
3. Create and route the tunnel:

```bash
cloudflared tunnel login          # opens a browser, pick ferdinandmanurung.xyz
cloudflared tunnel create wastewise
cloudflared tunnel route dns wastewise wastewise.ferdinandmanurung.xyz
```

### Every time you want it online

```bash
docker compose up -d
cloudflared tunnel run --url http://localhost:80 wastewise
```

Keep the `cloudflared` window open. Stop it with `Ctrl+C`; stop the stack
with `docker compose down` (this keeps the database volume).

### Adding another project under the same domain

```bash
cloudflared tunnel route dns wastewise other.ferdinandmanurung.xyz
```

One domain can carry any number of subdomains, so `wastewise` is not tied to
this project's name in the registration.

### Temporary link without a domain

```bash
cloudflared tunnel --url http://localhost:80
```

This prints a random `https://<words>.trycloudflare.com` link. It needs no
account but changes every run and has no uptime guarantee.

### Limits of this setup

- The site is online only while the host machine, Docker and `cloudflared`
  are all running. It is a demo setup, not production hosting.
- Ports 8000 (API) and 5432 (PostgreSQL) are also published to the host by
  `docker-compose.yml`. Only port 80 is exposed through the tunnel, but on a
  shared network you should bind them to `127.0.0.1`.
- Anyone with the link can reach the login page. Use strong passwords and
  keep `SECRET_KEY` private.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `docker : The term 'docker' is not recognized` | Docker is not installed or the terminal predates the install. Install Docker Desktop and open a new terminal. |
| `failed to connect to the docker API ... docker_engine` | Docker Desktop is not running. Open it and wait for "Engine running". |
| Dashboard panel shows "Couldn't load this panel", backend log has `xgboost_model.json failed: No such file or directory` | The database says a model is active but its files are gone (the container was re-created without the `ml_artifacts` volume). Make sure `docker-compose.override.yml` exists, run `docker compose up -d`, then `docker compose exec backend python scripts/run_training.py`. |
| `relation "forecast_runs" does not exist` in db logs | The database has not been seeded yet. Run `scripts/seed_db.py`. |
| `docker compose ps` shows the frontend as `unhealthy` but the site loads | Likely the container healthcheck resolving `localhost` to IPv6 while nginx listens on IPv4 only. Changing the healthcheck URL in `frontend/Dockerfile` to `http://127.0.0.1:80/` should clear it. |
| Cloudflare zone stays `Pending` | Nameserver change has not propagated, or the nameservers at the registrar do not match the two shown in Cloudflare. |
| A `.env` change has no effect | Run `docker compose up -d --force-recreate backend`; `restart` does not re-read `env_file`. |
| `pip install prophet` fails (manual setup) | Prophet needs a working CmdStan toolchain and network access. See `backend/docs/DEPLOYMENT.md`. |

## Running the test suite

```bash
cd backend
python -m pytest tests/test_e2e_http.py -v
```

HTTP-level tests (FastAPI `TestClient`) across all 10 routers: auth, DB
queries, the ML inference path, and response serialization. They need a
running, seeded and trained database. `tests/test_bmkg_parser.py` covers the
BMKG alert parser using the fixtures in `tests/fixtures/`.

## A note on model quality

The proposal's headline figure, **RMSE 0.138**, was achieved with a real,
CmdStan-backed Prophet fit. The original validation environment had no
network path to CmdStan's release binaries, so the pipeline there was
validated with Prophet's `.fit()` step stubbed to a flat per-kecamatan
baseline (XGBoost trained for real). That configuration reproduced at
**RMSE 0.155**, slightly above the 0.15 target, because Prophet's
holiday-effect signal was flattened to zero.

The RMSE you get on your own instance depends on the data and the Prophet
setup, and it is shown on the Overview and Settings pages. Treat the figures
above as the proposal's and the validation run's, not a guarantee.
`backend/docs/DATA_INTEGRATION.md` documents this alongside the live-data
verification checklist.

## Honesty about data sources

This system ships with **synthetic training data by default**
(`USE_LIVE_DATA_SOURCES=False` in `app/core/config.py`). The live adapters
(BMKG and SIPSN) are written, but they were developed in an environment
with no network path to those hosts, so their assumed response schemas are
unverified against live traffic. Each adapter fails loudly (a clear
`IngestionError`, visible at `GET /api/v1/health/sources`) rather than
silently parsing a wrong schema into the forecast pipeline. The status of
every source, including data.jakarta.go.id, and the exact verification
checklist are in `backend/docs/DATA_INTEGRATION.md`.

`GET /api/v1/health` always reports `live_data_sources_enabled` and
`training_data_source` (`"synthetic"` or `"live"`), so this is never
ambiguous to a reviewer or operator.

## Security notes

- `backend/.env` is git-ignored. If a secret was ever committed, rotate it:
  removing a file from the repository does not remove it from history.
- Generate `SECRET_KEY` with
  `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Changing it
  invalidates existing login sessions.
- The database credentials in `docker-compose.yml` (`wastewise_dev`) are
  development defaults. Change them before any real deployment.
- Rate limits: 200 requests per minute by default, 60 per minute for the
  simulator.

## Project structure

```
backend/
  app/
    api/routes/       10 routers: auth, forecast, heatmap, manhour,
                      simulator, events, reference, export, health, retrain
    core/             config, security (JWT/bcrypt), rate limiter
    db/               SQLAlchemy models, session
    ml/
      data/           ingestion, synthetic generator, live adapters
      features/       feature engineering (lags, rolling stats, calendar, events, weather)
      training/       XGBoost, Prophet, pipeline, scheduler
      inference.py    serves predictions from the active model
      registry.py     model artifact versioning and activation
    schemas/          Pydantic API contracts (mirrored in frontend/src/types/api.ts)
  alembic/            database migrations
  ml_artifacts/       trained model files (git-ignored, bind-mounted in Docker)
  scripts/            seed_db.py, run_training.py, create_admin.py
  docs/               DATA_INTEGRATION.md, DEPLOYMENT.md
  tests/              end-to-end HTTP tests, BMKG parser tests, fixtures

frontend/
  src/
    api/              typed API client modules (one per router)
    components/       ui/ and layout/
    hooks/useApi.ts   React Query hooks, the main way pages fetch data
    pages/            Login, Overview, Heatmap, Forecast, ManHour, Events,
                      Simulator, Settings
    store/auth.ts     Zustand auth store
    types/api.ts      TypeScript types mirroring the backend schemas
  Dockerfile
  nginx.conf

docs/                 architecture diagram (PNG and SVG)
docker-compose.yml            db + backend + frontend
docker-compose.override.yml   mounts backend/ml_artifacts so models persist
```

## Tech stack

Backend: FastAPI, SQLAlchemy 2, PostgreSQL, XGBoost, Facebook Prophet,
scikit-learn, pandas, APScheduler, slowapi (rate limiting), python-jose and
passlib/bcrypt (auth).

Frontend: React 19, TypeScript, Vite, Tailwind CSS v4, React Router 7,
TanStack Query 5, Zustand, Leaflet and react-leaflet, Recharts, Axios.

Deployment: Docker Compose, nginx (static serving and API proxy),
PostgreSQL, Cloudflare DNS and Cloudflare Tunnel for public access.
Cloud-agnostic per proposal section 5.5, so the same containers can move to
AWS, GCP or on-prem DLH infrastructure. See `backend/docs/DEPLOYMENT.md`.

## References

Full citations are in the proposal PDF. Key ones:

- Prasetiyo, A., et al. (2023). *Prediksi Volume Sampah di Jawa Timur
  Menggunakan Gradient Boosting.* ResearchGate. (RMSE 0.147 benchmark)
- Chen, T., and Guestrin, C. (2016). *XGBoost: A Scalable Tree Boosting
  System.* KDD '16.
- Taylor, S. J., and Letham, B. (2018). *Forecasting at Scale.* The American
  Statistician, 72(1).
- SIPSN, Sistem Informasi Pengelolaan Sampah Nasional, KLHK.
  https://sipsn.kemenlh.go.id
- data.jakarta.go.id, DKI Jakarta open data portal.
- BMKG Open Data API. https://data.bmkg.go.id