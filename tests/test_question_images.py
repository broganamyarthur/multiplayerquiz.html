"""Tests for question images: keeping them when editing, and setting them safely.

A question's image is a link to a picture elsewhere on the web. Whatever an admin
enters is shown to every player, so only https:// links are accepted.
"""
from pathlib import Path

import pytest

from app import app
from conftest import TEST_ADMIN_PASSWORD
from models import db, Question

PICTURE = "https://images.unsplash.com/photo-1524661135-423995f22d0b?w=400&h=300&fit=crop"


@pytest.fixture
def admin():
    client = app.test_client()
    client.post("/api/login", json={"password": TEST_ADMIN_PASSWORD})
    return client


@pytest.fixture
def question_with_image():
    with app.app_context():
        q = Question(text="Picture question", options=["A", "B"], answer="A", image=PICTURE)
        db.session.add(q)
        db.session.commit()
        question_id = q.id
    yield question_id
    with app.app_context():
        q = db.session.get(Question, question_id)
        if q:
            db.session.delete(q)
            db.session.commit()


def saved_image(question_id):
    with app.app_context():
        return db.session.get(Question, question_id).image


def new_question(**extra):
    return {"text": "Image test question", "options": ["A", "B"], "answer": "A", **extra}


# --- Editing ---

def test_editing_without_an_image_keeps_the_existing_one(admin, question_with_image):
    response = admin.put(f"/api/questions/{question_with_image}",
                         json={"text": "Picture question, reworded", "options": ["A", "B"], "answer": "A"})
    assert response.status_code == 200
    assert saved_image(question_with_image) == PICTURE


def test_editing_with_an_empty_image_removes_it(admin, question_with_image):
    admin.put(f"/api/questions/{question_with_image}",
              json={"text": "Picture question", "options": ["A", "B"], "answer": "A", "image": ""})
    assert saved_image(question_with_image) is None


def test_editing_can_change_the_image(admin, question_with_image):
    other = "https://example.com/another-picture.jpg"
    admin.put(f"/api/questions/{question_with_image}",
              json={"text": "Picture question", "options": ["A", "B"], "answer": "A", "image": other})
    assert saved_image(question_with_image) == other


# --- Which links are allowed ---

def test_an_https_image_link_is_accepted(admin):
    response = admin.post("/api/questions", json=new_question(image=PICTURE))
    assert response.status_code == 201
    assert response.get_json()["image"] == PICTURE
    admin.delete(f"/api/questions/{response.get_json()['id']}")


@pytest.mark.parametrize("bad_link", [
    "http://example.com/picture.jpg",       # not encrypted: browsers warn on an https page
    "javascript:alert(1)",                   # not a picture at all
    "data:image/svg+xml;base64,PHN2Zz4=",   # embedded content, not a link
    "https://",                              # no website
    "https://example.com/" + "a" * 500,      # too long
    123,                                     # not text
])
def test_unsafe_or_broken_image_links_are_refused(admin, bad_link):
    response = admin.post("/api/questions", json=new_question(image=bad_link))
    assert response.status_code == 400
    assert "image" in response.get_json()["error"].lower()


# --- Pages ---

def test_admin_page_has_an_image_link_box():
    page = app.test_client().get("/admin").get_data(as_text=True)
    assert 'id="question-image"' in page
    assert 'for="question-image"' in page  # labelled, for screen readers


def test_multiplayer_hides_images_that_fail_to_load():
    template = Path(__file__).parent.parent / "templates" / "multiplayer_quiz.html"
    assert 'img.addEventListener("error"' in template.read_text(encoding="utf-8")
