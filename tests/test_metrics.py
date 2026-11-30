"""Tests for US-11: the app exposes Prometheus metrics at /metrics.

Metrics only ever go up during a test run, so each test reads a value
before and after, and checks the difference.
"""
from prometheus_client import REGISTRY

from app import app, socketio
from conftest import TEST_ADMIN_PASSWORD


def metric(name, **labels):
    """Current value of one metric (0 if it has not been recorded yet)."""
    return REGISTRY.get_sample_value(name, labels) or 0.0


def last_event(client, name):
    events = [e for e in client.get_received() if e["name"] == name]
    return events[-1]["args"][0] if events else None


def create_game():
    host = socketio.test_client(app)
    host.emit("create_game", {"player_name": "Alice"})
    return host, last_event(host, "game_created")


# --- The /metrics page ---

def test_metrics_page_is_in_prometheus_format(monkeypatch):
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    response = app.test_client().get("/metrics")
    assert response.status_code == 200
    assert response.content_type.startswith("text/plain")
    assert b"quiz_http_requests_total" in response.data


def test_metrics_page_needs_the_token_when_one_is_set(monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "test-token")
    client = app.test_client()
    assert client.get("/metrics").status_code == 401
    wrong = {"Authorization": "Bearer wrong-token"}
    assert client.get("/metrics", headers=wrong).status_code == 401
    right = {"Authorization": "Bearer test-token"}
    assert client.get("/metrics", headers=right).status_code == 200


# --- HTTP requests ---

def test_requests_are_counted_by_route_and_status():
    labels = {"method": "GET", "endpoint": "/healthz", "status": "200"}
    before = metric("quiz_http_requests_total", **labels)
    app.test_client().get("/healthz")
    assert metric("quiz_http_requests_total", **labels) == before + 1


def test_pages_with_a_game_code_are_counted_as_one_route():
    # Otherwise every game would add new labels, and Prometheus would fill up.
    labels = {"method": "GET", "endpoint": "/lobby/<game_id>", "status": "200"}
    before = metric("quiz_http_requests_total", **labels)
    client = app.test_client()
    client.get("/lobby/aaaa1111")
    client.get("/lobby/bbbb2222")
    assert metric("quiz_http_requests_total", **labels) == before + 2


def test_unknown_pages_are_counted_together():
    labels = {"method": "GET", "endpoint": "unmatched", "status": "404"}
    before = metric("quiz_http_requests_total", **labels)
    app.test_client().get("/no-such-page-12345")
    assert metric("quiz_http_requests_total", **labels) == before + 1


def test_request_time_is_recorded():
    name = "quiz_http_request_duration_seconds_count"
    before = metric(name, endpoint="/healthz")
    app.test_client().get("/healthz")
    assert metric(name, endpoint="/healthz") == before + 1


# --- Games ---

def test_creating_a_game_is_counted():
    before_created = metric("quiz_games_created_total")
    before_active = metric("quiz_active_games")
    create_game()
    assert metric("quiz_games_created_total") == before_created + 1
    assert metric("quiz_active_games") == before_active + 1


def test_finishing_a_game_is_counted():
    host, created = create_game()
    before_finished = metric("quiz_games_finished_total")
    before_active = metric("quiz_active_games")
    host.emit("finish_game", {"game_id": created["game_id"], "player_id": created["player_id"]})
    assert metric("quiz_games_finished_total") == before_finished + 1
    assert metric("quiz_active_games") == before_active - 1


def test_players_joining_are_counted():
    host, created = create_game()
    before = metric("quiz_players_joined_total")
    guest = socketio.test_client(app)
    guest.emit("join_game", {"game_id": created["game_id"], "player_name": "Bob"})
    assert metric("quiz_players_joined_total") == before + 1


def test_answers_are_counted_as_accepted_or_rejected():
    host, created = create_game()
    answer = {"game_id": created["game_id"], "player_id": created["player_id"],
              "question_index": 0, "answer": "anything"}
    before_accepted = metric("quiz_answers_total", result="accepted")
    before_rejected = metric("quiz_answers_total", result="rejected")
    host.emit("submit_answer", answer)
    host.emit("submit_answer", answer)  # second answer to the same question is rejected
    assert metric("quiz_answers_total", result="accepted") == before_accepted + 1
    assert metric("quiz_answers_total", result="rejected") == before_rejected + 1


# --- Admin sign-in (useful for spotting password guessing) ---

def test_failed_sign_ins_and_lockouts_are_counted():
    client = app.test_client()
    attacker = {"REMOTE_ADDR": "198.51.100.7"}
    before_failures = metric("quiz_admin_login_failures_total")
    before_lockouts = metric("quiz_admin_lockouts_total")
    for _ in range(5):
        client.post("/api/login", json={"password": "wrong"}, environ_base=attacker)
    client.post("/api/login", json={"password": TEST_ADMIN_PASSWORD}, environ_base=attacker)
    assert metric("quiz_admin_login_failures_total") == before_failures + 5
    assert metric("quiz_admin_lockouts_total") == before_lockouts + 1
