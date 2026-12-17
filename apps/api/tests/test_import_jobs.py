"""Background product import: queue through the API, finish in the worker. Written, not run."""
from app.worker.jobs import run_once
from tests.conftest import API, set_plan
from tests.test_catalog_csv import product_slugs, shop


def big(n: int) -> str:
    return "name,price\n" + "".join(f"Item {i},{100 + i}\n" for i in range(n))


def queue(client, owner, tid, text, **extra):
    return client.post(f"{API}/tenants/{tid}/products/import/background", json={"csv": text, **extra}, headers=owner)


def job(client, owner, tid, jid):
    return client.get(f"{API}/tenants/{tid}/products/import/jobs/{jid}", headers=owner).json()


def test_instant_import_still_refuses_big_files_but_background_takes_them(client):
    owner, tid = shop(client)
    assert client.post(f"{API}/tenants/{tid}/products/import", json={"csv": big(501)}, headers=owner).status_code == 422
    r = queue(client, owner, tid, big(501))
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "queued" and r.json()["total_rows"] == 501


def count_products(factory) -> int:
    from app.catalog.models import Product
    with factory() as db:
        return db.query(Product).count()


def test_worker_saves_the_queued_file(client, db_session_factory, daraja):
    owner, tid = shop(client)
    set_plan(db_session_factory, tid, "scale")  # the starter plan allows only 25 products
    jid = queue(client, owner, tid, big(600)).json()["id"]
    assert product_slugs(client, owner, tid) == []
    out = run_once(db_session_factory, daraja)
    assert out["imports_finished"] == 1
    j = job(client, owner, tid, jid)
    assert (j["status"], j["created"], j["skipped"]) == ("done", 600, 0)
    assert count_products(db_session_factory) == 600


def test_existing_slugs_are_skipped_not_changed(client, db_session_factory, daraja):
    owner, tid = shop(client)
    client.post(f"{API}/tenants/{tid}/products/import", json={"csv": "name,price\nItem 1,5\n"}, headers=owner)
    jid = queue(client, owner, tid, big(3)).json()["id"]
    run_once(db_session_factory, daraja)
    j = job(client, owner, tid, jid)
    assert (j["created"], j["skipped"]) == (2, 1)


def test_bad_rows_block_unless_skipped(client):
    owner, tid = shop(client)
    text = "name,price\nOk,10\nBad,abc\n"
    assert queue(client, owner, tid, text).status_code == 422
    assert queue(client, owner, tid, text, skip_invalid=True).status_code == 202


def test_plan_limit_is_checked_when_the_worker_runs(client, db_session_factory, daraja):
    owner, tid = shop(client)
    jid = queue(client, owner, tid, big(30)).json()["id"]
    set_plan(db_session_factory, tid, "starter")  # 25 products
    run_once(db_session_factory, daraja)
    j = job(client, owner, tid, jid)
    assert j["status"] == "failed" and "room" in j["message"]
    assert product_slugs(client, owner, tid) == []


def test_file_is_dropped_when_finished_and_other_tenants_cannot_see_the_job(client, db_session_factory, daraja):
    owner, tid = shop(client, "farm")
    other, otid = shop(client, "other")
    jid = queue(client, owner, tid, big(2)).json()["id"]
    run_once(db_session_factory, daraja)
    from app.catalog.models import ImportJob
    with db_session_factory() as db:
        assert db.get(ImportJob, __import__("uuid").UUID(jid)).csv is None
    assert client.get(f"{API}/tenants/{otid}/products/import/jobs/{jid}", headers=other).status_code == 404


def test_only_three_waiting_at_once(client):
    owner, tid = shop(client)
    for _ in range(3):
        assert queue(client, owner, tid, big(2)).status_code == 202
    assert queue(client, owner, tid, big(2)).status_code == 429
