# Data Integration Checklist

This document is the single source of truth for the gap between "what the
adapters in `app/ml/data/adapters/` assume about each government data
source" and "what has actually been confirmed against live traffic." It is
referenced from every adapter's docstring, from `ingestion_base.py`, and
from `GET /api/v1/health/sources` (see `app/api/routes/health.py`) so a
DLH technical reviewer can trace any "unreachable" or "schema mismatch"
error straight back to the specific manual step that resolves it.

## Why this document exists

The build sandbox this prototype was originally developed in had **no
network path** to `data.bmkg.go.id`/`api.bmkg.go.id`, `sipsn.kemenlh.go.id`,
or `data.jakarta.go.id`/`satudata.jakarta.go.id` — its egress allowlist
covered only package registries (PyPI, npm, GitHub for source, etc.), not
arbitrary government portals. A later pass had broader egress and used it
to fetch BMKG's real endpoints live (see Item #1) and to download and
inspect one real Jakarta open-data file (see Item #3) — SIPSN remains the
one source that has genuinely never been round-tripped against live
traffic in any pass so far (see Item #2), and even BMKG has a residual gap
(not every one of 44 kecamatan codes individually re-verified; see Item
#1's "residual gap" note).

Rather than ship adapters that silently assume a schema and might write
corrupted numbers into the forecast pipeline, every adapter in this system
is deliberately strict: if a live response doesn't match what was assumed
(or confirmed), it raises `IngestionError` with an actionable message
instead of guessing. `USE_LIVE_DATA_SOURCES` (see `app/core/config.py`)
defaults to `False` for exactly this reason — the system runs on
`synthetic_generator.py`'s statistically-shaped synthetic data (documented
in that module's own docstring) until a human runs the remaining items in
this checklist and deliberately flips the flag. BMKG's schema being
confirmed now does not by itself mean the flag is safe to flip — the
residual per-kecamatan gap above, SIPSN's still-unconfirmed status, and
the deploy-time-only checks (rate limiting under real concurrent traffic,
production credentials, etc.) are all still real, human decisions.

`GET /api/v1/health` exposes `live_data_sources_enabled` and
`GET /api/v1/health/sources` pings each adapter's `health_check()`
regardless of the flag, so "is this deployment on synthetic data" and "is
this specific adapter currently reachable" are always visible as two
separate, honest facts — never conflated.

---

## Item #1 — BMKG (weather)

**File:** `app/ml/data/adapters/bmkg_adapter.py`
**Config:** `BMKG_API_BASE_URL` (default `https://api.bmkg.go.id/publik`, forecast JSON), `BMKG_ALERT_BASE_URL` (default `https://www.bmkg.go.id`, nowcast CAP/XML alerts) — two separate base URLs because the two BMKG products live on different hosts (see below); there is no longer a `BMKG_STATION_JAKARTA` setting, since the real forecast API takes a per-kelurahan `adm4` query parameter, not a station code.

**UPDATE — this item was rewritten after a later pass fetched both
endpoints live and confirmed their real response shapes directly (not
from documentation alone). The version of this item you may be
remembering (guessed `data.bmkg.go.id` host, `BMKG_STATION_JAKARTA`
station-code config, `/prakiraan-cuaca/kota/{station}` path shape) was
this file's *previous* state, before that verification pass — it was
wrong on the host and the config shape, both corrected below.**

**Verified (via live fetch, not documentation alone):**
1. **Forecast (3-day, 3-hourly, JSON):**
   `GET https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode_wilayah}`
   — confirmed response shape:
   `{"lokasi": {...}, "data": [{"lokasi": {...}, "cuaca": [[...8 pts/day...], [...], [...]]}]}`.
   `cuaca` is always a list-of-lists (one inner list per forecast day) —
   never a flat list. Per-point fields confirmed present: `datetime`,
   `local_datetime`, `t` (temp °C), `tp` (rainfall mm), `hu` (humidity %),
   `weather_desc`, plus unused extras (`tcc`, `wd`, `ws`, `vs`,
   `analysis_date`, `image`).
2. **Nowcast severe-weather alerts (CAP 1.2, XML), on a *different* host:**
   `GET https://www.bmkg.go.id/alerts/nowcast/{id|en}` (RSS list of active
   alerts) and `GET https://www.bmkg.go.id/alerts/nowcast/{id|en}/{kode}_alert.xml`
   (CAP detail per alert). Confirmed via BMKG's own current documentation
   plus one real archived CAP XML file (id `CAH20250921004`) fetched and
   inspected directly — standard CAP 1.2 fields
   (identifier/sender/sent/status/msgType, then inside `<info>`:
   event/urgency/severity/certainty/effective/expires/senderName/
   headline/description/area). This is a 0-6h short-range warning product
   — a fundamentally different thing from the forecast feed above, kept
   as a separate `RawWeatherAlert` output (see `ingestion_base.py`) rather
   than folded into the forecast points.
3. **44-kecamatan → adm4 (kelurahan) code mapping:** the forecast endpoint
   only accepts kelurahan-level `adm4` codes (Kepmendagri No
   100.1.1-6117 Tahun 2022), not kecamatan-level `adm3`. `bmkg_adapter.py`'s
   `KECAMATAN_ADM4` maps each of the 44 kecamatan to a representative
   kelurahan's `adm4`, built from the `cahyadsn/wilayah` open dataset
   (itself sourced from the same Kepmendagri decree) — all 44 matched by
   exact name equality, zero ambiguous cases. One code (Kemayoran,
   `31.71.03.1001`) was independently confirmed via a live BMKG fetch
   matching BMKG's own documentation example exactly.

**Residual gap — genuinely still open, not resolved by the above:**
- Not every one of the 44 `adm4` codes was individually round-tripped
  against a live BMKG response in the session that did this verification
  (a fetch-tooling caching quirk kept returning an already-cached
  Kemayoran response for different query params) — so the mapping is
  verified at the *reference-data* level (correct per Kepmendagri's own
  codebook) but not 100% exhaustively verified at the
  *live-endpoint-accepts-it* level for all 44. `fetch_forecast_window()`
  fails loud per-kecamatan (not silently) if any single code turns out
  to be wrong, rather than dropping or fabricating a point — but a fresh
  deploy should still smoke-test all 44 once it has unrestricted egress.
- The `www.bmkg.go.id` host's own `robots.txt` disallows automated
  fetching, which blocked this system's own verification tooling from
  round-tripping the RSS *list* live (the schema above is confirmed from
  BMKG's current docs plus one real archived alert file instead, not
  guessed) — a fresh deploy with unrestricted egress should still
  smoke-test `fetch_active_alerts()` once, the same way Item #3's
  Jakarta-open-data verification respected that portal's own
  `robots.txt` rather than bypassing it.
- **This is still a forecast + nowcast-alert integration, not a
  historical archive.** Neither BMKG product here provides the
  2018–2025 historical daily backfill this system's training pipeline
  needs — that would require BMKG's separate "Data Online (Iklim)"
  portal (registered account + API key), a different integration
  entirely, out of scope for this adapter.

**Resolution steps before flipping `USE_LIVE_DATA_SOURCES`:**
- [ ] From an environment with real egress, spot-check a handful more of
      the 44 `adm4` codes directly against `fetch_forecast_window()` (not
      just Kemayoran) to close the residual gap above.
- [ ] Run `fetch_active_alerts()` once against live traffic to confirm the
      RSS-list round-trip works end-to-end (only the CAP detail shape was
      confirmed via an archived file, not a live RSS fetch, due to
      `robots.txt`).
- [ ] Decide how (or whether) to source the 2018–2025 historical daily
      weather backfill separately via Data Online (Iklim), since neither
      adapter method here covers it.
- [ ] Run `BMKGAdapter(...).health_check()` directly and confirm it
      returns `True` before relying on `fetch_forecast_window()` in
      production.

---

## Item #2 — SIPSN (national waste statistics)

**File:** `app/ml/data/adapters/sipsn_adapter.py`
**Config:** `SIPSN_BASE_URL` (default `https://sipsn.kemenlh.go.id`)

**Verified:** SIPSN is a real, public KLHK (Kementerian Lingkungan Hidup
dan Kehutanan) portal for national municipal-solid-waste statistics. The
proposal's own problem-statement evidence (section 1.3, "321 of 514
kabupaten/kota submitted data in 2022") is drawn from this exact source and
is accurate.

**Assumed / important caveat:** as researched for this proposal, SIPSN's
public interface presents as a **reporting dashboard with downloadable
summary tables** (annual/regional aggregates), not a documented, stable
REST/JSON API. `sipsn_adapter.py` is written defensively against this
reality — `fetch_regional_summary()` attempts a JSON fetch against a
guessed path and raises `IngestionError` immediately (rather than parsing
HTML as if it were data) if the response `content-type` comes back as HTML.

SIPSN's granularity is also **regional/annual**, not Jakarta-kecamatan/
daily — even once reachable, it is best used as a slow-moving calibration
signal (does the model's forecast total roughly track SIPSN's reported
provincial annual figure?) rather than a per-kecamatan daily training
feature.

**Resolution steps before flipping `USE_LIVE_DATA_SOURCES`:**
- [ ] From an environment with real egress, confirm whether
      `GET {SIPSN_BASE_URL}/` (or any documented path) ever returns JSON,
      or whether it is HTML-only. Treat this as the **lowest-priority**
      of the three integrations — confirm actual scope/need with DLH
      Jakarta directly before investing further engineering time here, as
      the module docstring notes.
- [ ] If HTML-only (the expected outcome), locate SIPSN's actual CSV/XLS
      export mechanism and replace `fetch_regional_summary()`'s JSON-fetch
      approach with a scheduled download-and-parse step instead of a REST
      call.
- [ ] If used only as a calibration signal, wire its output into a
      monitoring/alerting step (e.g. "forecast total vs SIPSN annual
      figure, per year") rather than the live training feature set.

---

## Item #3 — Jakarta waste-volume open data (primary historical MSW source)

**File:** `app/ml/data/adapters/jakarta_opendata_adapter.py`
**Config:** none — `JAKARTA_OPENDATA_BASE_URL` was removed from
`app/core/config.py` entirely once this adapter was dropped from
`GET /api/v1/health/sources`'s adapter list (see below); the class itself
is kept unimported/unused rather than deleted, per its own module
docstring's stated rationale (a future contributor with a genuinely
richer source has a clear, honestly-labelled place to wire it in).

**⚠️ FINAL STATUS (a real file was downloaded and inspected — this is
no longer speculative):** the proposal's characterisation of this source
("kecamatan-level waste production records at monthly granularity, 2018 to
present") does not match what the live portal actually publishes.

1. **The portal has moved.** The live open-data site is
   `https://satudata.jakarta.go.id/open-data`, not `data.jakarta.go.id`. It
   is a client-rendered SPA — `/api/3/action/...` CKAN endpoints do not
   exist on this host. There is no live REST API to integrate against.
2. **Only Jakarta Barat has this dataset published.** The equivalent
   "Volume Sampah Kota Administrasi" dataset was searched for — both by
   browsing the portal directly and via independent web search — for
   Jakarta Timur, Utara, Selatan, and Pusat. None were found. This is not
   a search failure: the same organizations publish dozens of *other*
   datasets for those four cities (attendance figures, government
   performance scores, etc.) that surface easily in search, so a
   waste-volume dataset would very likely have surfaced too if one
   existed. Treat this as "not currently published," not "impossible to
   find."
3. **The Jakarta Barat file itself doesn't match the proposal's
   description either**, once actually downloaded and opened:
   - **Granularity is city-level, not kecamatan-level** — the file's own
     `kecamatan` column is a literal `"-"` on every row.
   - **Time coverage is 2012-2015** (4 annual rows), not "2018 to
     present."
   - **Frequency is annual**, not monthly.
   - **Units are m3/day** (`produksi_per_hari_m3`,
     `terlayani_per_hari`, `tidak_terangkut_per_hari`), not tonnes.
   - Confirmed both via the file download itself and independently via
     the portal's own backend export API
     (`ws.jakarta.go.id/gateway/DataPortalSatuDataJakarta/...`) — the two
     matched exactly, so this is the complete published dataset, not a
     truncated or partial fetch.
4. **No usable public REST API exists for get this data live.**
   `katalog.satudata.go.id`'s CKAN API and `sipsn.menlhk.go.id` (a
   possible national-level alternative, city/regency-level annual
   figures for all of Indonesia) both disallow automated fetching via
   their own `robots.txt`, and this was respected rather than bypassed.
   The `ws.jakarta.go.id` gateway mentioned above is reachable, but
   returned the **same Jakarta Barat response regardless of what slug was
   requested** (including a deliberately-nonexistent test slug) when
   probed — almost certainly a caching layer rather than a genuine
   per-slug query, so it cannot be trusted to answer "does city X have
   this dataset" and was not relied on for that determination.

**What was actually done with this one real data point, given the above:**
Since 4 annual city-level numbers cannot be disaggregated into
44-kecamatan daily figures without fabricating data, this file was **not**
wired up as a live ingestion source. Instead it was used as an external
**calibration anchor** for `synthetic_generator.py`'s baseline values:

- The 2015 figure (7,200 m3/day) was converted to tonnes using an assumed
  0.30 tonnes/m3 mixed-MSW density (documented assumption, not a value
  from the source itself — see the adapter's module docstring), giving a
  ~2,160 tonnes/day anchor.
- Jakarta Barat's kecamatan baselines in `seed_data.py` were scaled to
  sum to this anchor.
- The other four cities were scaled by population ratio relative to
  Jakarta Barat (no equivalent real anchor exists for them).
- Sanity check: the resulting city ranking (Jaktim > Jaksel > Jakbar >
  Jakut > Jakpus) matches Databoks/SIPSN's independently-reported
  2019-2022 ranking exactly — a reasonable secondary signal that the
  population-proportional approach is sound.
- The real data's own 2012-2015 CAGR (1.59%/year) was checked against
  this generator's pre-existing trend assumption (1.5%/year) — close
  enough that the trend rate was kept as-is.

Full detail and the exact numbers are in `synthetic_generator.py`'s module
docstring and `jakarta_opendata_adapter.py`'s module docstring.
`ForecastRun.training_data_source` still correctly reports `"synthetic"`
for any model trained this way — the calibration improves how realistic
the synthetic baseline is, but it is still synthetic data, not live data,
and the system's own labelling reflects that honestly rather than
overstating what was achieved.

**If DLH can provide genuine per-kecamatan data directly** (an internal
data-sharing arrangement, rather than the public portal), that would be a
strictly better foundation than this calibration approach and should
replace it — see `jakarta_opendata_adapter.py`'s docstring for where to
wire it in.

---

## Flipping `USE_LIVE_DATA_SOURCES` to `True`

Once the items above are resolved for at least the sources you intend to
use in production:

1. Set `USE_LIVE_DATA_SOURCES=True` via environment variable (see
   `app/core/config.py` — never hardcode this in source).
2. Confirm `GET /api/v1/health/sources` shows `connected: true` for every
   source you intend to rely on, in the target deployment environment
   (not the build sandbox, which cannot reach any of these hosts).
3. Run `python scripts/run_training.py` once manually and inspect the
   resulting `ForecastRun.training_data_source` field (`"live"` vs
   `"synthetic"`) and the ingestion warnings logged during that run before
   trusting the scheduler to run it unattended monthly.
4. Note that `ingestion.py`'s `run_live_ingestion()` does **not**
   automatically fall back to the synthetic generator on a per-source
   failure — this is deliberate (see that function's own docstring): a
   silent fallback would let a broken live adapter masquerade as a
   working one, and could blend fake and real numbers into one training
   set without anyone noticing. A failed source is recorded in
   `IngestionResult.errors`/`.warnings` instead, and it's the caller's
   (scheduler/seed script's) job to decide whether to proceed with
   whichever sources succeeded or abort the run — see that function's
   docstring for the full reasoning. `jakarta_opendata_adapter.py` is
   **not** called by `run_live_ingestion()` at all anymore (see Item #3
   for why it was retired as a live-adapter target) — it won't appear in
   `IngestionResult.errors`/`.warnings` on any run, live or synthetic.
5. Each `WeatherRecord` row written in live mode also carries
   `weather_risk_flag` — `True` only for the specific date(s) BMKG's CAP
   nowcast feed had an active Extreme/Severe-severity, Jakarta-relevant
   alert covering (see `has_high_severity_jakarta_alert()` in
   `bmkg_adapter.py` and `_alert_covered_dates()` in `ingestion.py`), not
   blanket-applied to every row written in the same batch. It defaults to
   `False` for every synthetic-mode row and for any live row where the
   alert fetch itself failed (logged as a warning, not an error — a
   missing alert signal shouldn't be treated as equivalent to a missing
   forecast temp/rainfall reading).

## Current status summary

| Source | Adapter written | Schema verified against live traffic | Recommended priority |
|---|---|---|---|
| Jakarta waste volume (satudata.jakarta.go.id) | Yes, but deliberately raises `IngestionError` on every call — no live API exists for this source (confirmed, not assumed), so wiring one up would mean calling something that doesn't work. See Item #3 above. | **Fully verified** — one real file downloaded and inspected (Jakarta Barat, city-level, 2012-2015, annual, m3/day) and used to calibrate `synthetic_generator.py`'s baselines. The other four cities were confirmed **not published** (searched for directly, not just untried). | **Resolved as far as public data allows** — a genuinely better source would require DLH providing internal per-kecamatan data directly, not further searching this portal |
| BMKG | Yes | **Mostly verified** — both the forecast (`prakiraan-cuaca`) and nowcast-alert (`alerts/nowcast`) endpoints were fetched/inspected live and their real response shapes confirmed, replacing the earlier guessed `data.bmkg.go.id` host and station-code config. Residual gap: not every one of the 44 kecamatan `adm4` codes was individually re-verified live (one, Kemayoran, was), and the alert RSS *list* specifically was confirmed from BMKG's docs + one archived CAP file rather than a live round-trip (`www.bmkg.go.id`'s `robots.txt` blocks automated fetching of it). See Item #1. | High-ish (the two remaining resolution steps in Item #1 are spot-checks, not open-ended research — much closer to done than BMKG's earlier "no egress at all" state) |
| SIPSN | Yes | No — sandbox has no egress to this host, and `sipsn.menlhk.go.id`'s `robots.txt` disallows automated fetching (confirmed by attempting it, not assumed) | Low (calibration signal only; may hold city/regency-level annual figures for all 5 Jakarta cities per search snippets, but this was not confirmed by opening the actual data — a human browser session, same as the Jakarta Barat file, would be the way to check) |

The Jakarta waste-volume row is now based on an actual downloaded file and
confirmed search results, not just portal browsing — this is the one
source in this table where "resolved" is a reasonably strong claim rather
than "checked as far as the sandbox allows." BMKG has since moved from
"fully unverified" to "mostly verified" — both its real endpoints were
fetched live and their shapes confirmed directly — but is not yet at the
same "fully resolved" bar as the Jakarta waste-volume row, since a few
spot-checks (see Item #1) remain genuinely open rather than closed by
this pass. SIPSN's data likely exists (search result snippets showed real
per-city figures) but its actual content was never opened, since
automated fetching is disallowed there just as it is for the national
Satu Data catalog API — a human browser session would be the way to
verify it, the same approach that worked for the Jakarta Barat file.
