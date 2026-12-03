"""Tests for the single-player score (bug found in the UAT walkthrough, 3 Dec).

The score was always 0. The server scored correctly, but the page disabled each
question's answers after they were picked, and browsers don't send disabled inputs
with a form. So the server received no answers at all.

The existing server test posted answers directly, so it couldn't catch this. These
tests check both halves: the server scores what it receives, and the page sends it.
"""
import re
from pathlib import Path

from app import app, load_questions

QUIZ_PAGE = Path(__file__).parent.parent / "templates" / "quiz.html"


def score_shown(page):
    match = re.search(r"Your Score: <strong>(\d+)</strong> out of <strong>(\d+)</strong>", page)
    return int(match.group(1)), int(match.group(2))


def test_all_correct_answers_score_full_marks():
    with app.app_context():
        questions = load_questions()
    answers = {f"q{i}": q["answer"] for i, q in enumerate(questions)}
    page = app.test_client().post("/submit", data=answers).get_data(as_text=True)
    assert score_shown(page) == (len(questions), len(questions))


def test_no_answers_scores_zero():
    page = app.test_client().post("/submit", data={}).get_data(as_text=True)
    assert score_shown(page)[0] == 0


def test_quiz_page_sends_answers_even_after_locking_them():
    # Answers are locked (disabled) once picked, so the page must unlock them
    # just before the form is sent, or the browser leaves them out.
    page = QUIZ_PAGE.read_text(encoding="utf-8")
    assert 'addEventListener("submit"' in page
    assert "radio.disabled = false" in page
