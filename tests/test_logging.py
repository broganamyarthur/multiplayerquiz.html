"""Tests for US-11: the app writes structured (JSON) logs.

One JSON object per line means Azure Log Analytics can search the fields,
for example every warning for one game.
"""
import json
import logging
import sys

from app import app, socketio
from logging_config import JsonFormatter


def make_record(message="Player %s joined", args=("Bob",), exc_info=None):
    return logging.LogRecord("app", logging.WARNING, __file__, 10, message, args, exc_info)


def last_event(client, name):
    events = [e for e in client.get_received() if e["name"] == name]
    return events[-1]["args"][0] if events else None


# --- The JSON format ---

def test_each_log_line_is_json_with_the_standard_fields():
    entry = json.loads(JsonFormatter().format(make_record()))
    assert entry["level"] == "WARNING"
    assert entry["message"] == "Player Bob joined"
    assert entry["logger"] == "app"
    assert entry["time"].endswith("+00:00")  # always UTC, so times line up across servers


def test_extra_fields_become_json_fields():
    record = make_record()
    record.game_id = "ab12cd34"
    entry = json.loads(JsonFormatter().format(record))
    assert entry["game_id"] == "ab12cd34"


def test_errors_include_the_exception():
    try:
        1 / 0
    except ZeroDivisionError:
        record = make_record(exc_info=sys.exc_info())
    entry = json.loads(JsonFormatter().format(record))
    assert "ZeroDivisionError" in entry["exception"]


def test_the_app_logs_in_json():
    assert any(isinstance(handler.formatter, JsonFormatter) for handler in app.logger.handlers)


# --- What the app logs ---

def test_finishing_a_game_is_logged_with_the_game_id(caplog):
    caplog.set_level(logging.INFO, logger=app.logger.name)
    host = socketio.test_client(app)
    host.emit("create_game", {"player_name": "Alice"})
    created = last_event(host, "game_created")
    host.emit("finish_game", {"game_id": created["game_id"], "player_id": created["player_id"]})
    assert any(r.getMessage() == "Game finished" and getattr(r, "game_id", None) == created["game_id"]
               for r in caplog.records)


def test_admin_lockout_is_logged_as_a_warning_with_the_ip(caplog):
    caplog.set_level(logging.INFO, logger=app.logger.name)
    client = app.test_client()
    attacker = {"REMOTE_ADDR": "198.51.100.9"}
    for _ in range(6):
        client.post("/api/login", json={"password": "wrong"}, environ_base=attacker)
    assert any(r.levelname == "WARNING" and r.getMessage() == "Admin sign-in locked out"
               and getattr(r, "ip", None) == "198.51.100.9" for r in caplog.records)
