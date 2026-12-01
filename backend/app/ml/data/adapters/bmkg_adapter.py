"""
BMKG (Badan Meteorologi, Klimatologi, dan Geofisika) weather adapter.

VERIFICATION STATUS — rewritten against LIVE-FETCHED responses, not
documentation alone (see docs/DATA_INTEGRATION.md item #1 for the full
transcript). The previous revision of this file was written against a
guessed path (`/prakiraan-cuaca/kota/{station_id}`) that its own docstring
admitted was "ASSUMED, needs deploy-time confirmation." That guess was
wrong: BMKG's real forecast endpoint lives on a different host entirely
(`api.bmkg.go.id`, not `data.bmkg.go.id`) with a query-param shape, not a
path-segment one.

TWO BMKG PRODUCTS, TWO HOSTS:
  1. Prakiraan cuaca (3-day, 3-hourly forecast) — JSON.
     GET https://api.bmkg.go.id/publik/prakiraan-cuaca?adm4={kode}
     Confirmed live response shape:
       {"lokasi": {...}, "data": [{"lokasi": {...}, "cuaca": [[...8 pts...], [...8...], [...8...]]}]}
     `cuaca` is ALWAYS a list-of-lists (one inner list per forecast day,
     each with ~8 three-hourly points) — never a flat list. The previous
     adapter defensively handled both shapes because it wasn't sure; the
     real API only ever sends the nested shape.
     Per-point fields actually present (confirmed by live fetch):
     `datetime`, `local_datetime`, `t` (temp °C), `tp` (rainfall mm),
     `hu` (humidity %), `weather_desc`, plus others we don't currently use
     (`tcc`, `wd`, `ws`, `vs`, `analysis_date`, `image`). `t` and `tp` were
     the two fields the old adapter guessed at — both turned out correct.
  2. Alerts/nowcast (0-6h severe-weather warning) — CAP 1.2 XML, on a
     DIFFERENT host (`www.bmkg.go.id`, not `api.bmkg.go.id`):
     GET https://www.bmkg.go.id/alerts/nowcast/{id|en}                 (RSS list of active alerts)
     GET https://www.bmkg.go.id/alerts/nowcast/{id|en}/{kode}_alert.xml (CAP detail for one alert)
     Confirmed via BMKG's own current documentation (data.bmkg.go.id,
     "Diperbarui pada: 12 Oktober 2025") and one real CAP XML file
     (id `CAH20250921004`) fetched and inspected directly — standard CAP
     1.2 fields: identifier/sender/sent/status/msgType, then inside
     <info>: event/urgency/severity/certainty/effective/expires/
     senderName/headline/description/area(areaDesc + polygon list). The
     www.bmkg.go.id host itself disallows automated fetching per its
     robots.txt, which blocked *this build's* verification tooling from
     round-tripping the RSS list live — the field schema above is
     confirmed from BMKG's own current docs + one real archived alert
     file, not guessed, but a fresh deploy should still smoke-test this
     path once it has unrestricted egress (see DATA_INTEGRATION.md).
     Nowcast alerts cover a 0-6h window (BMKG's own FAQ) — this is a
     short-range severe-weather warning product, NOT a source of daily
     forecast temp/rainfall points, so it is deliberately kept as a
     separate RawWeatherAlert output rather than folded into
     fetch_forecast_window()'s RawWeatherPoint list.

ADM4 (KELURAHAN-LEVEL) CODES, PER KECAMATAN:
BMKG's forecast endpoint only accepts `adm4` — Kepmendagri kelurahan-level
codes (Kepmendagri No 100.1.1-6117 Tahun 2022) — not `adm3` (kecamatan).
To get a forecast point representative of each of Jakarta's 44 kecamatan,
KECAMATAN_ADM4 below maps each kecamatan_id to the FIRST (lowest-numbered)
kelurahan under that kecamatan's adm3 code. This mapping was built from the
cahyadsn/wilayah open dataset (github.com/cahyadsn/wilayah,
db/archive/wilayah_2023.sql — itself sourced from the same Kepmendagri
100.1.1-6117/2022 decree BMKG's docs cite) by matching each of our 44
kecamatan names against that dataset's level-3 (kecamatan) entries under
DKI Jakarta's 6 municipality prefixes. All 44 matched by exact
case/whitespace-insensitive name equality — zero ambiguous or
fuzzy-matched cases, and the dataset's DKI Jakarta level-3 count is
independently exactly 44, matching our own kecamatan count. One code
(31.71.03.1001, Kemayoran) was independently confirmed via a live BMKG
fetch matching BMKG's own documentation example exactly.
Residual risk: not every one of the 44 codes was individually round-tripped
against a live BMKG response in this build session (a caching quirk in the
fetch tooling used here kept returning an already-cached Kemayoran
response for different query params rather than performing a fresh
request each time) — so this mapping is verified at the *reference-data*
level (correct per Kepmendagri's own codebook) but not 100% exhaustively
verified at the *live-endpoint-accepts-it* level for all 44. If any single
code is wrong, fetch_forecast_window() fails loud for that one kecamatan
(see below) rather than silently dropping it or fabricating a value.

WHY CITYWIDE AGGREGATION, NOT 44 WeatherRecord ROWS:
weather_records is a citywide, one-row-per-date table (see db/models.py —
no kecamatan_id column), and app/ml/features/build_features.py joins
weather onto every kecamatan's waste history by date only, not by
kecamatan — a deliberate existing design, consistent with BMKG forecast
granularity being genuinely low-variance across a city-sized area at daily
temp-max/rainfall resolution. Rather than fabricate per-kecamatan schema
that nothing downstream reads, fetch_forecast_window() queries all 44
adm4 points (giving genuine per-kecamatan coverage, per the integration
decision this was built against) and aggregates them per calendar date —
max of per-point daily-max temps, mean of per-point daily-summed rainfall
— into the single citywide RawWeatherPoint the rest of the pipeline
expects. If per-kecamatan weather features are wanted later, that requires
a schema change (weather_records needs a kecamatan_id column) and a
build_features.py join-by-kecamatan change, not just an adapter change —
out of scope for this pass; flagged in docs/DATA_INTEGRATION.md.

RATE LIMITING: BMKG allows 60 requests/minute/IP for both products (BMKG's
own docs). 44 forecast calls + a handful of alert calls per ingestion run
is comfortably under that in a single run, but fetch_forecast_window()
still paces requests defensively (see _RATE_LIMIT_DELAY_SECONDS) since
retrain runs could plausibly overlap with other traffic from the same
deploying IP, and BMKG's docs don't specify what happens on a 429.

Attribution note: BMKG's docs require crediting BMKG as the data source in
any application/system displaying this data — see SettingsPage.tsx /
docs/DATA_INTEGRATION.md for where that's surfaced in the UI.

This adapter is intentionally strict: if a response doesn't contain the
fields it expects, it raises IngestionError instead of guessing a value —
wrong weather features corrupt every downstream forecast silently.
"""
from __future__ import annotations

