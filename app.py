from flask import Flask, Response, g, render_template, request, jsonify, redirect, session
from flask_socketio import SocketIO, emit, join_room, leave_room
import uuid
import random
import os
import secrets
import math
import time
from datetime import timedelta
from functools import wraps
from urllib.parse import urlparse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from werkzeug.security import check_password_hash
import metrics
from logging_config import configure_logging
from game_store import create_stores
from sqlalchemy import text
from models import db, Question

app = Flask(__name__)
configure_logging(app)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///quiz.db')
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=2)
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true'
db.init_app(app)

# Configure for production
@app.before_request
def before_request():
    if request.headers.get('X-Forwarded-Proto') == 'https':
        request.environ['wsgi.url_scheme'] = 'https'
    g.request_started = time.perf_counter()


@app.after_request
def record_request_metrics(response):
    """Count every HTTP request and how long it took, for Prometheus."""
    # Use the route pattern (/lobby/<game_id>), not the real path (/lobby/ab12cd34),
    # so each game doesn't create a new set of metrics.
    endpoint = request.url_rule.rule if request.url_rule else "unmatched"
    metrics.HTTP_REQUESTS.labels(request.method, endpoint, str(response.status_code)).inc()
    started = g.get("request_started")
    if started is not None:
        metrics.HTTP_LATENCY.labels(endpoint).observe(time.perf_counter() - started)
    return response

allowed_origins = os.environ.get('ALLOWED_ORIGINS')
# With more than one copy of the app, Socket.IO passes messages between copies through
# Redis, so a message sent on one copy reaches players connected to the other.
REDIS_URL = os.environ.get('REDIS_URL')
socketio = SocketIO(
    app,
    cors_allowed_origins=allowed_origins.split(',') if allowed_origins else None,
    async_mode='threading',
    message_queue=REDIS_URL,
)

from questions_seed import questions
SEED_LOCK_ID = 4207  # any fixed number; both copies of the app must use the same one


def seed_database():
    """Create the tables and add the starting questions if the table is empty.

    When two copies of the app start at the same time, both could find the table empty
    and add every question twice. On PostgreSQL, a lock makes the second copy wait
    until the first has finished; the lock is released by the commit at the end.
    """
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": SEED_LOCK_ID})
    db.create_all()
    if Question.query.count() == 0:
        for q in questions:
            db.session.add(Question(
                text=q["question"],
                options=q["options"],
                answer=q["answer"],
                image=q["image"],
            ))
    db.session.commit()


with app.app_context():
    seed_database()


   

def load_questions():
    """Return all questions from the database, in the format the templates expect."""
    return [
        {"question": q.text, "options": q.options, "answer": q.answer, "image": q.image}
        for q in Question.query.order_by(Question.id).all()
    ]
MAX_NAME_LENGTH = 20


def clean_player_name(name):
    """Trim a player's display name, cap its length, and fall back to "Player" if blank."""
    if not isinstance(name, str):
        return "Player"
    name = name.strip()[:MAX_NAME_LENGTH]
    return name or "Player"


def rank_players(players):
    """Sort players by score, highest first. Players with the same score share a rank (1, 1, 3).

    Returns only names, scores and ranks, so player IDs aren't shown on the results page.
    """
    ordered = sorted(players.values(), key=lambda p: (-p["score"], p["name"].lower()))
    ranked = []
    for position, player in enumerate(ordered, start=1):
        if ranked and player["score"] == ranked[-1]["score"]:
            rank = ranked[-1]["rank"]
        else:
            rank = position
        ranked.append({"name": player["name"], "score": player["score"], "rank": rank})
    return ranked


def now():
    """The current time in seconds. A function, so tests can control the clock."""
    return time.time()


DEFAULT_TIMER_SECONDS = 15   # the length UAT players asked for
TIMER_GRACE_SECONDS = 1      # allows for an answer still travelling over the network at zero


def question_timer_seconds():
    """The question timer length if FEATURE_QUESTION_TIMER is on, otherwise None (US-13).

    Read each time a game is created, so changing the setting in Azure affects the next
    game without redeploying any code. A missing or silly length falls back to 15.
    """
    if os.environ.get("FEATURE_QUESTION_TIMER", "false").lower() != "true":
        return None
    try:
        seconds = int(os.environ.get("QUESTION_TIMER_SECONDS", DEFAULT_TIMER_SECONDS))
    except ValueError:
        return DEFAULT_TIMER_SECONDS
    return seconds if 5 <= seconds <= 300 else DEFAULT_TIMER_SECONDS


