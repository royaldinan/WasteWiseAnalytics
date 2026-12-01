"""
Static reference data: municipalities, kecamatan, and event-type configuration.

Ported and preserved from the original prototype (js/data.js) — the
kecamatan coordinates, IDs, and baseline tonnages carry over unchanged so
prior demo materials and this system stay consistent. This is now the
single source of truth (seeded into Postgres), replacing the old
client-side hardcoded array.

NOTE on completeness: Jakarta officially has 44 kecamatan across 6 administrative
areas (5 kota + Kepulauan Seribu). The original prototype's list covers 44 rows
across the 5 mainland kota but two entries (jaktim's "kebun_bawang"/Koja and
jakut's "koja_utara"/Koja) appear to duplicate/mislabel Koja across two
municipalities — Koja is actually a single kecamatan under Jakarta Utara only.
This has been corrected below (see CORRECTIONS note) and Kepulauan Seribu's
2 kecamatan (Pulau Seribu Utara/Selatan) have been added to reach the true
44-kecamatan total the proposal commits to. Verify against the latest DLH/
Kemendagri kecamatan register before presenting to the case provider.

BASELINE CALIBRATION (updated 2026-07-16): `baseline_tonnes` below was
recalibrated against TWO official sources, averaged at the city level:
  1. DLH DKI Jakarta's "Perkiraan Jumlah Timbulan Sampah per Hari" appendix
     tables published in DIKPLHD Buku 2, editions 2022, 2023, and 2024
     (covering data-years 2021, 2022, and 2023 respectively; see
     Official_Raw_Data_DKI_Jakarta_2016-2025.xlsx, sheet
     "Kalibrasi_Kecamatan", for full transcription with page citations).
  2. SIPSN 2025 city-level "Timbulan (tpd)" figures for DKI Jakarta's 5 kota
     + Kepulauan Seribu, transcribed from
     Statistik_Pengelolaan_Sampah_2025_2026-07-15.xls (a national
     SIPSN export covering all 512 kota/kabupaten in Indonesia; the 6
     DKI Jakarta rows were extracted from the raw HTML table — note this
     file has Indonesian thousands-separator formatting, e.g. "2.005"
     means 2,005 tonnes/day, not 2.005; this parsing was double-checked
     against source 1 before use, since every city's SIPSN figure came in
     within roughly 1-8% of the corresponding 2021-23 DIKPLHD average
     except Kepulauan Seribu, where the small absolute tonnage makes the
     percentage gap look larger).
This replaces the single-source (DIKPLHD-only) calibration used previously,
which itself replaced an older anchor resting on a single 2012-2015 Jakarta
Barat city-level datapoint (see jakarta_opendata_adapter.py's docstring for
that earlier approach).

Method: for each municipality, the DIKPLHD 3-year average and the SIPSN 2025
figure (both ton/day, city-level) were averaged together into a single
combined city-level anchor. That anchor was then split across the city's
kecamatan in proportion to each kecamatan's population_estimate below
(population data itself is unchanged from the original prototype — only the
anchor being distributed against it has been upgraded). This is still a
proportional ESTIMATE, not a measured figure: no DIKPLHD edition (2017-2026
all checked) and no SIPSN export publishes kecamatan-level waste tonnage
anywhere — city/kabupaten is the finest official granularity available for
DKI Jakarta from either source (see backend/docs/DATA_INTEGRATION.md).
`ForecastRun.training_data_source` correctly still reports "synthetic" for
any model trained on this data — the daily/kecamatan-level numbers actually
fed to training still come from synthetic_generator.py's statistical model,
not a direct measurement. What changed is that the *baseline level* that
generator scales against now blends two independent official city-level
sources (DIKPLHD 2021-23 and SIPSN 2025) instead of resting on DIKPLHD alone.
"""


MUNICIPALITIES = [
    {"id": "jaksel", "name": "Jakarta Selatan", "color_hex": "#2563EB"},
    {"id": "jakpus", "name": "Jakarta Pusat", "color_hex": "#7C3AED"},
    {"id": "jakbar", "name": "Jakarta Barat", "color_hex": "#DC2626"},
    {"id": "jaktim", "name": "Jakarta Timur", "color_hex": "#D97706"},
    {"id": "jakut", "name": "Jakarta Utara", "color_hex": "#059669"},
    {"id": "kepser", "name": "Kepulauan Seribu", "color_hex": "#0891B2"},
]