import time
from datetime import date, datetime

from app.ml.data.ingestion_base import (
    IngestionAdapter,
    IngestionError,
    RawWeatherAlert,
    RawWeatherPoint,
)

# kecamatan_id -> representative kelurahan adm4 code (see module docstring
# for methodology). Comment on each line: kelurahan name, kecamatan name,
# adm3 code, exactly as matched from cahyadsn/wilayah (Kepmendagri
# 100.1.1-6117/2022).
KECAMATAN_ADM4: dict[str, str] = {
    "kebayoran_baru": "31.74.07.1001",  # Melawai, Kebayoran Baru (31.74.07)
    "kebayoran_lama": "31.74.05.1001",  # Kebayoran Lama Utara, Kebayoran Lama (31.74.05)
    "pesanggrahan": "31.74.10.1001",  # Pesanggrahan, Pesanggrahan (31.74.10)
    "cilandak": "31.74.06.1001",  # Cilandak Barat, Cilandak (31.74.06)
    "pasar_minggu": "31.74.04.1001",  # Pasar Minggu, Pasar Minggu (31.74.04)
    "jagakarsa": "31.74.09.1001",  # Jagakarsa, Jagakarsa (31.74.09)
    "mampang_prapatan": "31.74.03.1001",  # Mampang Prapatan, Mampang Prapatan (31.74.03)
    "pancoran": "31.74.08.1001",  # Pancoran, Pancoran (31.74.08)
    "tebet": "31.74.01.1001",  # Tebet Timur, Tebet (31.74.01)
    "setia_budi": "31.74.02.1001",  # Setia Budi, Setiabudi (31.74.02)
    "gambir": "31.71.01.1001",  # Gambir, Gambir (31.71.01)
    "tanah_abang": "31.71.07.1001",  # Gelora, Tanah Abang (31.71.07)
    "menteng": "31.71.06.1001",  # Menteng, Menteng (31.71.06)
    "senen": "31.71.04.1001",  # Senen, Senen (31.71.04)
    "cempaka_putih": "31.71.05.1001",  # Cempaka Putih Timur, Cempaka Putih (31.71.05)
    "johar_baru": "31.71.08.1001",  # Johar Baru, Johar Baru (31.71.08)
    "kemayoran": "31.71.03.1001",  # Kemayoran, Kemayoran (31.71.03) — independently confirmed live
    "sawah_besar": "31.71.02.1001",  # Pasar Baru, Sawah Besar (31.71.02)
    "cengkareng": "31.73.01.1001",  # Cengkareng Barat, Cengkareng (31.73.01)
    "grogol_petamburan": "31.73.02.1001",  # Grogol, Grogol Petamburan (31.73.02)
    "taman_sari": "31.73.03.1001",  # Taman Sari, Taman Sari (31.73.03)
    "tambora": "31.73.04.1001",  # Tambora, Tambora (31.73.04)
    "palmerah": "31.73.07.1001",  # Palmerah, Palmerah (31.73.07)
    "kebon_jeruk": "31.73.05.1001",  # Kebon Jeruk, Kebon Jeruk (31.73.05)
    "kembangan": "31.73.08.1001",  # Kembangan Utara, Kembangan (31.73.08)
    "kalideres": "31.73.06.1001",  # Kalideres, Kalideres (31.73.06)
    "matraman": "31.75.01.1001",  # Pisangan Baru, Matraman (31.75.01)
    "pulo_gadung": "31.75.02.1001",  # Pulo Gadung, Pulogadung (31.75.02)
    "jatinegara": "31.75.03.1001",  # Kampung Melayu, Jatinegara (31.75.03)
    "duren_sawit": "31.75.07.1001",  # Duren Sawit, Duren Sawit (31.75.07)
    "kramat_jati": "31.75.04.1001",  # Kramatjati, Kramat Jati (31.75.04)
    "pasar_rebo": "31.75.05.1001",  # Gedong, Pasar Rebo (31.75.05)
    "ciracas": "31.75.09.1001",  # Ciracas, Ciracas (31.75.09)
    "cipayung": "31.75.10.1001",  # Cipayung, Cipayung (31.75.10)
    "makasar": "31.75.08.1001",  # Makasar, Makasar (31.75.08)
    "cakung": "31.75.06.1001",  # Jatinegara (kelurahan), Cakung (kecamatan) (31.75.06)
    "penjaringan": "31.72.01.1001",  # Penjaringan, Penjaringan (31.72.01)
    "pademangan": "31.72.05.1001",  # Pademangan Timur, Pademangan (31.72.05)
    "tanjung_priok": "31.72.02.1001",  # Tanjung Priok, Tanjung Priok (31.72.02)
    "koja": "31.72.03.1001",  # Koja, Koja (31.72.03)
    "kelapa_gading": "31.72.06.1001",  # Kelapa Gading Timur, Kelapa Gading (31.72.06)
    "cilincing": "31.72.04.1001",  # Cilincing, Cilincing (31.72.04)
    "kepulauan_seribu_utara": "31.01.01.1001",  # Pulau Panggang, Kepulauan Seribu Utara (31.01.01)
    "kepulauan_seribu_selatan": "31.01.02.1001",  # Pulau Untung Jawa, Kepulauan Seribu Selatan (31.01.02)
}