class Game:
    def __init__(self, game_id):
        self.game_id = game_id
        self.players = {}
        self.current_question = 0
        self.started = False
        self.finished = False
        self.questions = load_questions()
        self.colouring_bonuses = {}  # player ID -> question numbers already given a bonus
        self.host_id = None  # the first player to join; only they can control the game
        self.timer_seconds = question_timer_seconds()  # None = no timer (feature flag off)
        self.question_started_at = None  # when the current question was shown
    
    def to_dict(self):
        """Everything needed to save the game (in Redis) and rebuild it later."""
        return {
            "game_id": self.game_id,
            "players": self.players,
            "current_question": self.current_question,
            "started": self.started,
            "finished": self.finished,
            "questions": self.questions,
            "colouring_bonuses": {pid: sorted(done) for pid, done in self.colouring_bonuses.items()},
            "host_id": self.host_id,
            "timer_seconds": self.timer_seconds,
            "question_started_at": self.question_started_at,
        }

    @classmethod
    def from_dict(cls, data):
        """Rebuild a game saved with to_dict, without reloading questions from the database."""
        game = cls.__new__(cls)
        game.game_id = data["game_id"]
        game.players = data["players"]
        # JSON stores dictionary keys as text, so turn question numbers back into numbers.
        for player in game.players.values():
            player["answers"] = {int(q): a for q, a in player["answers"].items()}
        game.current_question = data["current_question"]
        game.started = data["started"]
        game.finished = data["finished"]
        game.questions = data["questions"]
        game.colouring_bonuses = {pid: set(done) for pid, done in data["colouring_bonuses"].items()}
        game.host_id = data["host_id"]
        # .get(), so games saved before the timer existed still load.
        game.timer_seconds = data.get("timer_seconds")
        game.question_started_at = data.get("question_started_at")
        return game

    def add_player(self, player_id, player_name):
        if self.host_id is None:
            self.host_id = player_id
        self.players[player_id] = {
            "name": clean_player_name(player_name),
            "score": 0,
            "answers": {}
        }
    
    def is_valid_question_index(self, question_index):
        """True if question_index is a whole number pointing at a real question."""
        return (
            isinstance(question_index, int)
            and not isinstance(question_index, bool)
            and 0 <= question_index < len(self.questions)
        )

    def find_player(self, player_id, question_index, action):
        """Return the player if the player and question number are valid, otherwise log and return None."""
        player = self.players.get(player_id)
        if player is None:
            app.logger.warning("Rejected %s from unknown player", action,
                               extra={"game_id": self.game_id, "action": action})
            return None
        if not self.is_valid_question_index(question_index):
            app.logger.warning("Rejected %s with invalid question index %r", action, question_index,
                               extra={"game_id": self.game_id, "action": action})
            return None
        if question_index != self.current_question:
            app.logger.info("Rejected %s for closed question %s", action, question_index,
                            extra={"game_id": self.game_id, "action": action})
            return None
        if self.is_time_up():
            app.logger.info("Rejected %s after time ran out", action,
                            extra={"game_id": self.game_id, "action": action})
            return None
        return player

    def start_question_clock(self):
        """Start the countdown for the current question."""
        self.question_started_at = now()

    def time_left(self):
        """Whole seconds left on the current question, or None if there's no timer."""
        if self.timer_seconds is None or self.question_started_at is None:
            return None
        remaining = self.question_started_at + self.timer_seconds - now()
        return max(0, math.ceil(remaining))

    def is_time_up(self):
        """True once the timer, plus a moment's grace, has run out. Always False with no timer."""
        if self.timer_seconds is None or self.question_started_at is None:
            return False
        return now() > self.question_started_at + self.timer_seconds + TIMER_GRACE_SECONDS

    def is_host(self, player_id):
        """True if this player created the game and so controls it."""
        return player_id is not None and player_id == self.host_id

    def next_question(self, player_id):
        """Move everyone to the next question. Only the host can, and not past the last one."""
        if not self.is_host(player_id):
            return False
        if self.current_question + 1 >= len(self.questions):
            return False
        self.current_question += 1
        self.start_question_clock()
        return True

    def answer_count(self):
        """How many players have answered the current question."""
        return sum(1 for p in self.players.values() if self.current_question in p["answers"])

    def submit_answer(self, player_id, question_index, answer):
        """Record a player's first answer to a question. Returns False if rejected."""
        player = self.find_player(player_id, question_index, "answer")
        if player is None:
            return False
        if question_index in player["answers"]:
            return False  # first answer stands
        player["answers"][question_index] = answer
        if answer == self.questions[question_index]["answer"]:
            player["score"] += 1
        return True

    def award_colouring_bonus(self, player_id, question_index):
        """Give 1 bonus point the first time a player colours in the square for a question."""
        player = self.find_player(player_id, question_index, "colouring bonus")
        if player is None:
            return False
        already_given = self.colouring_bonuses.setdefault(player_id, set())
        if question_index in already_given:
            return False  # only one bonus per question
        already_given.add(question_index)
        player["score"] += 1
        return True