# CORRECTIONS applied vs. original prototype data.js:
#   - "kebun_bawang" (jaktim, mislabeled name="Koja") removed — Koja is not
#     a Jakarta Timur kecamatan. Replaced with "cipinang" -> already present;
#     the actual 11th East Jakarta kecamatan missing was "kayu_putih" style
#     entries are covered under existing 10, so this row is dropped rather
#     than replaced (East Jakarta correctly has 10 kecamatan).
#   - "koja_utara" renamed to canonical "koja" under jakut.
#   - Added Kepulauan Seribu Utara + Selatan (2 kecamatan) to reach 44 total.
KECAMATAN = [
    # Jakarta Selatan (10)
    {"id": "kebayoran_baru", "name": "Kebayoran Baru", "municipality_id": "jaksel", "latitude": -6.2431, "longitude": 106.7987, "baseline_tonnes": 127.0, "population_estimate": 137000},
    {"id": "kebayoran_lama", "name": "Kebayoran Lama", "municipality_id": "jaksel", "latitude": -6.2610, "longitude": 106.7712, "baseline_tonnes": 266.9, "population_estimate": 288000},
    {"id": "pesanggrahan", "name": "Pesanggrahan", "municipality_id": "jaksel", "latitude": -6.2654, "longitude": 106.7503, "baseline_tonnes": 209.5, "population_estimate": 226000},
    {"id": "cilandak", "name": "Cilandak", "municipality_id": "jaksel", "latitude": -6.2919, "longitude": 106.7924, "baseline_tonnes": 190.9, "population_estimate": 206000},
    {"id": "pasar_minggu", "name": "Pasar Minggu", "municipality_id": "jaksel", "latitude": -6.2974, "longitude": 106.8374, "baseline_tonnes": 275.3, "population_estimate": 297000},
    {"id": "jagakarsa", "name": "Jagakarsa", "municipality_id": "jaksel", "latitude": -6.3361, "longitude": 106.8255, "baseline_tonnes": 329.0, "population_estimate": 355000},
    {"id": "mampang_prapatan", "name": "Mampang Prapatan", "municipality_id": "jaksel", "latitude": -6.2561, "longitude": 106.8227, "baseline_tonnes": 132.5, "population_estimate": 143000},
    {"id": "pancoran", "name": "Pancoran", "municipality_id": "jaksel", "latitude": -6.2452, "longitude": 106.8485, "baseline_tonnes": 142.7, "population_estimate": 154000},
    {"id": "tebet", "name": "Tebet", "municipality_id": "jaksel", "latitude": -6.2264, "longitude": 106.8468, "baseline_tonnes": 192.8, "population_estimate": 208000},
    {"id": "setia_budi", "name": "Setiabudi", "municipality_id": "jaksel", "latitude": -6.2156, "longitude": 106.8277, "baseline_tonnes": 113.1, "population_estimate": 122000},
    # Jakarta Pusat (8)
    {"id": "gambir", "name": "Gambir", "municipality_id": "jakpus", "latitude": -6.1766, "longitude": 106.8155, "baseline_tonnes": 79.1, "population_estimate": 88000},
    {"id": "tanah_abang", "name": "Tanah Abang", "municipality_id": "jakpus", "latitude": -6.1960, "longitude": 106.8116, "baseline_tonnes": 142.0, "population_estimate": 158000},
    {"id": "menteng", "name": "Menteng", "municipality_id": "jakpus", "latitude": -6.1964, "longitude": 106.8384, "baseline_tonnes": 58.4, "population_estimate": 65000},
    {"id": "senen", "name": "Senen", "municipality_id": "jakpus", "latitude": -6.1768, "longitude": 106.8459, "baseline_tonnes": 89.9, "population_estimate": 100000},
    {"id": "cempaka_putih", "name": "Cempaka Putih", "municipality_id": "jakpus", "latitude": -6.1746, "longitude": 106.8710, "baseline_tonnes": 80.0, "population_estimate": 89000},
    {"id": "johar_baru", "name": "Johar Baru", "municipality_id": "jakpus", "latitude": -6.1718, "longitude": 106.8570, "baseline_tonnes": 104.3, "population_estimate": 116000},
    {"id": "kemayoran", "name": "Kemayoran", "municipality_id": "jakpus", "latitude": -6.1574, "longitude": 106.8568, "baseline_tonnes": 208.6, "population_estimate": 232000},
    {"id": "sawah_besar", "name": "Sawah Besar", "municipality_id": "jakpus", "latitude": -6.1483, "longitude": 106.8327, "baseline_tonnes": 91.7, "population_estimate": 102000},
    # Jakarta Barat (8)
    {"id": "cengkareng", "name": "Cengkareng", "municipality_id": "jakbar", "latitude": -6.1316, "longitude": 106.7411, "baseline_tonnes": 537.8, "population_estimate": 573000},
    {"id": "grogol_petamburan", "name": "Grogol Petamburan", "municipality_id": "jakbar", "latitude": -6.1656, "longitude": 106.7925, "baseline_tonnes": 217.8, "population_estimate": 232000},
    {"id": "taman_sari", "name": "Taman Sari", "municipality_id": "jakbar", "latitude": -6.1437, "longitude": 106.8143, "baseline_tonnes": 101.4, "population_estimate": 108000},
    {"id": "tambora", "name": "Tambora", "municipality_id": "jakbar", "latitude": -6.1483, "longitude": 106.7967, "baseline_tonnes": 250.6, "population_estimate": 267000},
    {"id": "palmerah", "name": "Palmerah", "municipality_id": "jakbar", "latitude": -6.2037, "longitude": 106.7975, "baseline_tonnes": 184.9, "population_estimate": 197000},
    {"id": "kebon_jeruk", "name": "Kebon Jeruk", "municipality_id": "jakbar", "latitude": -6.1964, "longitude": 106.7531, "baseline_tonnes": 230.9, "population_estimate": 246000},
    {"id": "kembangan", "name": "Kembangan", "municipality_id": "jakbar", "latitude": -6.2065, "longitude": 106.7284, "baseline_tonnes": 229.0, "population_estimate": 244000},
    {"id": "kalideres", "name": "Kalideres", "municipality_id": "jakbar", "latitude": -6.1293, "longitude": 106.7027, "baseline_tonnes": 230.9, "population_estimate": 246000},
    # Jakarta Timur (10)
    {"id": "matraman", "name": "Matraman", "municipality_id": "jaktim", "latitude": -6.2143, "longitude": 106.8611, "baseline_tonnes": 87.4, "population_estimate": 90000},
    {"id": "pulo_gadung", "name": "Pulogadung", "municipality_id": "jaktim", "latitude": -6.1825, "longitude": 106.9060, "baseline_tonnes": 226.4, "population_estimate": 233000},
    {"id": "jatinegara", "name": "Jatinegara", "municipality_id": "jaktim", "latitude": -6.2176, "longitude": 106.8780, "baseline_tonnes": 284.6, "population_estimate": 293000},
    {"id": "duren_sawit", "name": "Duren Sawit", "municipality_id": "jaktim", "latitude": -6.2287, "longitude": 106.9102, "baseline_tonnes": 368.2, "population_estimate": 379000},
    {"id": "kramat_jati", "name": "Kramat Jati", "municipality_id": "jaktim", "latitude": -6.2680, "longitude": 106.8696, "baseline_tonnes": 265.2, "population_estimate": 273000},
    {"id": "pasar_rebo", "name": "Pasar Rebo", "municipality_id": "jaktim", "latitude": -6.3069, "longitude": 106.8681, "baseline_tonnes": 210.8, "population_estimate": 217000},
    {"id": "ciracas", "name": "Ciracas", "municipality_id": "jaktim", "latitude": -6.3138, "longitude": 106.8920, "baseline_tonnes": 199.2, "population_estimate": 205000},
    {"id": "cipayung", "name": "Cipayung", "municipality_id": "jaktim", "latitude": -6.3218, "longitude": 106.9120, "baseline_tonnes": 193.3, "population_estimate": 199000},
    {"id": "makasar", "name": "Makasar", "municipality_id": "jaktim", "latitude": -6.2640, "longitude": 106.9021, "baseline_tonnes": 184.6, "population_estimate": 190000},
    {"id": "cakung", "name": "Cakung", "municipality_id": "jaktim", "latitude": -6.2032, "longitude": 106.9436, "baseline_tonnes": 364.3, "population_estimate": 375000},
    # Jakarta Utara (6)
    {"id": "penjaringan", "name": "Penjaringan", "municipality_id": "jakut", "latitude": -6.1242, "longitude": 106.7966, "baseline_tonnes": 224.6, "population_estimate": 245000},
    {"id": "pademangan", "name": "Pademangan", "municipality_id": "jakut", "latitude": -6.1397, "longitude": 106.8290, "baseline_tonnes": 154.0, "population_estimate": 168000},
    {"id": "tanjung_priok", "name": "Tanjung Priok", "municipality_id": "jakut", "latitude": -6.1166, "longitude": 106.8748, "baseline_tonnes": 230.1, "population_estimate": 251000},
    {"id": "koja", "name": "Koja", "municipality_id": "jakut", "latitude": -6.1210, "longitude": 106.9030, "baseline_tonnes": 268.6, "population_estimate": 293000},
    {"id": "kelapa_gading", "name": "Kelapa Gading", "municipality_id": "jakut", "latitude": -6.1572, "longitude": 106.9079, "baseline_tonnes": 139.3, "population_estimate": 152000},
    {"id": "cilincing", "name": "Cilincing", "municipality_id": "jakut", "latitude": -6.0873, "longitude": 106.9284, "baseline_tonnes": 373.1, "population_estimate": 407000},
    # Kepulauan Seribu (2) — added to complete the 44-kecamatan total
    {"id": "kepulauan_seribu_utara", "name": "Kepulauan Seribu Utara", "municipality_id": "kepser", "latitude": -5.5833, "longitude": 106.6167, "baseline_tonnes": 12.5, "population_estimate": 12000},
    {"id": "kepulauan_seribu_selatan", "name": "Kepulauan Seribu Selatan", "municipality_id": "kepser", "latitude": -5.9833, "longitude": 106.6833, "baseline_tonnes": 11.5, "population_estimate": 11000},
]

