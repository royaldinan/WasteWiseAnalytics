# Deployment Guide — Free, Permanent VPS

This is the practical, step-by-step path from "code on disk" to "publicly
reachable URL that stays up" — for a hosting budget of exactly $0/month,
permanently (no trial clocks, no 30/90-day database expiry, no
sleep-on-idle).

## Why this path, not a managed PaaS

Render, Railway, and Fly.io were evaluated and ruled out for this specific
project:

| Platform | Why it doesn't fit |
|---|---|
| Render (free) | 512 MB RAM — Prophet + XGBoost + pandas + scikit-learn loaded together routinely exceed this, and Prophet's CmdStan compile step alone can spike past it. Free Postgres is deleted after 30 days + a 14-day grace period. Web services sleep after 15 min idle (unacceptable if a reviewer opens the link cold). |
| Railway (free) | $5 one-time credit, then $1/month credit. Not enough to keep a Postgres + backend + frontend stack running continuously — services pause once credit is exhausted, with no fixed schedule guaranteeing they're up when reviewed. |
| Fly.io | No permanent free tier since 2024. New accounts get a 2-hour-or-7-day trial, then a credit card is mandatory and every resource is billed (~$5-20/month realistic minimum for this stack). |

**A VPS with Always Free compute (Oracle Cloud Infrastructure's Always
Free tier is the current best option) plus the project's own
`docker-compose.yml`, exactly as it already exists in this repo, is the
closest match to "online permanently, no code changes required."** This
document assumes that path but the steps are generic to *any* VPS with
Docker installed — a paid $4-6/month VPS (DigitalOcean, Linode, Hetzner)
works identically if the free route hits a signup/capacity snag.

## Prerequisites

- A VPS with: Docker + Docker Compose installed, a public IPv4 address,
  ports 80 and 443 reachable from the internet, at least 2 GB RAM (4 GB+
  recommended headroom for Prophet's CmdStan compile the first time
  `pip install prophet` runs), Ubuntu 22.04/24.04 or similar.
- A domain name pointed at the VPS's IP (optional but recommended — see
  HTTPS section below; the app works over plain HTTP/IP without one).

### Getting the VPS: Oracle Cloud Always Free (permanent, $0/month)

1. Sign up at `https://www.oracle.com/cloud/free/`. A credit/debit card is
   required for identity verification (a temporary $1 hold, not a charge)
   — this is Oracle's process, not optional.
2. **Home Region matters and cannot be changed later** — pick a region
   with good Ampere A1 (ARM) capacity. Singapore is geographically closest
   to Jakarta and has historically had reasonable availability; if
   capacity is unavailable at signup, this is a known, common Oracle
   issue — retrying at a different time of day, or trying an adjacent
   region, are the standard workarounds (search "Oracle Always Free
   capacity unavailable" for current community workarounds if this
   happens, since availability fluctuates).
3. Create an instance: Compute → Instances → Create Instance.
   - Image: **Canonical Ubuntu 24.04 (aarch64 / ARM)** — the "aarch64"
     variant specifically, since Always Free compute is ARM-based.
   - Shape: change to **Ampere (ARM-based)** → `VM.Standard.A1.Flex` →
     allocate the full 4 OCPU / 24 GB RAM available under Always Free (or
     however much your account currently shows — Oracle's exact Always
     Free allocation has varied over time; use whatever the console
     currently offers).
   - Networking: create a new VCN + public subnet, ensure **"Assign a
     public IPv4 address"** is on.
   - SSH keys: generate or paste your own; **download the private key
     immediately** — it cannot be retrieved again later.
   - Boot volume: bump to the full free allowance (up to 200 GB) if
     offered.
4. Once running, open ports 80 and 443 in **both** places Oracle requires
   (this trips people up): the VCN's **Security List** (or a Network
   Security Group) *and* the instance's own OS-level firewall
   (`iptables`/`ufw` — Oracle's Ubuntu images ship with restrictive
   `iptables` rules by default, on top of the cloud-level security list).

### If Oracle signup/capacity is a blocker

