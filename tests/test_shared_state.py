"""Tests for US-09: game state and sign-in lockouts shared through Redis.

With two copies (replicas) of the app, each copy has its own memory. Players in the
same game can be connected to different copies, so the game has to live somewhere
both can see: Redis. Every test runs twice, once with the in-memory store (one copy,
local development) and once with Redis. fakeredis stands in for a real Redis server.
"""
import fakeredis
import pytest

from app import app, Game
from game_store import MemoryGameStore, MemoryLoginAttempts, RedisGameStore, RedisLoginAttempts


def new_game(game_id="game0001"):
    with app.app_context():
        game = Game(game_id)
    game.add_player("host-id", "Alice")
    return game


@pytest.fixture(params=["memory", "redis"])
def store(request):
    if request.param == "memory":
        return MemoryGameStore()
    return RedisGameStore(fakeredis.FakeRedis(), Game.from_dict)


@pytest.fixture(params=["memory", "redis"])
def attempts(request):
    if request.param == "memory":
        return MemoryLoginAttempts(max_failures=3, window_seconds=60)
    return RedisLoginAttempts(fakeredis.FakeRedis(), max_failures=3, window_seconds=60)


# --- Saving a game and getting it back ---

def test_a_saved_game_comes_back_the_same(store):
    game = new_game()
    game.add_player("guest-id", "Bob")
    game.submit_answer("guest-id", 0, "anything")
    game.award_colouring_bonus("guest-id", 0)
    store.save(game)

    loaded = store.get("game0001")
    assert loaded.players == game.players
    assert loaded.host_id == "host-id"
    assert loaded.questions == game.questions
    assert loaded.colouring_bonuses == {"guest-id": {0}}


def test_question_numbers_stay_numbers(store):
    # JSON turns dictionary keys into text, which would break "first answer stands".
    game = new_game()
    game.submit_answer("host-id", 0, "anything")
    store.save(game)
    loaded = store.get("game0001")
    assert 0 in loaded.players["host-id"]["answers"]
    assert loaded.submit_answer("host-id", 0, "again") is False


def test_an_unknown_game_is_none(store):
    assert store.get("nope") is None


# --- Changing a game ---

def test_update_saves_the_change_and_returns_the_result(store):
    store.save(new_game())
    game, accepted = store.update("game0001", lambda g: g.submit_answer("host-id", 0, "x"))
    assert accepted is True
    assert 0 in store.get("game0001").players["host-id"]["answers"]
    assert 0 in game.players["host-id"]["answers"]


def test_update_on_an_unknown_game_returns_none(store):
    assert store.update("nope", lambda g: True) == (None, None)


def test_active_games_are_counted(store):
    finished = new_game("game0002")
    finished.finished = True
    store.save(new_game("game0001"))
    store.save(finished)
    assert store.active_count() == 1


# --- Two copies of the app (only possible with Redis) ---

def test_a_game_made_on_one_copy_can_be_joined_on_the_other():
    server = fakeredis.FakeServer()
    copy_a = RedisGameStore(fakeredis.FakeRedis(server=server), Game.from_dict)
    copy_b = RedisGameStore(fakeredis.FakeRedis(server=server), Game.from_dict)

    copy_a.save(new_game())
    copy_b.update("game0001", lambda g: g.add_player("guest-id", "Bob"))

    assert set(copy_a.get("game0001").players) == {"host-id", "guest-id"}


def test_games_in_redis_expire_so_old_ones_are_cleaned_up():
    client = fakeredis.FakeRedis()
    RedisGameStore(client, Game.from_dict).save(new_game())
    assert 0 < client.ttl("quiz:game:game0001") <= 12 * 60 * 60


# --- Admin sign-in lockouts ---

def test_locked_out_after_too_many_failures(attempts):
    for _ in range(2):
        attempts.record_failure("203.0.113.1")
    assert attempts.is_locked_out("203.0.113.1") is False
    attempts.record_failure("203.0.113.1")
    assert attempts.is_locked_out("203.0.113.1") is True


def test_lockouts_are_per_ip_address(attempts):
    for _ in range(3):
        attempts.record_failure("203.0.113.1")
    assert attempts.is_locked_out("203.0.113.2") is False


def test_signing_in_successfully_clears_failures(attempts):
    for _ in range(2):
        attempts.record_failure("203.0.113.1")
    attempts.clear("203.0.113.1")
    attempts.record_failure("203.0.113.1")
    assert attempts.is_locked_out("203.0.113.1") is False


def test_lockout_is_shared_between_copies():
    # Otherwise an attacker could get 5 guesses on each copy.
    server = fakeredis.FakeServer()
    copy_a = RedisLoginAttempts(fakeredis.FakeRedis(server=server), max_failures=3, window_seconds=60)
    copy_b = RedisLoginAttempts(fakeredis.FakeRedis(server=server), max_failures=3, window_seconds=60)
    for _ in range(3):
        copy_a.record_failure("203.0.113.1")
    assert copy_b.is_locked_out("203.0.113.1") is True
