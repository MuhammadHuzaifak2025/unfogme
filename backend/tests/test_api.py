import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app
from tests.fakes import FakeConnector, fake_session

AUTH = {"Authorization": "Bearer secret"}


@pytest.fixture
def client():
    app = create_app("secret", 1234, session=fake_session(), connectors={"fake": FakeConnector()})
    with TestClient(app, base_url="http://127.0.0.1:1234") as client:
        yield client


def test_health(client):
    body = client.get("/health", headers=AUTH).json()
    assert body["state"] == "idle"
    assert set(body["components"]) == {"audio", "stt", "rg", "git"}


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {**AUTH, "Host": "evil.example"}],
)
def test_rejects(client, headers):
    assert client.get("/health", headers=headers).status_code == 401


def test_events_sends_state(client):
    with client.websocket_connect("ws://127.0.0.1:1234/events", headers={**AUTH, "Host": "127.0.0.1:1234"}) as ws:
        assert ws.receive_json()["data"] == {"state": "idle"}


def test_events_rejects_without_token(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("ws://127.0.0.1:1234/events"):
            pass


def test_session_controls_and_transcript(client):
    with client.websocket_connect(
        "ws://127.0.0.1:1234/events", headers={**AUTH, "Host": "127.0.0.1:1234"}
    ) as ws:
        ws.receive_json()
        assert client.post("/session/start", headers=AUTH).status_code == 204
        seen = []
        while {"type": "state", "data": {"state": "listening"}} not in seen:
            event = ws.receive_json()
            seen.append({"type": event["type"], "data": event["data"]})
    assert client.get("/transcript", headers=AUTH).json() == {"segments": []}
    assert client.get("/transcript?seconds=500", headers=AUTH).status_code == 422
    assert client.post("/session/stop", headers=AUTH).status_code == 204


def test_nothing_is_selected_until_the_user_chooses(client):
    assert client.get("/config", headers=AUTH).json()["provider"] is None
    assert [c["id"] for c in client.get("/connectors", headers=AUTH).json()] == ["fake"]
    listed = client.get("/connectors/fake/models", headers=AUTH).json()
    assert listed == {"models": ["small", "large"], "efforts": {"small": ["low", "high"]}}

    choose = lambda **body: client.put("/config", headers=AUTH, json=body).status_code
    assert choose(provider="nope", model="small") == 422
    assert choose(provider="fake", model="--dangerous") == 422
    assert client.get("/config", headers=AUTH).json()["model"] is None

    assert choose(provider="fake", model="small") == 204
    config = client.get("/config", headers=AUTH).json()
    assert (config["provider"], config["model"]) == ("fake", "small")


def test_effort_and_speech_model_can_be_chosen(client):
    put = lambda **body: client.put("/config", headers=AUTH, json=body).status_code
    assert put(provider="fake", model="small", effort="high") == 204
    assert put(speech_model="small.en") == 204
    assert put(speech_model="large-v3") == 422  # too slow to offer
    config = client.get("/config", headers=AUTH).json()
    assert (config["effort"], config["speech_model"], config["model"]) == ("high", "small.en", "small")