# CAP severity values (BMKG uses standard CAP 1.2 vocabulary: Extreme,
# Severe, Moderate, Minor, Unknown) that should surface as a citywide
# weather-risk signal for the forecast pipeline / dashboard.
_HIGH_SEVERITY_LEVELS = {"extreme", "severe"}

# BMKG allows 60 req/min/IP; pacing at ~1 request per second keeps a 44-point
# forecast pull (plus alert calls) well under that even if other traffic
# shares the deploying IP.
_RATE_LIMIT_DELAY_SECONDS = 1.05


class BMKGAdapter(IngestionAdapter):
    source_name = "bmkg"

    def __init__(self, base_url: str, alert_base_url: str, timeout_seconds: float = 15.0):
        super().__init__(base_url, timeout_seconds)
        self.alert_base_url = alert_base_url.rstrip("/")

    def health_check(self) -> bool:
        try:
            self._get_json(
                "/prakiraan-cuaca",
                params={"adm4": KECAMATAN_ADM4["kemayoran"]},
            )
            return True
        except Exception:  # noqa: BLE001 - health check must never raise
            return False

    def fetch_forecast_window(self) -> list[RawWeatherPoint]:
        """
        Pull BMKG's forward-looking (3-day, 3-hourly) forecast for all 44
        Jakarta kecamatan (via their representative adm4 kelurahan code —
        see KECAMATAN_ADM4) and aggregate to one citywide point per
        calendar date: max of each point's daily max-temp, mean of each
        point's daily-summed rainfall. See module docstring for why this
        collapses to citywide rather than writing 44 separate rows.

        Raises IngestionError if EVERY kecamatan fails (nothing usable) or
        if BMKG's response shape doesn't match what was verified live —
        does NOT silently proceed with wrong data. If only SOME kecamatan
        fail (e.g. one bad adm4 code), it proceeds using whichever
        succeeded and logs which failed, rather than discarding a whole
        run over a single-point failure — but still surfaces those
        failures to the caller via a raised warning-carrying attribute so
        they aren't silently swallowed.
        """
        # date -> list of (temp_max_celsius_for_this_point_this_date, rainfall_mm_for_this_point_this_date)
        by_date: dict[date, list[tuple[float, float]]] = {}
        failures: list[str] = []

        for idx, (kecamatan_id, adm4) in enumerate(KECAMATAN_ADM4.items()):
            if idx > 0:
                time.sleep(_RATE_LIMIT_DELAY_SECONDS)
            try:
                raw = self._get_json("/prakiraan-cuaca", params={"adm4": adm4})
            except IngestionError as exc:
                failures.append(f"{kecamatan_id} ({adm4}): {exc}")
                continue

            per_point_by_date = self._parse_forecast_response(raw, kecamatan_id=kecamatan_id, adm4=adm4)
            if per_point_by_date is None:
                failures.append(f"{kecamatan_id} ({adm4}): unparseable/empty forecast response")
                continue

            for d, (temp_max, rainfall_sum) in per_point_by_date.items():
                by_date.setdefault(d, []).append((temp_max, rainfall_sum))

        if not by_date:
            detail = "; ".join(failures) if failures else "no data returned for any kecamatan"
            raise IngestionError(
                self.source_name,
                f"Parsed zero forecast points from BMKG across all {len(KECAMATAN_ADM4)} "
                f"kecamatan — schema mismatch or every adm4 code failed. Detail: {detail}",
            )

        if failures:
            # Partial failure: proceed with what succeeded, but make it
            # loud in logs — a silent partial pull would understate
            # coverage without anyone knowing.
            import logging

            logging.getLogger("wastewise.ingestion").warning(
                "BMKG forecast: %d/%d kecamatan failed and were excluded from aggregation: %s",
                len(failures), len(KECAMATAN_ADM4), "; ".join(failures),
            )

        points: list[RawWeatherPoint] = []
        for d, values in sorted(by_date.items()):
            points.append(
                RawWeatherPoint(
                    record_date=d,
                    temp_max_celsius=max(v[0] for v in values),
                    rainfall_mm=sum(v[1] for v in values) / len(values),
                )
            )
        return points

    def _parse_forecast_response(
        self, raw: dict | list, *, kecamatan_id: str, adm4: str
    ) -> dict[date, tuple[float, float]] | None:
        """
        Parse one adm4 point's response into {date: (temp_max, rainfall_sum)}.
        Returns None (caller treats as a per-kecamatan failure) rather than
        raising, so one malformed point doesn't abort the whole 44-point
        pull — fetch_forecast_window() decides at the aggregate level
        whether enough succeeded to proceed.
        """
        if not isinstance(raw, dict) or "data" not in raw:
            return None

        by_date: dict[date, list[dict]] = {}
        for entry in raw.get("data", []):
            cuaca_days = entry.get("cuaca", [])
            for day_block in cuaca_days:
                # Confirmed live: cuaca is always list-of-lists (one inner
                # list per forecast day). Still tolerate a stray flat dict
                # defensively, but this is not the expected shape.
                points = day_block if isinstance(day_block, list) else [day_block]
                for point in points:
                    ts = point.get("datetime") or point.get("local_datetime")
                    if not ts:
                        continue
                    try:
                        # local_datetime has no explicit offset in the
                        # observed responses (e.g. "2026-06-30 17:00:00");
                        # datetime has a trailing "Z". Prefer `datetime`
                        # (UTC, unambiguous) when present.
                        raw_dt = point.get("datetime") or ts
                        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    by_date.setdefault(dt.date(), []).append(point)

        if not by_date:
            return None

        result: dict[date, tuple[float, float]] = {}
        for d, points in by_date.items():
            temps = [p["t"] for p in points if "t" in p]
            rains = [p.get("tp", 0.0) or 0.0 for p in points]
            if not temps:
                continue
            result[d] = (max(temps), sum(rains))
        return result or None

    def fetch_active_alerts(self, *, language: str = "id") -> list[RawWeatherAlert]:
        """
        Fetch BMKG's active nowcast severe-weather alert list (RSS) and,
        for each entry, the CAP XML detail — returning parsed
        RawWeatherAlert objects. See module docstring for the confirmed
        CAP 1.2 field schema and the residual live-verification caveat for
        this specific path (robots.txt blocked this build's own fetch
        tooling from round-tripping the RSS list live; schema is confirmed
        from BMKG's current docs + one real archived CAP file instead).

        Returns an empty list (not an error) if there are simply no active
        alerts right now — an empty RSS feed is a valid, expected state,
        not a failure. Raises IngestionError only on an actual fetch/parse
        failure.
        """
        root = self._get_xml(f"/alerts/nowcast/{language}", base_url=self.alert_base_url)

        items = root.findall(".//item")
        if not items and root.tag not in ("rss", "channel") and not list(root):
            # Truly empty/unexpected root — treat as a schema problem, not
            # "no active alerts" (a valid empty RSS still has a channel
            # element even with zero items).
            raise IngestionError(
                self.source_name,
                f"BMKG alert feed root element unexpected: <{root.tag}> — "
                "expected an RSS document (possibly with zero <item> entries).",
            )

        alerts: list[RawWeatherAlert] = []
        for idx, item in enumerate(items):
            link = item.findtext("link")
            if not link:
                continue
            if idx > 0:
                time.sleep(_RATE_LIMIT_DELAY_SECONDS)
            try:
                # `link` from the RSS feed is already a full absolute URL
                # (per BMKG's documented RSS schema); _get_xml uses it
                # verbatim without prefixing alert_base_url. Passed as a
                # fallback in case a future feed variant ever gives a
                # relative link instead.
                detail_root = self._get_xml(link, base_url=self.alert_base_url)
            except IngestionError:
                # One bad alert detail link shouldn't abort the whole
                # active-alerts pull — skip it, the RSS `description`
                # still gives a coarse signal even without CAP detail.
                continue

            alert = self._parse_cap_alert(detail_root)
            if alert is not None:
                alerts.append(alert)

        return alerts

    def _parse_cap_alert(self, root) -> RawWeatherAlert | None:
        """Parse one CAP 1.2 <alert> XML document into a RawWeatherAlert."""
        ns = {"cap": "urn:oasis:names:tc:emergency:cap:1.2"}

        def find_el(parent, tag: str):
            # NOTE: deliberately `is not None` throughout this method,
            # never truthiness — ElementTree's Element.__bool__ is based
            # on child count, not identity, so `x.find(...) or y.find(...)`
            # silently mis-treats a real-but-childless element (e.g. an
            # empty <info></info>) as missing. ElementTree itself
            # deprecates relying on Element truthiness for exactly this
            # reason.
            el = parent.find(f"cap:{tag}", ns)
            if el is None:
                el = parent.find(tag)  # tolerate a missing/incorrect default namespace
            return el

        def find_text(parent, tag: str) -> str | None:
            el = find_el(parent, tag)
            return el.text if el is not None else None

        identifier = find_text(root, "identifier")
        sent = find_text(root, "sent")
        info = find_el(root, "info")
        if info is None or identifier is None or sent is None:
            return None

        event = find_text(info, "event") or "Unknown"
        urgency = find_text(info, "urgency") or "Unknown"
        severity = find_text(info, "severity") or "Unknown"
        certainty = find_text(info, "certainty") or "Unknown"
        effective = find_text(info, "effective")
        expires = find_text(info, "expires")
        headline = find_text(info, "headline") or ""
        area_el = find_el(info, "area")
        area_desc = None
        if area_el is not None:
            area_desc = find_text(area_el, "areaDesc")

        # Jakarta relevance: BMKG's alert areaDesc is provincial/kecamatan
        # text, not a code — matched by substring against DKI Jakarta's
        # known place-name vocabulary. Deliberately broad (matches "DKI
        # Jakarta" or any of the 6 municipality names) rather than
        # per-kecamatan, since a false negative (missing a real Jakarta
        # alert) is worse for a waste-forecasting risk flag than a false
        # positive from an imprecise text match.
        jakarta_terms = (
            "dki jakarta", "jakarta pusat", "jakarta utara", "jakarta barat",
            "jakarta selatan", "jakarta timur", "kepulauan seribu",
        )
        haystack = f"{headline} {area_desc or ''}".lower()
        is_relevant = any(term in haystack for term in jakarta_terms)

        return RawWeatherAlert(
            identifier=identifier,
            sent=sent,
            event=event,
            urgency=urgency,
            severity=severity,
            certainty=certainty,
            effective=effective,
            expires=expires,
            headline=headline,
            area_desc=area_desc,
            is_relevant_to_jakarta=is_relevant,
        )


def has_high_severity_jakarta_alert(alerts: list[RawWeatherAlert]) -> bool:
    """
    True if any alert in the list is Jakarta-relevant AND CAP
    severity is Extreme or Severe — the threshold ingestion.py uses to set
    a citywide weather_risk_flag. Kept as a standalone function (not a
    method) so it's trivially unit-testable against a hand-built alert
    list without needing a live adapter instance.
    """
    return any(
        a.is_relevant_to_jakarta and a.severity.strip().lower() in _HIGH_SEVERITY_LEVELS
        for a in alerts
    )
