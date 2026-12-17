import pytest
from fastapi.testclient import TestClient

from src.adapters.repository import SqlAlchemyEventRepository
from src.domain.model import CriteriaWeights
from src.entrypoints.fastapi_app import create_app

USER = {"X-User-Id": "2"}
ADMIN = {"X-User-Id": "1"}


@pytest.fixture
def db_url(tmp_path):
    return f"sqlite:///{tmp_path / 'review.db'}"


@pytest.fixture
def client(db_url):
    with TestClient(create_app(db_url)) as client:
        yield client


def test_preferences_are_immutable():
    weights = CriteriaWeights.default()
    with pytest.raises(TypeError):
        weights.values["price"] = 0


def test_catalog_assets_are_served(client):
    page = client.get("/").text
    for asset in ("style.css", "catalog.js", "app.js"):
        url = f"/static/{asset}"
        assert url in page
        response = client.get(url)
        assert response.status_code == 200
        assert response.content


@pytest.mark.parametrize("value", ["NaN", "Infinity", 1e308])
def test_bad_weights_do_not_break_login(client, db_url, value):
    before = client.get("/api/users").json()
    response = client.put(
        "/api/users/2/preferences",
        headers=USER,
        json={"weights": {"price": value, "cpu_score": value}},
    )
    assert response.status_code in (400, 422)
    with TestClient(create_app(db_url)) as restarted:
        assert restarted.get("/api/users").json() == before


def test_ranking_identity(client):
    assert client.post("/api/rank", json={}).status_code == 401
    assert client.post("/api/rank", headers=USER, json={"user_id": 3}).status_code == 403
    assert client.post("/api/rank", headers=USER, json={}).json()["username"] == "ilya"
    assert client.get("/api/events").json()[0]["username"] == "ilya"


def test_event_failure_rolls_back_command(client, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("journal unavailable")

    before = client.get("/api/laptops").json()
    monkeypatch.setattr(SqlAlchemyEventRepository, "add", fail)
    with pytest.raises(RuntimeError, match="journal unavailable"):
        client.post("/api/laptops", headers=ADMIN, json=before[0])
    assert client.get("/api/laptops").json() == before


def test_empty_catalog_stays_empty(client, db_url):
    for item in client.get("/api/laptops").json():
        assert client.delete(f"/api/laptops/{item['id']}", headers=ADMIN).is_success
    with TestClient(create_app(db_url)) as restarted:
        assert restarted.get("/api/laptops").json() == []
        result = restarted.post("/api/rank", headers=USER, json={}).json()
        assert result["results"] == []
        assert result["pareto_count"] == 0


def test_filtered_ideals_and_pareto(client):
    filters = dict(max_price=160, min_ram_gb=32, min_ssd_gb=1024, max_weight_kg=1.28)
    items = client.get("/api/laptops").json()
    expected = [
        x
        for x in items
        if x["price"] <= 160
        and x["ram_gb"] >= 32
        and x["ssd_gb"] >= 1024
        and x["weight_kg"] <= 1.28
    ]
    result = client.post("/api/rank", headers=USER, json=filters).json()
    assert {r["laptop"]["id"] for r in result["results"]} == {x["id"] for x in expected}
    assert result["ideal_raw_values"]["price"] == min(x["price"] for x in expected)
    assert result["anti_ideal_raw_values"]["price"] == max(x["price"] for x in expected)
    assert result["pareto_count"] == sum(r["is_pareto"] for r in result["results"])