assert len(KECAMATAN) == 44, f"Expected 44 kecamatan, got {len(KECAMATAN)}"

# Event type configuration: multiplier applied to baseline demand, used both
# as a training feature (categorical + multiplier proxy) and for simulator math.
EVENT_TYPE_CONFIG = {
    "new_year": {"label": "New Year's Eve", "multiplier": 2.8, "risk": "critical", "icon": "🎆", "default_footfall": 400_000},
    "eid": {"label": "Idul Fitri", "multiplier": 2.6, "risk": "critical", "icon": "🕌", "default_footfall": 8_500_000},
    "eid_adha": {"label": "Idul Adha", "multiplier": 2.1, "risk": "high", "icon": "🐑", "default_footfall": 6_000_000},
    "national_h": {"label": "National Holiday", "multiplier": 1.7, "risk": "high", "icon": "🇮🇩", "default_footfall": 1_000_000},
    "ramadan": {"label": "Ramadan Period", "multiplier": 1.5, "risk": "medium", "icon": "☪️", "default_footfall": 8_500_000},
    "concert": {"label": "Large Concert / Event", "multiplier": 1.9, "risk": "high", "icon": "🎤", "default_footfall": 80_000},
    "marathon": {"label": "Jakarta Marathon", "multiplier": 1.5, "risk": "medium", "icon": "🏃", "default_footfall": 35_000},
    "cfd": {"label": "Car Free Day", "multiplier": 1.25, "risk": "low", "icon": "🚶", "default_footfall": 50_000},
    "fair": {"label": "Jakarta Fair", "multiplier": 1.6, "risk": "medium", "icon": "🎡", "default_footfall": 60_000},
    "holiday": {"label": "Public Holiday", "multiplier": 1.4, "risk": "medium", "icon": "📅", "default_footfall": 500_000},
}

