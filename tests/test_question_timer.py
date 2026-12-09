"""Tests for US-13: a question timer behind a feature flag.

FEATURE_QUESTION_TIMER turns the timer on or off, and QUESTION_TIMER_SECONDS sets its
length (15 by default, as the UAT players asked). Each game reads the flag when it is
created, so turning it off takes effect from the next game, with no code redeploy.

The server keeps the time, so every player gets the same countdown and an answer
sent after time is up is refused, whatever the player's own page says.
"""
import pytest

import app as quiz
from app import app, socketio, Game


@pytest.fixture
def clock(monkeypatch):
    """A clock the test controls: clock["now"] is the time the app sees."""
    current = {"now": 1_000_000.0}
    monkeypatch.setattr(quiz, "now", lambda: current["now"])
    return current


@pytest.fixture
def timer_on(monkeypatch):
    monkeypatch.setenv("FEATURE_QUESTION_TIMER", "true")
    monkeypatch.setenv("QUESTION_TIMER_SECONDS", "20")


@pytest.fixture
def timer_off(monkeypatch):
    monkeypatch.setenv("FEATURE_QUESTION_TIMER", "false")


def new_game():
    with app.app_context():
        game = Game("timer-game")
    game.add_player("host", "Alice")
    game.add_player("guest", "Bob")
    return game


def last_event(client, name):
    events = [e for e in client.get_received() if e["name"] == name]
    return events[-1]["args"][0] if events else None


def started_game_with_two_players():
    """Alice hosts, Bob joins, Alice starts. Returns (host client, guest client, game id, host id)."""
    host = socketio.test_client(app)
    host.emit("create_game", {"player_name": "Alice"})
    created = last_event(host, "game_created")
    guest = socketio.test_client(app)
    guest.emit("join_game", {"game_id": created["game_id"], "player_name": "Bob"})
    host.emit("start_game", {"game_id": created["game_id"], "player_id": created["player_id"]})
    return host, guest, created["game_id"], created["player_id"]


# --- Flag off: the game behaves as it did before ---

def test_with_the_flag_off_there_is_no_timer(timer_off):
    assert new_game().timer_seconds is None


def test_with_the_flag_off_late_answers_still_count(timer_off, clock):
    game = new_game()
    game.start_question_clock()
    clock["now"] += 3600
    assert game.submit_answer("guest", 0, "anything") is True


def test_with_the_flag_off_players_are_told_there_is_no_timer(timer_off):
    host, guest, _, _ = started_game_with_two_players()
    assert last_event(guest, "game_started")["timer_seconds"] is None


# --- Flag on: the same countdown for everyone, closing at zero ---

def test_with_the_flag_on_the_game_uses_the_set_length(timer_on):
    assert new_game().timer_seconds == 20


def test_the_timer_is_15_seconds_unless_set(monkeypatch):
    monkeypatch.setenv("FEATURE_QUESTION_TIMER", "true")
    monkeypatch.delenv("QUESTION_TIMER_SECONDS", raising=False)
    assert new_game().timer_seconds == 15


@pytest.mark.parametrize("bad_value", ["abc", "0", "-5", "100000"])
def test_a_bad_timer_length_falls_back_to_15(monkeypatch, bad_value):
    monkeypatch.setenv("FEATURE_QUESTION_TIMER", "true")
    monkeypatch.setenv("QUESTION_TIMER_SECONDS", bad_value)
    assert new_game().timer_seconds == 15


def test_answers_in_time_are_accepted(timer_on, clock):
    game = new_game()
    game.start_question_clock()
    clock["now"] += 19
    assert game.submit_answer("guest", 0, "anything") is True


def test_answers_after_time_is_up_are_refused(timer_on, clock):
    game = new_game()
    game.start_question_clock()
    clock["now"] += 22  # 20 seconds, plus 1 second allowed for the network, has passed
    assert game.submit_answer("guest", 0, "anything") is False


def test_colouring_after_time_is_up_earns_nothing(timer_on, clock):
    game = new_game()
    game.start_question_clock()
    clock["now"] += 22
    assert game.award_colouring_bonus("guest", 0) is False


def test_the_clock_restarts_on_the_next_question(timer_on, clock):
    game = new_game()
    game.start_question_clock()
    clock["now"] += 30
    game.next_question("host")
    assert game.time_left() == 20
    assert game.submit_answer("guest", 1, "anything") is True


def test_every_player_gets_the_same_countdown(timer_on, clock):
    host, guest, game_id, host_id = started_game_with_two_players()
    assert last_event(host, "game_started")["timer_seconds"] == 20
    assert last_event(guest, "game_started")["timer_seconds"] == 20

    clock["now"] += 5
    host.emit("next_question", {"game_id": game_id, "player_id": host_id})
    assert last_event(host, "show_question")["time_left"] == 20
    assert last_event(guest, "show_question")["time_left"] == 20


def test_the_quiz_page_shows_the_time_left(timer_on, clock):
    host, guest, game_id, _ = started_game_with_two_players()
    clock["now"] += 8
    page = app.test_client().get(f"/multiplayer_quiz/{game_id}").get_data(as_text=True)
    assert "const timerSeconds = 20;" in page
    assert "const startTimeLeft = 12;" in page


# --- Turning it off in production ---

def test_turning_the_flag_off_removes_the_timer_from_the_next_game(monkeypatch):
    monkeypatch.setenv("FEATURE_QUESTION_TIMER", "true")
    game_in_progress = new_game()
    monkeypatch.setenv("FEATURE_QUESTION_TIMER", "false")
    next_game = new_game()
    assert game_in_progress.timer_seconds == 15  # a game already running keeps its timer
    assert next_game.timer_seconds is None


def test_the_timer_survives_being_saved_in_redis(timer_on, clock):
    game = new_game()
    game.start_question_clock()
    loaded = Game.from_dict(game.to_dict())
    assert loaded.timer_seconds == 20
    assert loaded.time_left() == 20
