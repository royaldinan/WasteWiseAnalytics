"""
Jakarta open-data waste-volume adapter.

STATUS AS OF THIS WRITING — confirmed via an actual downloaded file, not
assumption:

The proposal (section 5.4) claimed "kecamatan-level waste production
records at monthly granularity, 2018 to present." A real file was
downloaded from the live portal
(https://satudata.jakarta.go.id/open-data/detail/data-volume-sampah-kota-administrasi-jakarta-barat)
and inspected directly. It does NOT match that description:

  - Granularity is CITY-level (Jakarta Barat as a whole), not
    per-kecamatan. The dataset's own "kecamatan" column is literally "-"
    (a placeholder dash) on every row — the portal does not break this
    particular dataset down by kecamatan despite the page title saying
    "Per Kecamatan".
  - Time coverage is 2012-2015 (4 annual rows), not "2018 to present."
  - Frequency is ANNUAL, not monthly — one row per year
    (produksi_per_hari_m3, terlayani_per_hari, tidak_terangkut_per_hari,
    periode_data=year).
  - Units are m3/day, not tonnes — this codebase's schema uses tonnes
    (WasteRecord.volume_tonnes), so a density conversion is needed
    (~0.30 tonnes/m3 for mixed municipal solid waste was used for
    calibration below; this is a documented assumption, not a value
    stated in the source file itself, and should be revisited if a more
    specific figure for Jakarta's waste composition is found).
  - Only Jakarta Barat has this dataset published. Jakarta Timur, Utara,
    Selatan, and Pusat were searched for (both by browsing the live
    portal directly and via independent web search) — no equivalent
    "Volume Sampah Kota Administrasi" dataset was found for any of the
    other four cities. This isn't a search failure: the same
    organizations publish dozens of *other* datasets on data.go.id (e.g.
    "Data Kepuasan Masyarakat...", "Data Capaian Penyelenggaraan
    Pemerintahan...") that are easy to find, so if a waste-volume dataset
    existed for those cities it would very likely have surfaced too.

WHY THIS IS NOT WIRED UP AS A LIVE INGESTION SOURCE:
Given the mismatch above, this file cannot serve as a per-kecamatan daily
WasteRecord source no matter how it's parsed — the input simply doesn't
contain that information (4 city-level annual numbers can't be
disaggregated into 44 kecamatan x ~365 days without fabricating data,
which would be less honest than not doing it). Instead, this one real
data point was used as an external calibration anchor for
synthetic_generator.py's baseline_tonnes values (see seed_data.py's
KECAMATAN baseline figures and the calibration note in
docs/DATA_INTEGRATION.md) — every kecamatan's baseline was scaled so the
5-kota totals sit at a defensible, population-proportional split of a
real, if dated and city-level, anchor figure, rather than being pure
guesswork. The cross-check against Databoks/SIPSN's independently
reported 2019-2022 city ranking (Jaktim > Jaksel > Jakbar > Jakut > Jakpus)
matched the calibrated ordering exactly, which is a reasonable secondary
signal that the population-proportional split is a sound approach even
without kecamatan-level ground truth.

If DLH can provide the actual per-kecamatan breakdown directly (internal
data, not necessarily on the public portal), that would be a strictly
better foundation than this calibration approach and should replace it.

This file is kept as a thin, honestly-labelled adapter rather than
deleted, so a future contributor who runs the deploy-time verification
checklist in docs/DATA_INTEGRATION.md and finds a genuinely richer
source (e.g. a direct DLH data-sharing arrangement) has a clear place to
wire it in. `fetch_kecamatan_monthly()` is intentionally left
unimplemented (raises IngestionError) rather than pointed at a CKAN API
that was confirmed not to exist on the current portal — the previous
version of this file assumed data.jakarta.go.id's classic CKAN
`/api/3/action/...` endpoints, but satudata.jakarta.go.id (the actual
current portal) is a client-rendered SPA with no such API; there's
nothing this adapter could correctly call without a different
integration approach being decided on first (see
docs/DATA_INTEGRATION.md).
"""
from __future__ import annotations

from app.ml.data.ingestion_base import IngestionAdapter, IngestionError


class JakartaOpenDataAdapter(IngestionAdapter):
    source_name = "jakarta_opendata"

    def health_check(self) -> bool:
        # No live API to probe — see module docstring. Always reports
        # unhealthy so /api/v1/system/data-sources accurately reflects
        # that this source has no working live path, rather than
        # reporting a false positive against a base_url that doesn't
        # serve a real API.
        return False

    def fetch_kecamatan_monthly(self, *args, **kwargs) -> list[dict]:
        raise IngestionError(
            self.source_name,
            "No live API integration exists for this source. The live portal "
            "(satudata.jakarta.go.id) is a client-rendered SPA with no public "
            "REST API; the one real dataset found (Jakarta Barat, "
            "2012-2015, city-level annual figures) was used to calibrate "
            "synthetic_generator.py's baseline values instead of being wired "
            "up as a live source, since its granularity doesn't match this "
            "system's per-kecamatan daily schema. See this file's module "
            "docstring and docs/DATA_INTEGRATION.md for the full explanation "
            "and what a genuine live integration would need.",
        )

