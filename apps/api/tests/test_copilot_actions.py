"""Copilot actions: proposed, previewed and changed only on confirmation. Written, not run."""
import uuid

from sqlalchemy import select

from tests.conftest import API, make_product, make_tenant, set_plan, signup


def shop(client):
    owner = signup(client, "owner-farm@example.com")
    tid = make_tenant(client, owner, "farm")
    return owner, tid


def propose(client, owner, tid, action, **args):
    return client.post(f"{API}/tenants/{tid}/ai/copilot/actions", json={"action": action, "args": args}, headers=owner)


def confirm(client, owner, tid, aid):
    return client.post(f"{API}/tenants/{tid}/ai/copilot/actions/{aid}/confirm", headers=owner)


def stocked(client, owner, tid, units=5):
    p = make_product(client, owner, tid)
    assert client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": p["id"], "delta": units}, headers=owner).status_code == 200
    return p


def on_hand(client, owner, tid):
    return client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]["on_hand"]


def test_proposing_changes_nothing(client):
    owner, tid = shop(client)
    p = stocked(client, owner, tid)
    r = propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=10)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "proposed"
    assert r.json()["preview"]["before"]["on_hand"] == 5 and r.json()["preview"]["after"]["on_hand"] == 15
    assert on_hand(client, owner, tid) == 5


def test_confirming_applies_it_once(client):
    owner, tid = shop(client)
    p = stocked(client, owner, tid)
    aid = propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=10).json()["id"]
    r = confirm(client, owner, tid, aid)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "executed" and r.json()["result"]["on_hand"] == 15
    assert on_hand(client, owner, tid) == 15
    assert confirm(client, owner, tid, aid).status_code == 409  # never twice
    assert on_hand(client, owner, tid) == 15


def test_cancelled_proposal_cannot_be_confirmed(client):
    owner, tid = shop(client)
    p = stocked(client, owner, tid)
    aid = propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=1).json()["id"]
    assert client.post(f"{API}/tenants/{tid}/ai/copilot/actions/{aid}/cancel", headers=owner).status_code == 200
    assert confirm(client, owner, tid, aid).status_code == 409
    assert on_hand(client, owner, tid) == 5


def test_cannot_remove_stock_below_reserved_or_zero_delta(client):
    owner, tid = shop(client)
    p = stocked(client, owner, tid, units=3)
    assert propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=-4).status_code == 422
    assert propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=0).status_code == 422
    assert propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta="5").status_code == 422
    assert propose(client, owner, tid, "adjust_stock", product_id="nope", delta=1).status_code == 422


def test_hide_a_product_but_never_publish_or_other_actions(client):
    owner, tid = shop(client)
    p = make_product(client, owner, tid, status="published")
    assert propose(client, owner, tid, "set_product_status", product_id=p["id"], status="published").status_code == 422
    assert propose(client, owner, tid, "set_product_status", product_id=p["id"], status="draft").json()["preview"]["after"] == {"status": "draft"}
    assert propose(client, owner, tid, "delete_everything", product_id=p["id"]).status_code == 422  # not in the closed list
    aid = propose(client, owner, tid, "set_product_status", product_id=p["id"], status="archived").json()["id"]
    assert confirm(client, owner, tid, aid).status_code == 200
    assert client.get(f"{API}/tenants/{tid}/products/{p['id']}", headers=owner).json()["status"] == "archived"


def test_permission_is_checked_for_the_action(client, db_session_factory):
    owner, tid = shop(client)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    p = stocked(client, owner, tid)
    analyst = signup(client, "analyst@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "analyst@example.com", "role_key": "analyst"}, headers=owner)
    r = propose(client, analyst, tid, "adjust_stock", product_id=p["id"], delta=1)
    assert r.status_code == 403  # analysts can read the catalogue but not change stock


def test_only_the_proposer_can_confirm(client, db_session_factory):
    owner, tid = shop(client)
    set_plan(db_session_factory, tid, "growth")  # the free plan has room for the owner only
    p = stocked(client, owner, tid)
    other = signup(client, "inv@example.com")
    client.post(f"{API}/tenants/{tid}/members", json={"email": "inv@example.com", "role_key": "inventory_manager"}, headers=owner)
    aid = propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=1).json()["id"]
    assert confirm(client, other, tid, aid).status_code == 409
    assert on_hand(client, owner, tid) == 5