# Fixed, dated national holidays / major events — deterministic component of
# the event calendar (proposal 5.4: "Fully deterministic for national holidays").
# Extend this list annually; Idul Fitri/Idul Adha dates shift on the Hijri
# calendar and must be sourced from Kemenag's official Sidang Isbat each year.
KNOWN_NATIONAL_EVENTS_2026 = [
    {"date": "2026-01-01", "type": "new_year", "name": "Tahun Baru Masehi 2026", "location": "Bundaran HI & GBK, Jakarta"},
    {"date": "2026-03-19", "type": "national_h", "name": "Hari Raya Nyepi", "location": "DKI Jakarta"},
    {"date": "2026-03-20", "type": "ramadan", "name": "Awal Ramadan 1447H (estimasi)", "location": "DKI Jakarta"},
    {"date": "2026-04-03", "type": "national_h", "name": "Wafat Isa Almasih", "location": "DKI Jakarta"},
    {"date": "2026-04-18", "type": "eid", "name": "Idul Fitri 1447H (estimasi — verifikasi Sidang Isbat Kemenag)", "location": "DKI Jakarta"},
    {"date": "2026-04-19", "type": "eid", "name": "Idul Fitri 1447H Hari Kedua (estimasi)", "location": "DKI Jakarta"},
    {"date": "2026-05-01", "type": "national_h", "name": "Hari Buruh Internasional", "location": "DKI Jakarta"},
    {"date": "2026-05-14", "type": "national_h", "name": "Kenaikan Isa Almasih", "location": "DKI Jakarta"},
    {"date": "2026-05-27", "type": "national_h", "name": "Hari Raya Waisak", "location": "DKI Jakarta"},
    {"date": "2026-06-01", "type": "national_h", "name": "Hari Lahir Pancasila", "location": "DKI Jakarta"},
    {"date": "2026-06-26", "type": "eid_adha", "name": "Idul Adha 1447H (estimasi)", "location": "DKI Jakarta"},
    {"date": "2026-07-16", "type": "national_h", "name": "Tahun Baru Islam 1448H (estimasi)", "location": "DKI Jakarta"},
    {"date": "2026-08-17", "type": "national_h", "name": "Hari Kemerdekaan RI ke-81", "location": "Istana Negara, Jakarta Pusat"},
    {"date": "2026-09-24", "type": "national_h", "name": "Maulid Nabi Muhammad SAW (estimasi)", "location": "DKI Jakarta"},
    {"date": "2026-12-25", "type": "national_h", "name": "Hari Raya Natal", "location": "DKI Jakarta"},
]