MAX_FAILED_LOGINS = 5
LOCKOUT_SECONDS = 15 * 60
# In memory for one copy of the app, or in Redis when REDIS_URL is set (US-09).
games, login_attempts = create_stores(REDIS_URL, Game.from_dict, MAX_FAILED_LOGINS, LOCKOUT_SECONDS)
# Worked out each time Prometheus asks, so it is always up to date.
metrics.ACTIVE_GAMES.set_function(games.active_count)


@app.route("/")
def home():
    return render_template("index.html")

@app.route("/admin")
def admin_page():
    """Question bank admin page. Questions load from the API after sign-in."""
    return render_template("admin.html")    

@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.route("/metrics")
def metrics_page():
    """Metrics for Prometheus. If METRICS_TOKEN is set, Prometheus must send it as a bearer token."""
    token = os.environ.get("METRICS_TOKEN")
    if token:
        sent = request.headers.get("Authorization", "")
        if not secrets.compare_digest(sent.encode(), f"Bearer {token}".encode()):
            return jsonify({"error": "Unauthorized"}), 401
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

@app.route("/api/login", methods=["POST"])
def login():
    """Sign in as admin if the password matches the stored hash."""
    ip = request.remote_addr
    if login_attempts.is_locked_out(ip):
        metrics.ADMIN_LOCKOUTS.inc()
        # The IP is kept so a security investigation can see where guessing came from.
        app.logger.warning("Admin sign-in locked out", extra={"ip": ip})
        return jsonify({"error": "Too many failed attempts. Try again later."}), 429
    data = request.get_json(silent=True) or {}
    password = str(data.get("password", ""))
    password_hash = os.environ.get("ADMIN_PASSWORD_HASH")
    if not password_hash or not check_password_hash(password_hash, password):
        login_attempts.record_failure(ip)
        metrics.ADMIN_LOGIN_FAILURES.inc()
        app.logger.info("Admin sign-in failed")
        return jsonify({"error": "Incorrect password"}), 401
    login_attempts.clear(ip)
    session.clear()
    session["is_admin"] = True
    session.permanent = True
    return jsonify({"status": "signed in"})


@app.route("/api/logout", methods=["POST"])
def logout():
    """Sign out by clearing the session."""
    session.clear()
    return jsonify({"status": "signed out"})

def admin_required(view):
    """Refuse the request with 401 unless the user is signed in as admin."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"error": "Admin sign-in required"}), 401
        return view(*args, **kwargs)
    return wrapper

@app.route("/api/questions", methods=["GET"])
@admin_required
def list_questions():
    """Return questions, optionally filtered by ?search= keyword and ?category=."""
    query = Question.query
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    if search:
        query = query.filter(Question.text.ilike(f"%{search}%"))
    if category:
        query = query.filter(Question.category == category)
    return jsonify([q.to_dict() for q in query.order_by(Question.id).all()])

@app.route("/api/questions/<int:question_id>", methods=["GET"])
@admin_required
def get_question(question_id):
    """Return one question, or 404 if it doesn't exist."""
    question = db.get_or_404(Question, question_id)
    return jsonify(question.to_dict())

MAX_IMAGE_LINK_LENGTH = 500


def image_link_error(image):
    """Return an error message if an image link isn't allowed, otherwise None.

    The link is shown to every player, so only https:// links to a real website are
    accepted. That rules out javascript: and data: links, and http:// links that
    browsers would warn about on an https page.
    """
    if image in (None, ""):
        return None  # no image is fine
    if not isinstance(image, str) or len(image) > MAX_IMAGE_LINK_LENGTH:
        return f"Image must be an https:// link of up to {MAX_IMAGE_LINK_LENGTH} characters"
    link = urlparse(image.strip())
    if link.scheme != "https" or not link.netloc:
        return "Image must be an https:// link"
    return None