def test_expired_proposal_is_refused(client, db_session_factory):
    from datetime import datetime, timedelta, timezone

    from app.ai.action_models import CopilotAction

    owner, tid = shop(client)
    p = stocked(client, owner, tid)
    aid = propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=1).json()["id"]
    with db_session_factory() as db:
        db.get(CopilotAction, uuid.UUID(aid)).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert confirm(client, owner, tid, aid).status_code == 409
    assert on_hand(client, owner, tid) == 5
    assert client.get(f"{API}/tenants/{tid}/ai/copilot/actions", headers=owner).json()["pending"] == []


def test_other_shops_cannot_see_or_confirm(client):
    owner, tid = shop(client)
    p = stocked(client, owner, tid)
    aid = propose(client, owner, tid, "adjust_stock", product_id=p["id"], delta=1).json()["id"]
    intruder = signup(client, "x@example.com")
    tid2 = make_tenant(client, intruder, "other")
    assert confirm(client, intruder, tid2, aid).status_code == 404
    assert confirm(client, intruder, tid, aid).status_code == 404


def test_ai_suggests_a_proposal_but_a_person_still_confirms(client, db_session_factory, monkeypatch):
    import json

    from app.ai import providers, service
    from tests.test_copilot import Script

    owner = signup(client, "sug-owner@example.com")
    tid = make_tenant(client, owner, "sugshop")
    product = make_product(client, owner, tid, "tomatoes", status="published")
    client.post(f"{API}/tenants/{tid}/inventory/adjust", json={"product_id": product["id"], "delta": 10}, headers=owner)
    prov = Script(json.dumps({"action": "adjust_stock", "product_name": "tomatoes", "delta": 5, "reason": "delivery"}))
    monkeypatch.setattr(service, "get_provider", lambda: prov)
    r = client.post(f"{API}/tenants/{tid}/ai/copilot/suggest-action", json={"request": "add 5 tomatoes, a delivery came"}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["suggested"] is True and r.json()["action"]["status"] == "proposed"
    inv = client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]
    assert inv["on_hand"] == 10  # nothing changed yet
    aid = r.json()["action"]["id"]
    assert client.post(f"{API}/tenants/{tid}/ai/copilot/actions/{aid}/confirm", headers=owner).status_code == 200
    assert client.get(f"{API}/tenants/{tid}/inventory", headers=owner).json()["items"][0]["on_hand"] == 15


def test_ai_suggestion_with_unknown_product_or_forbidden_action_proposes_nothing(client, db_session_factory, monkeypatch):
    import json

    from app.ai import service
    from tests.test_copilot import Script

    owner = signup(client, "sug2-owner@example.com")
    tid = make_tenant(client, owner, "sugshop2")
    make_product(client, owner, tid, "tomatoes", status="published")
    prov = Script(json.dumps({"action": "adjust_stock", "product_name": "mangoes", "delta": 5}), json.dumps({"action": "set_price", "product_name": "tomatoes", "price": 1}), json.dumps({"action": "none"}))
    monkeypatch.setattr(service, "get_provider", lambda: prov)
    a = client.post(f"{API}/tenants/{tid}/ai/copilot/suggest-action", json={"request": "add 5 mangoes"}, headers=owner)
    assert a.status_code == 200 and a.json()["suggested"] is False and a.json()["candidates"] == []
    b = client.post(f"{API}/tenants/{tid}/ai/copilot/suggest-action", json={"request": "set tomatoes to 1 shilling"}, headers=owner)
    assert b.status_code in (200, 502) and b.json().get("suggested") is not True  # an action outside the allowed set fails validation
    c = client.post(f"{API}/tenants/{tid}/ai/copilot/suggest-action", json={"request": "how are sales"}, headers=owner)
    assert c.status_code == 200 and c.json()["suggested"] is False
    assert client.get(f"{API}/tenants/{tid}/ai/copilot/actions", headers=owner).json()["pending"] == []
