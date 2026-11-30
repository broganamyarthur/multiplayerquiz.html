"""Tests for question options: each one must be real text, and no two the same.

Otherwise players see choices they can't tell apart, like four options all saying "pig".
"""
import pytest

from app import app
from conftest import TEST_ADMIN_PASSWORD


@pytest.fixture
def admin():
    client = app.test_client()
    client.post("/api/login", json={"password": TEST_ADMIN_PASSWORD})
    return client


@pytest.mark.parametrize("options, answer", [
    (["pig", "pig", "cow"], "pig"),           # exact duplicate
    (["Pig", "pig ", "cow"], "Pig"),          # same apart from capitals and spaces
    (["pig", "", "cow"], "pig"),              # blank option
    (["pig", "   ", "cow"], "pig"),           # only spaces
    ([1, 2], 1),                              # not text
])
def test_bad_options_are_refused_when_adding(admin, options, answer):
    response = admin.post("/api/questions", json={"text": "Which animal?", "options": options, "answer": answer})
    assert response.status_code == 400
    assert "option" in response.get_json()["error"].lower()


def test_duplicate_options_are_refused_when_editing(admin):
    created = admin.post("/api/questions", json={"text": "Which animal?", "options": ["pig", "cow"], "answer": "pig"})
    question_id = created.get_json()["id"]
    response = admin.put(f"/api/questions/{question_id}",
                         json={"text": "Which animal?", "options": ["pig", "PIG"], "answer": "pig"})
    assert response.status_code == 400
    admin.delete(f"/api/questions/{question_id}")


def test_different_options_are_accepted(admin):
    response = admin.post("/api/questions", json={"text": "Which animal?", "options": ["pig", "cow", "sheep"], "answer": "cow"})
    assert response.status_code == 201
    admin.delete(f"/api/questions/{response.get_json()['id']}")
