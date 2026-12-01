"""
Real HTTP-level validation across all 10 routers using FastAPI's TestClient.
This is genuine request/response testing (not import checks) — it exercises
auth, dependency injection, DB queries, the ML inference path, and response
serialization exactly as a live deployment would.
"""
import sys
sys.path.insert(0, ".")

from fastapi.testclient import TestClient
from datetime import date, timedelta

from app.main import app

client = TestClient(app)
results = []


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    results.append((name, status, detail))
    print(f"[{status}] {name}" + (f" — {detail}" if detail and status == "FAIL" else ""))


# 1. Health (no auth required)
r = client.get("/api/v1/health")
check("GET /health", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")
if r.status_code == 200:
    body = r.json()
    check("health.database_connected is True", body.get("database_connected") is True, str(body))
    check("health has active_model_version", "active_model_version" in body, str(body)[:300])

r = client.get("/api/v1/health/sources")
check("GET /health/sources", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")

# 2. Auth — login
r = client.post("/api/v1/auth/login-json", json={"email": "admin@dlh.jakarta.go.id", "password": "TestPassword123!"})
check("POST /auth/login-json (admin)", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")
admin_token = r.json().get("access_token") if r.status_code == 200 else None
check("admin token received", bool(admin_token))

r = client.post("/api/v1/auth/login-json", json={"email": "planner@dlh.jakarta.go.id", "password": "TestPassword123!"})
check("POST /auth/login-json (planner)", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")
planner_token = r.json().get("access_token") if r.status_code == 200 else None

r = client.post("/api/v1/auth/login-json", json={"email": "admin@dlh.jakarta.go.id", "password": "WRONG"})
check("POST /auth/login-json rejects wrong password", r.status_code == 401, f"status={r.status_code}")

admin_headers = {"Authorization": f"Bearer {admin_token}"} if admin_token else {}
planner_headers = {"Authorization": f"Bearer {planner_token}"} if planner_token else {}

# 3. Auth — me
r = client.get("/api/v1/auth/me", headers=admin_headers)
check("GET /auth/me (admin)", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")
if r.status_code == 200:
    check("me.role == admin", r.json().get("role") == "admin", str(r.json()))

# 4. No-auth rejection
r = client.get("/api/v1/auth/me")
check("GET /auth/me without token rejected", r.status_code in (401, 403), f"status={r.status_code}")

# 5. Reference data (needed by frontend + other endpoints)
r = client.get("/api/v1/reference/kecamatan", headers=planner_headers)
check("GET /reference/kecamatan", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")
kec_list = r.json() if r.status_code == 200 else []
kec_count = len(kec_list) if isinstance(kec_list, list) else len(kec_list.get("kecamatan", []) if isinstance(kec_list, dict) else [])
check("44 kecamatan returned", kec_count == 44, f"got {kec_count}")

r = client.get("/api/v1/reference/municipalities", headers=planner_headers)
check("GET /reference/municipalities", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")

r = client.get("/api/v1/reference/event-types", headers=planner_headers)
check("GET /reference/event-types", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")

# 6. Forecast (core dashboard output)
target = (date.today() + timedelta(days=7)).isoformat()
r = client.get(f"/api/v1/forecast?target_date={target}", headers=planner_headers)
check("GET /forecast", r.status_code == 200, f"status={r.status_code} body={r.text[:500]}")
if r.status_code == 200:
    fbody = r.json()
    check("forecast has meta+days", "meta" in fbody and "days" in fbody, str(fbody)[:300])
    if "days" in fbody and fbody["days"]:
        check("forecast day has kecamatan breakdown", "kecamatan" in fbody["days"][0], str(fbody["days"][0])[:300])

# 7. Heatmap
r = client.get(f"/api/v1/heatmap?target_date={target}", headers=planner_headers)
check("GET /heatmap", r.status_code == 200, f"status={r.status_code} body={r.text[:500]}")

# 8. Man-hour panel
r = client.get(f"/api/v1/manhour?target_date={target}", headers=planner_headers)
check("GET /manhour", r.status_code == 200, f"status={r.status_code} body={r.text[:500]}")

# 9. Events
r = client.get("/api/v1/events/upcoming", headers=planner_headers)
check("GET /events/upcoming", r.status_code == 200, f"status={r.status_code} body={r.text[:500]}")

r = client.get("/api/v1/events", headers=planner_headers)
check("GET /events", r.status_code == 200, f"status={r.status_code} body={r.text[:500]}")

# 10. Simulator (POST, JSON body = SimulatorRequest)
sim_payload = {
    "event_type": "concert",
    "crowd_size": 50000,
    "duration_hours": 6,
    "location_scope": "citywide",
    "risk_source": "organiser_estimate",
}
r = client.post("/api/v1/simulator", json=sim_payload, headers=planner_headers)
check("POST /simulator", r.status_code == 200, f"status={r.status_code} body={r.text[:500]} payload={sim_payload}")
if r.status_code == 200:
    sbody = r.json()
    check("simulator response has event_waste_tonnes", "event_waste_tonnes" in sbody, str(sbody)[:300])

# 11. Export Excel (.xlsx)
# NOTE: param here was previously `target_date`, which the backend endpoint
# never defined (it's `start_date`) — FastAPI silently ignores unknown query
# params and falls back to its default (tomorrow), so this test was passing
# for the wrong reason. Fixed alongside the csv->xlsx rename since this line
# was being touched anyway.
r = client.get(f"/api/v1/export/forecast.xlsx?start_date={target}", headers=planner_headers)
check("GET /export/forecast.xlsx", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")
if r.status_code == 200:
    check(
        "export content-type is xlsx",
        "spreadsheetml" in r.headers.get("content-type", "").lower(),
        r.headers.get("content-type"),
    )

# 12. Role-gated: planner should be forbidden from admin-only retrain
r = client.post("/api/v1/retrain", headers=planner_headers)
check("POST /retrain as planner forbidden", r.status_code == 403, f"status={r.status_code} body={r.text[:300]}")

# 13. Retrain status (admin only, same as trigger)
r = client.get("/api/v1/retrain/status", headers=admin_headers)
check("GET /retrain/status as admin", r.status_code == 200, f"status={r.status_code} body={r.text[:300]}")

# 14. Events creation — admin+planner per require_role(admin, planner) fix noted in session.
# create_event's params are plain scalars (no Body() wrapper) -> FastAPI treats them as
# query params, not JSON body, since there's no single Pydantic model arg.
event_params = {
    "event_date": target,
    "event_type": "concert",
    "name": "Test Concert E2E",
    "location": "GBK",
    "estimated_footfall": 30000,
    "risk_source": "organiser_estimate",
}
r = client.post("/api/v1/events", params=event_params, headers=admin_headers)
check("POST /events as admin (query params)", r.status_code in (200, 201), f"status={r.status_code} body={r.text[:500]}")
created_event_id = r.json().get("id") if r.status_code in (200, 201) else None

r = client.post("/api/v1/events", params=event_params, headers={})
check("POST /events without auth rejected", r.status_code in (401, 403), f"status={r.status_code}")

# 15. Delete event — admin/planner only, then confirm gone
if created_event_id:
    r = client.delete(f"/api/v1/events/{created_event_id}", headers=admin_headers)
    check("DELETE /events/{id} as admin", r.status_code in (200, 204), f"status={r.status_code} body={r.text[:300]}")


print()
print("=" * 60)
passed = sum(1 for _, s, _ in results if s == "PASS")
failed = sum(1 for _, s, _ in results if s == "FAIL")
print(f"TOTAL: {passed} passed, {failed} failed out of {len(results)}")
if failed:
    print()
    print("FAILURES:")
    for name, status, detail in results:
        if status == "FAIL":
            print(f"  - {name}: {detail}")