def validate_question(data):
    """Return an error message if the question data is invalid, otherwise None."""
    if not isinstance(data, dict):
        return "Request body must be JSON"
    text = (data.get("text") or "").strip()
    options = data.get("options")
    answer = data.get("answer")
    if not text:
        return "Question text is required"
    if not isinstance(options, list) or len(options) < 2:
        return "At least 2 options are required"
    if not all(isinstance(option, str) and option.strip() for option in options):
        return "Every option must be some text"
    # Compare ignoring capitals and spaces, so "Pig" and "pig " count as the same.
    if len({option.strip().lower() for option in options}) < len(options):
        return "Each option must be different"
    if answer not in options:
        return "The answer must be one of the options"
    return image_link_error(data.get("image"))


@app.route("/api/questions", methods=["POST"])
@admin_required
def create_question():
    """Add a new question to the question bank."""
    data = request.get_json(silent=True)
    error = validate_question(data)
    if error:
        return jsonify({"error": error}), 400
    question = Question(
        text=data["text"].strip(),
        options=data["options"],
        answer=data["answer"],
        image=(data.get("image") or "").strip() or None,
        category=data.get("category"),
    )
    db.session.add(question)
    db.session.commit()
    return jsonify(question.to_dict()), 201

@app.route("/api/questions/<int:question_id>", methods=["PUT"])
@admin_required
def update_question(question_id):
    """Replace a question's details, after checking they are valid."""
    question = db.get_or_404(Question, question_id)
    data = request.get_json(silent=True)
    error = validate_question(data)
    if error:
        return jsonify({"error": error}), 400
    question.text = data["text"].strip()
    question.options = data["options"]
    question.answer = data["answer"]
    # Only change the image if one was sent, so editing other details can't wipe it.
    # An empty image ("") removes it.
    if "image" in data:
        question.image = (data["image"] or "").strip() or None
    question.category = data.get("category")
    db.session.commit()
    return jsonify(question.to_dict())

@app.route("/api/questions/<int:question_id>", methods=["DELETE"])
@admin_required
def delete_question(question_id):
    """Remove a question from the question bank."""
    question = db.get_or_404(Question, question_id)
    db.session.delete(question)
    db.session.commit()
    return "", 204

@app.route("/quiz")
def quiz():
    return render_template("quiz.html", questions=load_questions())

@app.route("/submit", methods=["POST"])
def submit():
    questions = load_questions()
    score = 0
    for i, q in enumerate(questions):
        user_answer = request.form.get(f"q{i}")
        if user_answer == q["answer"]:
            score += 1

    host_reactions = [
        "Fantastic performance!",
        "Not bad at all!",
        "You can do better — try again!",
        "Impressive knowledge!",
        "A solid effort!"
    ]

    return render_template(
        "result.html",
        score=score,
        total=len(questions),
        host_message=random.choice(host_reactions)    # nosec B311 # picks a cosmetic host message, not used for security
    )

@app.route("/multiplayer")
def multiplayer():
    player_name = request.args.get("name", "Player")
    # Create a new game
    game_id = str(uuid.uuid4())[:8]
    player_id = str(uuid.uuid4())
    
    game = Game(game_id)
    game.add_player(player_id, player_name)
    games.save(game)
    metrics.GAMES_CREATED.inc()
    
    return redirect(f"/lobby/{game_id}")

@app.route("/lobby/<game_id>")
def lobby(game_id):
    return render_template("lobby.html", game_id=game_id)

@app.route("/multiplayer_quiz/<game_id>")
def multiplayer_quiz(game_id):
    game = games.get(game_id)
    if not game:
        return redirect("/")
    return render_template("multiplayer_quiz.html", game_id=game_id, questions=game.questions,
                           host_id=game.host_id, current_question=game.current_question,
                           timer_seconds=game.timer_seconds, time_left=game.time_left())

@app.route("/multiplayer_result/<game_id>")
def multiplayer_result(game_id):
    game = games.get(game_id)
    if not game:
        return redirect("/")
    
    return render_template("multiplayer_result.html", game_id=game_id,
                           ranked=rank_players(game.players))

@socketio.on("create_game")
def on_create_game(data):
    game_id = str(uuid.uuid4())[:8]
    player_name = data.get("player_name", "Player")
    player_id = str(uuid.uuid4())
    
    game = Game(game_id)
    game.add_player(player_id, player_name)
    games.save(game)
    metrics.GAMES_CREATED.inc()
    
    app.logger.info("Game created", extra={"game_id": game_id})
    join_room(game_id)
    emit("game_created", {"game_id": game_id, "player_id": player_id, "player_name": player_name})