Any VPS with Docker works with the exact same steps from here on. A
$4-6/month VPS (DigitalOcean, Linode, Hetzner, or a local Indonesian
provider) has no signup friction and is a reasonable fallback if the free
route stalls — the rest of this guide doesn't change either way, since it
targets "a Linux box with Docker and a public IP," not Oracle specifically.

## Step 1 — Get the code onto the VPS

```bash
ssh -i /path/to/your-key.pem ubuntu@<VPS_PUBLIC_IP>

sudo apt update && sudo apt install -y docker.io docker-compose-plugin git
sudo usermod -aG docker $USER
# log out and back in for the group change to take effect

git clone <your-repo-url> wastewise
cd wastewise
```

(If the project isn't in a git repo yet, `scp` the project folder to the
VPS instead: `scp -i your-key.pem -r ./WasteWise_Analytics ubuntu@<IP>:~/wastewise`.)

## Step 2 — Generate a real SECRET_KEY

`docker-compose.yml` ships with a clearly-labelled insecure default
(`CHANGE_ME_INSECURE_DEV_KEY_DO_NOT_USE_IN_PRODUCTION`) specifically so an
unset key is obvious rather than silently accepted. **This is not
optional for a real deployment** — anyone who reads the source (it's a
public default string) could forge valid JWTs against a deployment still
using it. Note that `app/main.py`'s startup check only *logs a warning*
for a default key in production — it does not refuse to start — so this
step is easy to accidentally skip and have the app come up anyway. Treat
it as a hard requirement, not a suggestion:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

Create a `.env` file in the project root (docker-compose reads this
automatically) with:

```bash
SECRET_KEY=<paste the generated value>
```

## Step 3 — Adjust CORS for your real domain/IP

`docker-compose.yml`'s backend service currently hardcodes:
```yaml
CORS_ORIGINS: '["http://localhost", "http://localhost:80"]'
```
This must include wherever the frontend will actually be served from, or
the browser will block API calls with a CORS error. Edit this line to
your VPS's IP or domain, e.g.:
```yaml
CORS_ORIGINS: '["http://<VPS_PUBLIC_IP>", "https://your-domain.com"]'
```

## Step 4 — Bring the stack up

```bash
docker compose up --build -d
```

This builds and starts `db` (Postgres), `backend` (FastAPI), and
`frontend` (nginx), in that dependency order, per the existing healthcheck
chain in `docker-compose.yml`. First build will take several minutes —
this is where `pip install -r requirements.txt` runs inside the backend
container, which is also where Prophet's CmdStan compile happens (see
below).

Watch the logs during first build specifically for the backend service:
```bash
docker compose logs -f backend
```

## Step 5 — Seed and train

```bash
docker compose exec backend python scripts/seed_db.py
docker compose exec backend python scripts/run_training.py
```

`seed_db.py` creates tables and seeds 6 municipalities + 44 kecamatan +
national events. `run_training.py` ingests data (synthetic, since
`USE_LIVE_DATA_SOURCES` defaults to `False`) and trains the first model —
**this is the step where Prophet actually fits**, see the section below
for what to expect.

## Step 6 — Create the first user

`POST /auth/users` is admin-only by design, so the first account can't go
through the API. Run this from inside the backend container:

```bash
docker compose exec backend python3 -c "
from app.db.session import SessionLocal
from app.db.models import User, UserRole
from app.core.security import hash_password

db = SessionLocal()
db.add(User(
    email='admin@dlh.jakarta.go.id',
    hashed_password=hash_password('<choose a real password>'),
    full_name='DLH Admin',
    role=UserRole.admin,
))
db.commit()
print('User created.')
"
```

## Step 7 — Verify

- `http://<VPS_PUBLIC_IP>/` should load the frontend.
- `http://<VPS_PUBLIC_IP>:8000/api/v1/health` should return JSON showing
  `live_data_sources_enabled: false` and `training_data_source:
  "synthetic"` — expected at this point, since live sources are still
  synthetic by default (see `docs/DATA_INTEGRATION.md`).
- `http://<VPS_PUBLIC_IP>:8000/docs` — interactive API docs (Swagger UI).
- Log in on the frontend with the account from Step 6.

## On Prophet and the RMSE figure — what to actually expect here

