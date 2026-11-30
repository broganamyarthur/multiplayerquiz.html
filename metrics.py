"""Prometheus metrics for the quiz app (US-11).

The app shows these at /metrics. Prometheus collects them every few seconds,
Grafana draws them, and alert rules watch them.

Naming follows Prometheus conventions: a quiz_ prefix, units in the name
(_seconds), and counters shown with _total on the end.
"""
from prometheus_client import Counter, Gauge, Histogram

# --- Web requests: traffic, errors and speed ---

HTTP_REQUESTS = Counter(
    "quiz_http_requests",
    "HTTP requests handled, by method, route and status code",
    ["method", "endpoint", "status"],
)

HTTP_LATENCY = Histogram(
    "quiz_http_request_duration_seconds",
    "Time taken to handle an HTTP request",
    ["endpoint"],
)

# --- Quiz activity ---

GAMES_CREATED = Counter("quiz_games_created", "Multiplayer games created")
GAMES_FINISHED = Counter("quiz_games_finished", "Multiplayer games finished by the host")
ACTIVE_GAMES = Gauge("quiz_active_games", "Multiplayer games created but not yet finished")
PLAYERS_JOINED = Counter("quiz_players_joined", "Players who joined someone else's game")
ANSWERS = Counter("quiz_answers", "Answers submitted in multiplayer games", ["result"])

# --- Security: spotting password guessing on the admin sign-in ---

ADMIN_LOGIN_FAILURES = Counter("quiz_admin_login_failures", "Admin sign-ins with the wrong password")
ADMIN_LOCKOUTS = Counter("quiz_admin_lockouts", "Admin sign-ins refused because of too many failures")
