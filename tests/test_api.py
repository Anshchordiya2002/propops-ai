"""The API, including the thing it deliberately cannot do."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from propops.api.main import app
from propops.db import get_session
from propops.models import Base


@pytest.fixture
def client():
    """A hermetic app.

    `propops.db` builds its engine at import time, so setting DATABASE_URL in the
    environment here would be too late — the module is already bound to the real
    database. Overriding the `get_session` dependency is the correct seam: the app
    under test talks to a fresh in-memory database and nothing else.
    """
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        session = maker()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


ENQUIRY = {
    "tenant_name": "Dawn Reilly",
    "tenant_email": "dawn@example.com",
    "property_address": "14 Mardyke Court",
    "subject": "smell of gas",
    "body": "theres a really strong smell of gas in the kitchen",
}


def test_health_reports_the_live_provider(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["offline_capable"] is True


def test_posting_an_enquiry_triages_it(client):
    body = client.post("/enquiries", json=ENQUIRY).json()
    assert body["created"] is True
    assert body["enquiry"]["urgency"] == "emergency"
    assert body["enquiry"]["needs_review"] is True


def test_reposting_the_same_enquiry_creates_nothing(client):
    client.post("/enquiries", json=ENQUIRY)
    assert client.post("/enquiries", json=ENQUIRY).json()["created"] is False


def test_queue_is_ordered_emergencies_first(client):
    client.post("/enquiries", json={**ENQUIRY, "subject": "tap", "body": "the tap is dripping slowly"})
    client.post("/enquiries", json=ENQUIRY)
    queue = client.get("/queue").json()
    assert queue[0]["urgency"] == "emergency"


def test_a_decision_is_attributed(client):
    enquiry_id = client.post("/enquiries", json=ENQUIRY).json()["enquiry"]["id"]
    client.post(f"/enquiries/{enquiry_id}/decision", json={"action": "approved", "reviewer": "Ansh"})
    decisions = client.get(f"/enquiries/{enquiry_id}").json()["decisions"]
    assert decisions[-1]["reviewer"] == "Ansh"


def test_a_decision_without_a_reviewer_is_rejected(client):
    enquiry_id = client.post("/enquiries", json=ENQUIRY).json()["enquiry"]["id"]
    response = client.post(f"/enquiries/{enquiry_id}/decision", json={"action": "approved", "reviewer": ""})
    assert response.status_code == 422


def test_preview_does_not_store_anything(client):
    before = len(client.get("/enquiries").json())
    body = client.post("/triage/preview", json=ENQUIRY).json()
    assert body["triage"]["urgency"] == "emergency"
    assert len(client.get("/enquiries").json()) == before


def test_there_is_no_send_endpoint(client):
    """The approval gate is the product. If this test ever fails, someone has added
    the one capability the design exists to withhold."""
    paths = client.get("/openapi.json").json()["paths"]
    assert not any("send" in path for path in paths)
