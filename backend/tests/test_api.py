"""End-to-end API scenarios through Django's test client.

A temporary test database is created by pytest-django. The embedding model is
replaced by the deterministic hashing backend and the vector index by an empty
one, so these tests check the request flow, validation and the roadmap shape
without loading PyTorch. The engine then ranks on rules alone, which is its
documented fallback when the index is empty.
"""

from __future__ import annotations

from decimal import Decimal
from itertools import count

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from catalog.models import Category, Course
from common.enums import CourseStatus
from engine.nlp.embeddings import HashingBackend, set_embedding_backend
from engine.nlp.vector_store import set_vector_store
from questionnaire.seed_data import seed_questionnaire

pytestmark = pytest.mark.django_db

_wp_ids = count(9000)


class _EmptyStore:
    def upsert(self, course_ids, vectors, metadata) -> None: ...
    def delete(self, course_ids) -> None: ...
    def search(self, vector, *, top_k, where=None):
        return []
    def count(self) -> int:
        return 0
    def ids(self) -> set[int]:
        return set()
    def reset(self) -> None: ...


@pytest.fixture(autouse=True)
def _offline_engine():
    set_embedding_backend(HashingBackend(384))
    set_vector_store(_EmptyStore())
    cache.clear()  # Throttle counters and the tracks summary.
    yield
    set_embedding_backend(None)
    set_vector_store(None)


def add_course(title: str, category: Category, **fields) -> Course:
    wp_id = next(_wp_ids)
    course = Course.objects.create(
        wp_post_id=wp_id,
        slug=f"course-{wp_id}",
        url=f"https://example.invalid/course-{wp_id}",
        title_fa=title,
        status=CourseStatus.ACTIVE,
        **fields,
    )
    course.categories.add(category)
    return course


@pytest.fixture()
def catalogue():
    seed_questionnaire()
    programming = Category.objects.create(slug="programming", name_fa="برنامه نویسی")
    accounting = Category.objects.create(slug="accounting", name_fa="حسابداری")
    courses = {
        "python": add_course(
            "آموزش برنامه نویسی پایتون", programming, price_toman=Decimal(4_000_000)
        ),
        "django": add_course(
            "آموزش جنگو Django",
            programming,
            price_toman=Decimal(5_000_000),
            has_prerequisites=True,
            prerequisites=["آشنایی با پایتون"],
        ),
        "accounting": add_course(
            "آموزش حسابداری مقدماتی", accounting, price_toman=Decimal(2_500_000)
        ),
    }
    return courses


def start(client: APIClient) -> str:
    response = client.post("/api/v1/sessions", {}, format="json")
    assert response.status_code in (200, 201), response.content
    session_id = response.json()["session_id"]
    client.credentials(HTTP_X_SESSION_ID=session_id)
    return session_id


def answer(client: APIClient, session_id: str, **answers):
    items = []
    for key, value in answers.items():
        if key == "about_you":
            items.append({"question_key": key, "selected_values": [], "free_text": value})
        else:
            items.append(
                {"question_key": key, "selected_values": value if isinstance(value, list) else [value]}
            )
    return client.post(
        "/api/v1/answers", {"session_id": session_id, "answers": items}, format="json"
    )


def recommend(client: APIClient, session_id: str):
    return client.post("/api/v1/recommendations", {"session_id": session_id}, format="json")


def path_titles(body: dict) -> list[str]:
    return [
        step["course"]["title_fa"]
        for path in body.get("learning_paths", [])
        for step in path["steps"]
        if step.get("course")
    ]


