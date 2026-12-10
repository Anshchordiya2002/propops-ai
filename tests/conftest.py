"""Test fixtures. Every test runs against an in-memory database, so the suite never
touches the real one and never needs a key or a network.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from propops.config import Settings
from propops.models import Base
from propops.schemas import EnquiryIn


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, expire_on_commit=False)
    with maker() as s:
        yield s


@pytest.fixture
def settings() -> Settings:
    # llm_provider="rules" and no key: the suite is deterministic and free.
    return Settings(llm_provider="rules", llm_api_key=None, confidence_threshold=0.70)


@pytest.fixture
def gas_leak() -> EnquiryIn:
    return EnquiryIn(
        tenant_name="Dawn Reilly",
        tenant_email="dawn@example.com",
        property_address="14 Mardyke Court",
        subject="smell of gas",
        body="theres a really strong smell of gas in the kitchen since this morning",
    )


@pytest.fixture
def dripping_tap() -> EnquiryIn:
    return EnquiryIn(
        tenant_name="Tom Brand",
        tenant_email="tom@example.com",
        property_address="5 Willow Rise",
        subject="dripping tap",
        body="the cold tap in the bathroom has been dripping for about a week",
    )
