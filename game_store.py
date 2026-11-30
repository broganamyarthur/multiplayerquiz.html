"""Where multiplayer games and admin sign-in failures are kept (US-09).

With one copy of the app, keeping them in memory is fine. With two or more copies
(replicas), players in the same game can be connected to different copies, so the
state must be shared: it goes in Redis instead.

create_stores() picks Redis when REDIS_URL is set, and memory otherwise.
"""
import json
import threading
import time
import uuid

GAME_KEY = "quiz:game:{}"
GAME_LIFETIME_SECONDS = 12 * 60 * 60  # games are deleted from Redis after 12 hours


class GameStoreBase:
    """Lets the store be used like a dictionary too, e.g. games[game_id]."""

    def __getitem__(self, game_id):
        game = self.get(game_id)
        if game is None:
            raise KeyError(game_id)
        return game

    def __setitem__(self, game_id, game):
        self.save(game)

    def __contains__(self, game_id):
        return self.get(game_id) is not None

    def pop(self, game_id, default=None):
        game = self.get(game_id)
        self.delete(game_id)
        return game if game is not None else default


class MemoryGameStore(GameStoreBase):
    """Games kept in this copy's memory. For local development and tests."""

    def __init__(self):
        self._games = {}
        self._lock = threading.Lock()  # stops two players' answers changing a game at once

    def get(self, game_id):
        return self._games.get(game_id)

    def save(self, game):
        self._games[game.game_id] = game

    def delete(self, game_id):
        self._games.pop(game_id, None)

    def update(self, game_id, change):
        """Run change(game) safely. Returns (game, what change returned), or (None, None)."""
        with self._lock:
            game = self._games.get(game_id)
            if game is None:
                return None, None
            return game, change(game)

    def active_count(self):
        return sum(1 for game in list(self._games.values()) if not game.finished)


class RedisGameStore(GameStoreBase):
    """Games kept in Redis as JSON, so every copy of the app sees the same games."""

    def __init__(self, client, load_game):
        self.client = client
        self.load_game = load_game  # turns a saved dictionary back into a Game

    def _key(self, game_id):
        return GAME_KEY.format(game_id)

    def _from_json(self, raw):
        return self.load_game(json.loads(raw))

    def get(self, game_id):
        raw = self.client.get(self._key(game_id))
        return None if raw is None else self._from_json(raw)

    def save(self, game):
        self.client.set(self._key(game.game_id), json.dumps(game.to_dict()), ex=GAME_LIFETIME_SECONDS)

    def delete(self, game_id):
        self.client.delete(self._key(game_id))

    def update(self, game_id, change):
        """Load, change and save a game in one step.

        WATCH makes Redis reject the save if another copy changed the game in the
        meantime; redis-py then runs attempt() again with the newer game.
        """
        key = self._key(game_id)

        def attempt(pipe):
            raw = pipe.get(key)
            if raw is None:
                return None, None
            game = self._from_json(raw)
            result = change(game)
            pipe.multi()
            pipe.set(key, json.dumps(game.to_dict()), ex=GAME_LIFETIME_SECONDS)
            return game, result

        return self.client.transaction(attempt, key, value_from_callable=True)

    def active_count(self):
        count = 0
        for key in self.client.scan_iter(match=GAME_KEY.format("*")):
            game = self.get(key.decode().rsplit(":", 1)[-1])
            if game is not None and not game.finished:
                count += 1
        return count


class MemoryLoginAttempts:
    """Recent failed admin sign-ins per IP address, in this copy's memory."""

    def __init__(self, max_failures, window_seconds):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures = {}  # IP address -> times of recent failures

    def _recent(self, ip):
        recent = [t for t in self._failures.get(ip, []) if time.time() - t < self.window_seconds]
        self._failures[ip] = recent
        return recent

    def is_locked_out(self, ip):
        return len(self._recent(ip)) >= self.max_failures

    def record_failure(self, ip):
        self._recent(ip).append(time.time())

    def clear(self, ip):
        self._failures.pop(ip, None)


class RedisLoginAttempts:
    """Recent failed admin sign-ins per IP address, shared through Redis.

    Each IP has a sorted set of failure times. Old times are removed before counting,
    so it is a sliding 15-minute window, the same as the memory version.
    """

    def __init__(self, client, max_failures, window_seconds):
        self.client = client
        self.max_failures = max_failures
        self.window_seconds = window_seconds

    def _key(self, ip):
        return f"quiz:login_failures:{ip}"

    def is_locked_out(self, ip):
        key = self._key(ip)
        self.client.zremrangebyscore(key, 0, time.time() - self.window_seconds)
        return self.client.zcard(key) >= self.max_failures

    def record_failure(self, ip):
        key = self._key(ip)
        now = time.time()
        pipe = self.client.pipeline()
        pipe.zadd(key, {f"{now}:{uuid.uuid4().hex}": now})  # unique name, scored by time
        pipe.expire(key, self.window_seconds)
        pipe.execute()

    def clear(self, ip):
        self.client.delete(self._key(ip))


def create_stores(redis_url, load_game, max_failures, window_seconds):
    """Return (games, login_attempts): Redis-backed if redis_url is set, otherwise in memory."""
    if not redis_url:
        return MemoryGameStore(), MemoryLoginAttempts(max_failures, window_seconds)
    import redis  # only needed when Redis is used
    client = redis.Redis.from_url(redis_url)
    return (RedisGameStore(client, load_game),
            RedisLoginAttempts(client, max_failures, window_seconds))