class TestScenarios:
    def test_questionnaire_only(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        assert answer(
            client, sid, interests="programming", current_level="none", goal="find_job"
        ).status_code == 200
        response = recommend(client, sid)
        assert response.status_code == 200, response.content
        body = response.json()
        titles = path_titles(body)
        assert titles.index("آموزش برنامه نویسی پایتون") < titles.index("آموزش جنگو Django")
        path = body["learning_paths"][0]
        assert path["phases"] and path["disclaimer_fa"]

    def test_text_only(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        assert answer(
            client, sid, about_you="می‌خواهم حسابداری یاد بگیرم و هفته‌ای ۴ ساعت وقت دارم"
        ).status_code == 200
        response = recommend(client, sid)
        assert response.status_code == 200, response.content
        body = response.json()
        fields = {entry["field"] for entry in body["interpretation"]}
        assert "weekly_time" in fields
        assert any("حسابداری" in r["course"]["title_fa"] for r in body["items"])

    def test_questionnaire_and_text_with_a_known_skill(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        answer(
            client,
            sid,
            interests="programming",
            current_level="beginner",
            about_you="پایتون بلدم و می‌خواهم وب‌سایت با جنگو بسازم",
        )
        body = recommend(client, sid).json()
        titles = path_titles(body)
        assert "آموزش جنگو Django" in titles
        assert "آموزش برنامه نویسی پایتون" not in titles

    def test_too_little_input_is_refused_politely(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        answer(client, sid, about_you="سلام")
        response = recommend(client, sid)
        assert response.status_code == 422
        assert response.json()["detail"]

    def test_missing_prerequisite_becomes_a_gap(self, catalogue) -> None:
        catalogue["python"].delete()
        client = APIClient()
        sid = start(client)
        answer(client, sid, interests="programming", current_level="none")
        body = recommend(client, sid).json()
        path = next(p for p in body["learning_paths"] if p["steps"])
        assert path["gaps"], "Python has no course, so the roadmap must say so"
        assert "آموزش برنامه نویسی پایتون" not in path_titles(body)

    def test_no_suitable_course_returns_no_invented_course(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        answer(client, sid, interests="photography", current_level="none")
        response = recommend(client, sid)
        assert response.status_code == 200
        ids = set(Course.objects.values_list("id", flat=True))
        for item in response.json()["items"]:
            assert item["course"]["id"] in ids
        for title in path_titles(response.json()):
            assert Course.objects.filter(title_fa=title).exists()

    def test_limited_weekly_time_is_reflected_in_the_plan(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        answer(
            client,
            sid,
            interests="programming",
            current_level="none",
            weekly_time="under_3h",
        )
        body = recommend(client, sid).json()
        path = body["learning_paths"][0]
        assert path["weekly_plan_fa"]


class TestValidation:
    def test_unknown_option_is_rejected(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        assert answer(client, sid, interests="not-a-real-option").status_code == 400

    def test_free_text_over_the_limit_is_rejected(self, catalogue) -> None:
        client = APIClient()
        sid = start(client)
        assert answer(client, sid, about_you="الف" * 1200).status_code == 400

    def test_contact_details_are_not_stored(self, catalogue) -> None:
        from questionnaire.models import QuestionnaireAnswer

        client = APIClient()
        sid = start(client)
        answer(client, sid, about_you="حسابداری می‌خواهم، شماره‌ام 09171234567 است")
        stored = QuestionnaireAnswer.objects.get(session_id=sid, question__key="about_you")
        assert "0917" not in (stored.free_text or "")

    def test_bad_query_parameter_is_a_400_not_a_500(self, catalogue) -> None:
        assert APIClient().get("/api/v1/courses?max_price=abc").status_code == 400

    def test_health(self, catalogue) -> None:
        response = APIClient().get("/health")
        assert response.status_code == 200
        assert response.json()["courses_active"] == 3

    def test_tracks_endpoint(self, catalogue) -> None:
        response = APIClient().get("/api/v1/tracks")
        assert response.status_code == 200
        assert isinstance(response.json(), list)


def test_course_detail_accepts_percent_encoded_persian_slugs(catalogue) -> None:
    from urllib.parse import quote

    course = catalogue["python"]
    course.slug = "%d9%be%d8%a7%db%8c%d8%aa%d9%88%d9%86-1"  # As WordPress stores it.
    course.save(update_fields=["slug"])
    response = APIClient().get(f"/api/v1/courses/{quote(course.slug, safe='')}")
    assert response.status_code == 200
    assert response.json()["title_fa"] == course.title_fa


def test_upskill_goal_is_offered_after_career_change(catalogue) -> None:
    response = APIClient().get("/api/v1/questionnaire")
    goal = next(q for q in response.json()["questions"] if q["key"] == "goal")
    values = [o["value"] for o in goal["options"]]
    assert values[values.index("change_career") + 1] == "upskill"
    upskill = goal["options"][values.index("upskill")]
    assert upskill["label_fa"] == "ارتقای تخصص"


def test_upskill_goal_gives_recommendations(catalogue) -> None:
    client = APIClient()
    sid = start(client)
    assert answer(
        client, sid, interests="programming", current_level="beginner", goal="upskill"
    ).status_code == 200
    response = recommend(client, sid)
    assert response.status_code == 200
    assert response.json()["items"]
