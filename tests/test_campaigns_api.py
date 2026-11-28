from fastapi.testclient import TestClient

from tests.conftest import InMemoryFakeKeitaroClient


def test_create_campaign_builds_two_streams_and_saves_locally(
    client: TestClient,
    fake_kt: InMemoryFakeKeitaroClient,
) -> None:
    resp = client.post(
        "/api/campaigns",
        json={
            "name": "test_chernoklinov_unit",
            "geo": "au, mx",
            "offer_id": 18001,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["name"] == "test_chernoklinov_unit"
    assert data["domain_id"] == 1813
    assert data["group_id"] == 10332
    assert data["traffic_source_id"] == 836
    assert data["geo_targets"] == ["AU", "MX"]
    assert len(data["streams"]) == 2

    offers_stream = next(s for s in data["streams"] if s["is_offers_stream"])
    redirect_stream = next(s for s in data["streams"] if not s["is_offers_stream"])

    assert redirect_stream["action_payload"] == "https://google.com"
    assert redirect_stream["filters"][0]["name"] == "country"
    assert redirect_stream["filters"][0]["mode"] == "accept"
    assert redirect_stream["filters"][0]["payload"] == ["AU", "MX"]

    assert offers_stream["offers"][0]["offer_id"] == 18001
    assert offers_stream["offers"][0]["local_share"] == 100
    assert offers_stream["is_dirty"] is False
    assert len(fake_kt.campaigns) == 1


def test_create_campaign_rolls_back_on_stream_failure(
    client: TestClient,
    fake_kt: InMemoryFakeKeitaroClient,
) -> None:
    fake_kt.fail_second_stream = True
    resp = client.post(
        "/api/campaigns",
        json={
            "name": "test_chernoklinov_rollback",
            "geo": "AU",
            "offer_id": 18001,
        },
    )
    assert resp.status_code == 400
    assert len(fake_kt.campaigns) == 0
    assert len(fake_kt.deleted_campaigns) == 1


def test_stream_editor_add_cancel_push_and_external_fetch_flow(
    client: TestClient,
    fake_kt: InMemoryFakeKeitaroClient,
) -> None:
    created = client.post(
        "/api/campaigns",
        json={"name": "test_chernoklinov_editor", "geo": "RO", "offer_id": 18001},
    ).json()
    cid = created["keitaro_id"]
    sid = next(s["keitaro_id"] for s in created["streams"] if s["is_offers_stream"])

    # 1. Add second offer -> 50/50 draft
    r = client.post(f"/api/campaigns/{cid}/streams/{sid}/offers", json={"offer_id": 18002})
    assert r.status_code == 200
    s_data = r.json()
    assert s_data["is_dirty"] is True
    assert [(o["offer_id"], o["local_share"]) for o in s_data["offers"]] == [(18001, 50), (18002, 50)]

    # 2. Cancel reverts back to synced [18001: 100%]
    r = client.post(f"/api/campaigns/{cid}/streams/{sid}/cancel")
    assert r.status_code == 200
    s_data = r.json()
    assert s_data["is_dirty"] is False
    assert [(o["offer_id"], o["local_share"]) for o in s_data["offers"]] == [(18001, 100)]

    # 3. Add 3 more offers -> [25, 25, 25, 25] -> Push to KT
    for oid in (18002, 18003, 18004):
        assert client.post(f"/api/campaigns/{cid}/streams/{sid}/offers", json={"offer_id": oid}).status_code == 200
    pushed = client.post(f"/api/campaigns/{cid}/streams/{sid}/push")
    assert pushed.status_code == 200
    assert pushed.json()["is_dirty"] is False
    assert len(fake_kt.streams_by_campaign[cid][1]["offers"]) == 4

    # 4. Simulate deleting offer 18003 and 18004 directly in Keitaro (leaving 18001=25%, 18002=25%)
    kt_stream = next(s for s in fake_kt.streams_by_campaign[cid] if s["id"] == sid)
    kt_stream["offers"] = [o for o in kt_stream["offers"] if o["offer_id"] in (18001, 18002)]

    # 5. Fetch from KT -> 18001 & 18002 stay active at 25%, 18003 & 18004 appear as removed (0%, BRING BACK)
    fetched = client.post(f"/api/campaigns/{cid}/fetch-streams")
    assert fetched.status_code == 200
    fetched_stream = next(s for s in fetched.json()["streams"] if s["keitaro_id"] == sid)
    assert fetched_stream["is_dirty"] is False
    states = {o["offer_id"]: (o["local_state"], o["local_share"]) for o in fetched_stream["offers"]}
    assert states == {
        18001: ("active", 25),
        18002: ("active", 25),
        18003: ("removed", 0),
        18004: ("removed", 0),
    }

    # 6. Pin 18001 at 25%, bring back 18003 -> 38%, 37%, 25%, then push
    assert client.post(f"/api/campaigns/{cid}/streams/{sid}/offers/18001/toggle-pin").status_code == 200
    restored = client.post(f"/api/campaigns/{cid}/streams/{sid}/offers/18003/bring-back").json()
    assert restored["is_dirty"] is True
    assert restored["active_share_sum"] == 100
    active_map = {o["offer_id"]: o["local_share"] for o in restored["offers"] if o["local_state"] == "active"}
    assert active_map[18001] == 25
    assert sorted([active_map[18002], active_map[18003]]) == [37, 38]

    final_push = client.post(f"/api/campaigns/{cid}/streams/{sid}/push").json()
    assert final_push["is_dirty"] is False
    kt_final_map = {o["offer_id"]: o["share"] for o in kt_stream["offers"]}
    assert kt_final_map == active_map


def test_cancel_restores_removed_offer_and_manual_share_endpoints(
    client: TestClient,
    fake_kt: InMemoryFakeKeitaroClient,
) -> None:
    created = client.post(
        "/api/campaigns",
        json={"name": "test_chernoklinov_manual", "geo": "DE", "offer_id": 18001},
    ).json()
    cid = created["keitaro_id"]
    sid = next(s["keitaro_id"] for s in created["streams"] if s["is_offers_stream"])

    client.post(f"/api/campaigns/{cid}/streams/{sid}/offers", json={"offer_id": 18002})
    client.post(f"/api/campaigns/{cid}/streams/{sid}/offers", json={"offer_id": 18003})
    client.post(f"/api/campaigns/{cid}/streams/{sid}/push")

    # Remove 18002 locally -> 50/50 + removed -> then Cancel restores 34/33/33
    rem = client.post(f"/api/campaigns/{cid}/streams/{sid}/offers/18002/remove").json()
    assert rem["is_dirty"] is True
    assert rem["active_offers_count"] == 2

    reverted = client.post(f"/api/campaigns/{cid}/streams/{sid}/cancel").json()
    assert reverted["is_dirty"] is False
    assert reverted["active_offers_count"] == 3
    assert reverted["active_share_sum"] == 100

    # Manual share edit on 18001 to 70% -> 18002 and 18003 become 15% each
    manual = client.put(
        f"/api/campaigns/{cid}/streams/{sid}/offers/18001/share",
        json={"share": 70, "pin": True},
    ).json()
    shares = {o["offer_id"]: (o["local_share"], o["is_pinned"]) for o in manual["offers"]}
    assert shares == {18001: (70, True), 18002: (15, False), 18003: (15, False)}

    # Equalize unpins and spreads evenly
    eq = client.post(f"/api/campaigns/{cid}/streams/{sid}/equalize").json()
    assert eq["active_share_sum"] == 100
    assert all(not o["is_pinned"] for o in eq["offers"])


def test_spa_routes_and_validation_errors(client: TestClient) -> None:
    for path in ("/", "/create", "/campaigns/100"):
        resp = client.get(path)
        assert resp.status_code == 200
        assert "Keitaro Wrapper" in resp.text

    bad_geo = client.post(
        "/api/campaigns",
        json={"name": "test_chernoklinov_badgeo", "geo": "INVALID", "offer_id": 18001},
    )
    assert bad_geo.status_code in (400, 422)