The build/validation environment this project was originally developed in
had no network path to CmdStan's GitHub release binaries, so the shipped
model was trained with Prophet's `.fit()` step stubbed, reproducing
**RMSE 0.155** instead of the proposal's validated **0.138**.

**A VPS with normal internet access does not have this restriction.**
`prophet==1.1.6` is a completely standard PyPI package; the code in
`train_prophet.py` calls `Prophet(...).fit(df[["ds", "y"]])` as an
ordinary, unmodified library call — there is no special-cased "stub mode"
in the training code that needs to be turned off. The 0.155 result came
purely from Prophet's fit failing (due to missing CmdStan) inside a
broad `except Exception` in `train_prophet_all_kecamatan()`, not from any
deliberate simplification of the model itself.

On first run, `cmdstanpy` (a `prophet` dependency) needs to download and
compile CmdStan — this happens automatically the first time
`Prophet().fit()` is called, and needs both internet access to
`github.com`'s release assets and a working C++ compiler:

```bash
# If the backend container doesn't already have build tools (the current
# Dockerfile includes gcc for psycopg2, which also covers this):
docker compose exec backend python3 -c "import cmdstanpy; cmdstanpy.install_cmdstan()"
```

This typically takes a few minutes on first run and only needs to happen
once (CmdStan is cached inside the container's filesystem for the
container's lifetime — note this means a full `docker compose down` +
volume prune, or a rebuild `FROM` scratch, will require re-downloading it;
a plain `docker compose restart` or `up -d` without rebuilding does not).

After this, re-run `python scripts/run_training.py` and check the new
`ForecastRun.rmse` — it should land much closer to the proposal's 0.138
than the shipped 0.155, since Prophet's actual holiday-effect and
seasonality signal is no longer flattened to zero. The exact figure will
vary slightly from 0.138 since it depends on the specific synthetic data
generated for this run (see `synthetic_generator.py`) — treat 0.138 as
the target range, not a number every run reproduces bit-for-bit.

If `install_cmdstan()` fails on your specific VPS (rare, but possible on
some minimal images missing a C++ toolchain), the fix is almost always:
```bash
docker compose exec backend apt-get update && apt-get install -y build-essential
```
then retry — `install_cmdstan()`'s own error message will usually name
the specific missing tool if this doesn't resolve it.

## HTTPS (recommended, not required to function)

The stack works over plain HTTP against the VPS's raw IP. For a real
submission or any use involving real credentials, HTTPS is worth the
extra ~15 minutes if a domain is available:

1. Point a domain's A record at the VPS's public IP.
2. Install Certbot: `sudo apt install -y certbot python3-certbot-nginx`.
3. Since nginx is running *inside* the frontend container rather than on
   the host, the simplest approach is a host-level nginx reverse proxy in
   front of the Docker stack (terminating TLS) rather than trying to
   inject Certbot into the existing container — install nginx on the VPS
   host itself, proxy `:80`/`:443` to the frontend container's exposed
   port, and let Certbot manage the host-level nginx config normally.
   This avoids modifying `frontend/nginx.conf` or `frontend/Dockerfile`
   at all.

## Operational notes specific to this project

- **Single backend worker by default** (see `backend/Dockerfile`'s
  comment) — the monthly retrain scheduler
  (`app/ml/training/scheduler.py`) runs in-process and would duplicate
  if run across multiple uvicorn workers in one container. If scaling is
  ever needed, scale via multiple *containers* behind a load balancer,
  not multiple workers in one container.
- **Redis is declared in config but not used anywhere in the codebase** —
  confirmed by reading `limiter.py` (rate limiting runs in-memory via
  `slowapi`) and `retrain.py` (retrain state is an in-memory placeholder,
  with its own comment noting a DB row or Redis key would be the real
  persistent-state mechanism if this is ever built out). `REDIS_URL` in
  `docker-compose.yml`/`config.py` is safe to ignore — no Redis container
  is needed for this stack to run correctly.
- **`db` in `docker-compose.yml` exposes port 5432 to the host** (not
  just to other containers) — fine for a personal VPS you SSH into, but
  if this is ever a concern, that port mapping can be removed since the
  `backend` service reaches Postgres over the internal Docker network via
  its `DATABASE_URL` regardless.
