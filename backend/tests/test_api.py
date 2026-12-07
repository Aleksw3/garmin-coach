import subprocess
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from garmin_coach import raw_store
from garmin_coach.coach.agent import Coach, coach_settings
from garmin_coach.config import Settings
from garmin_coach.normalize import rebuild_all
from garmin_coach.sync import SyncService
from tests.apps import single_app
from tests.garmin_data import FakeGarmin, activity_summary, daily

DAY = date(2026, 10, 28)


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> TestClient:
    with sessions() as session:
        for offset in range(70):
            day = DAY - timedelta(days=offset)
            for kind in ("stats", "sleep", "hrv"):
                raw_store.put_daily(session, day, kind, daily(kind, day))
        for activity_id, start, type_key in [
            (1, "2026-10-27 07:00:00", "running"),
            (2, "2026-10-26 18:00:00", "strength_training"),
            (3, "2026-10-12 09:00:00", "hiking"),
        ]:
            summary = activity_summary(activity_id, start, type_key=type_key)
            raw_store.put_activity(session, activity_id, "summary", summary)
        rebuild_all(session)
        session.commit()

    def make_service() -> SyncService:
        return SyncService(FakeGarmin([]), sessions, request_delay=0, sleep=lambda _: None)

    coach = Coach(sessions, None, coach_settings(Settings.model_construct()))
    return TestClient(single_app(sessions, make_service, coach, schedule_sync=False))


def test_today(client: TestClient) -> None:
    body = client.get("/api/today", params={"day": DAY.isoformat()}).json()

    assert body["day"] == DAY.isoformat()
    assert body["wellness"]["resting_hr"] == 43
    assert body["wellness"]["sleep_h"] == pytest.approx(28740 / 3600)
    assert body["hrv"]["status"] == "within"
    assert body["hrv"]["rolling"] == pytest.approx(64.0)
    assert body["load"]["acute"] > 0
    assert [a["id"] for a in body["recent_activities"]] == [1, 2, 3]
    assert body["recent_activities"][0]["terrain"] == "mountain"
    assert {row["sport_group"] for row in body["week"]} == {"run", "strength"}


def test_today_asks_about_a_session_until_it_is_logged_or_skipped(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    with sessions() as session:
        long_run = activity_summary(1, "2026-10-27 07:00:00", duration_s=2 * 3600.0)
        raw_store.put_activity(session, 1, "summary", long_run)
        rebuild_all(session)
        session.commit()

    def asked() -> dict[int, list[str]]:
        body = client.get("/api/today", params={"day": DAY.isoformat()}).json()
        return {entry["activity"]["id"]: entry["asks"] for entry in body["to_log"]}

    assert asked() == {1: ["rating", "fuel"], 2: ["rating"]}

    client.post("/api/activities/1/effort/6")
    assert asked()[1] == ["rating", "fuel"]

    client.put("/api/activities/1/rating", json={"effort": 6, "legs": 2, "pain": "", "note": ""})
    client.post("/api/activities/2/skip/rating")
    assert asked() == {1: ["fuel"]}

    client.put("/api/activities/1/fuel", json={"carbs_g": 90, "fluid_ml": None})
    assert asked() == {}


def test_trends(client: TestClient) -> None:
    body = client.get("/api/trends", params={"weeks": 4, "end": DAY.isoformat()}).json()

    assert body["first_week"] == "2026-10-05"
    assert body["last_week"] == "2026-10-26"
    assert len(body["run_weeks"]) == 4
    assert len(body["hrv"]) == 24
    assert body["load"][-1]["day"] == DAY.isoformat()
    assert any(row["sport_group"] == "vertical" for row in body["weekly_totals"])


def test_trends_rejects_unreasonable_week_counts(client: TestClient) -> None:
    assert client.get("/api/trends", params={"weeks": 0}).status_code == 422


def test_sync_status_and_trigger(client: TestClient) -> None:
    assert client.get("/api/sync").json()["running"] is False
    assert client.post("/api/sync").status_code == 200


def test_version_names_the_checked_out_commit(client: TestClient) -> None:
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()

    version = client.get("/api/version").json()

    assert version["commit"] == commit
    assert version["subject"]


def test_saving_commute_places_retags_the_rides(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    home, office, second_office = (59.30, 5.50), (59.35, 5.60), (59.40, 5.70)
    with sessions() as session:
        for activity_id, start, end in [
            (10, home, office),
            (11, office, home),
            (12, home, second_office),
            (13, second_office, home),
        ]:
            summary = activity_summary(
                activity_id, f"2026-10-{activity_id} 07:00:00", type_key="cycling"
            )
            summary["startLatitude"], summary["startLongitude"] = start
            summary["endLatitude"], summary["endLongitude"] = end
            raw_store.put_activity(session, activity_id, "summary", summary)
        rebuild_all(session)
        session.commit()

    before = client.get("/api/commute-places").json()
    assert before["places"] == []
    assert before["commutes"] == 0
    assert before["uses_saved_places"] is False
    assert [(s["lat"], s["visits"], s["last_visit"]) for s in before["suggestions"]] == [
        (59.30, 4, "2026-10-13"),
        (59.35, 2, "2026-10-11"),
        (59.40, 2, "2026-10-13"),
    ]

    for name, (lat, lon) in [("Home", home), ("Office", office), ("Other", second_office)]:
        body = client.post("/api/commute-places", json={"name": name, "lat": lat, "lon": lon})
        assert body.status_code == 200
    after = body.json()
    assert [place["name"] for place in after["places"]] == ["Home", "Office", "Other"]
    assert after["commutes"] == 4
    assert after["suggestions"] == []

    office_id = after["places"][1]["id"]
    assert client.delete(f"/api/commute-places/{office_id}").json()["commutes"] == 2
    assert client.delete(f"/api/commute-places/{office_id}").status_code == 404
    assert (
        client.post(
            "/api/commute-places", json={"name": "Nowhere", "lat": 120, "lon": 0}
        ).status_code
        == 422
    )
