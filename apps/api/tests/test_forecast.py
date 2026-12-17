"""Demand forecast endpoint. Written without being able to run them (see docs/status.md).
One order is reused for many dated ledger rows so history can be built without driving a payment flow each time."""
from datetime import timedelta

from tests.conftest import API, make_tenant, signup
from tests.test_analytics import ledger, place, shop, today_noon


def get(client, owner, tid, **params):
    return client.get(f"{API}/tenants/{tid}/analytics/forecast", params=params, headers=owner)


def test_no_sales_says_so_and_invents_nothing(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    r = get(client, owner, tid)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["revenue"]["ok"] is False and b["units"]["ok"] is False and b["products"] == []
    assert "Not enough history" in b["units"]["reason"]


def test_short_history_refused(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    o = place(client, qty=2)
    for i in range(1, 6):
        ledger(db_session_factory, tid, o["order_number"], "sale", 30000, today_noon() - timedelta(days=i), f"SHORT{i:05d}")
    assert get(client, owner, tid).json()["units"]["ok"] is False


def test_forecast_with_enough_history(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    o = place(client, qty=2)
    for i in range(1, 31):
        ledger(db_session_factory, tid, o["order_number"], "sale", 30000, today_noon() - timedelta(days=i), f"LONG{i:06d}")
    b = get(client, owner, tid, days=7).json()
    u = b["units"]
    assert u["ok"] is True and u["kind"] == "statistical forecast" and u["horizon_days"] == 7
    assert u["coverage_days"] == 30 and u["expected"] == 14  # 2 units a day for 7 days
    assert u["low"] <= u["expected"] <= u["high"] and u["confidence"] == "low" and u["caveats"]
    assert b["revenue"]["basis"]
    assert b["products"][0]["name"] and b["products"][0]["forecast"]["ok"] is True


def test_today_is_excluded_as_unfinished(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    o = place(client, qty=2)
    for i in range(0, 30):
        ledger(db_session_factory, tid, o["order_number"], "sale", 30000, today_noon() - timedelta(days=i), f"TODAY{i:05d}")
    assert get(client, owner, tid, days=7).json()["units"]["coverage_days"] == 29


def test_bad_horizon_refused(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    assert get(client, owner, tid, days=5).status_code == 422


def test_other_shop_cannot_read(client, db_session_factory):
    owner, tid = shop(client, db_session_factory)
    other = signup(client, "rival@example.com")
    make_tenant(client, other, "rival")
    assert get(client, other, tid).status_code == 404