@socketio.on("join_game")
def on_join_game(data):
    game_id = data.get("game_id")
    player_name = data.get("player_name", "Player")
    player_id = str(uuid.uuid4())
    
    def join(game):
        if game.started:
            return False
        game.add_player(player_id, player_name)
        return True

    game, joined = games.update(game_id, join)
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    if not joined:
        emit("error", {"message": "Game already started"})
        return
    metrics.PLAYERS_JOINED.inc()
    
    join_room(game_id)
    # Tell only the joining player their own ID...
    emit("joined_game", {"game_id": game_id, "player_id": player_id,
                         "player_name": game.players[player_id]["name"]})
    # ...and tell everyone in the room the updated player list, without that ID,
    # so other players' pages can't mistake it for their own.
    emit("player_joined", {"player_name": game.players[player_id]["name"],
                           "players": game.players}, to=game_id)

@socketio.on("get_game_state")
def on_get_game_state(data):
    game_id = data.get("game_id")
    
    game = games.get(game_id)
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    emit("game_state", {"players": game.players})

@socketio.on("join_room")
def on_join_room(data):
    game_id = data.get("game_id")
    join_room(game_id)

@socketio.on("start_game")
def on_start_game(data):
    game_id = data.get("game_id")
    
    def start(game):
        if not game.is_host(data.get("player_id")):
            return False
        game.started = True
        game.start_question_clock()
        return True

    game, started = games.update(game_id, start)
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    if not started:
        emit("error", {"message": "Only the host can start the game"})
        return
    
    emit("game_started", {"total_questions": len(game.questions),
                          "timer_seconds": game.timer_seconds}, to=game_id)

@socketio.on("submit_answer")
def on_submit_answer(data):
    game_id = data.get("game_id")
    player_id = data.get("player_id")
    question_index = data.get("question_index")
    answer = data.get("answer")
    
    game, accepted = games.update(
        game_id, lambda g: g.submit_answer(player_id, question_index, answer))
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    if not accepted:
        metrics.ANSWERS.labels("rejected").inc()
        emit("error", {"message": "Answer not accepted"})
        return
    metrics.ANSWERS.labels("accepted").inc()
    
    # Broadcast updated leaderboard to all players in game
    emit("leaderboard_update", {"players": game.players}, to=game_id)
    # Let the host see how many players have answered this question
    emit("answer_count", {"question_index": game.current_question,
                          "answered": game.answer_count(),
                          "players": len(game.players)}, to=game_id)


@socketio.on("next_question")
def on_next_question(data):
    """The host moves everyone on to the next question at the same time."""
    game, moved_on = games.update(data.get("game_id"), lambda g: g.next_question(data.get("player_id")))
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    if not moved_on:
        emit("error", {"message": "Only the host can move to the next question"})
        return
    # time_left rather than an end time, so players' own clocks being wrong doesn't matter.
    emit("show_question", {"question_index": game.current_question,
                           "time_left": game.time_left()}, to=game.game_id)


@socketio.on("colouring_complete")
def on_colouring_complete(data):
    """A player finished colouring in the square: give a bonus point once per question."""
    game, awarded = games.update(
        data.get("game_id"),
        lambda g: g.award_colouring_bonus(data.get("player_id"), data.get("question_index")))
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    if awarded:
        emit("leaderboard_update", {"players": game.players}, to=game.game_id)

@socketio.on("finish_game")
def on_finish_game(data):
    """The host ends the game and everyone goes to the results page."""
    game_id = data.get("game_id")
    def finish(game):
        """Returns None if not the host, otherwise whether this call finished the game."""
        if not game.is_host(data.get("player_id")):
            return None
        newly_finished = not game.finished
        game.finished = True
        return newly_finished

    game, newly_finished = games.update(game_id, finish)
    if game is None:
        emit("error", {"message": "Game not found"})
        return
    if newly_finished is None:
        emit("error", {"message": "Only the host can finish the game"})
        return
    if newly_finished:
        metrics.GAMES_FINISHED.inc()

    sorted_players = sorted(game.players.items(), key=lambda x: x[1]["score"], reverse=True)
    app.logger.info("Game finished", extra={"game_id": game_id, "players": len(game.players)})
    emit("game_finished", {"results": sorted_players}, to=game_id)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    socketio.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=False)
