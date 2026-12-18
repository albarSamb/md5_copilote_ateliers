"""Shared fixtures: the feature tests run as a logged-in Bruno; tests/test_auth_api.py removes this."""

import pytest

from app.main import api
from app.routers.auth import require_session

TEST_USER = "bruno"


@pytest.fixture(autouse=True)
def logged_in():
    # Set before each test, because many tests clear api.dependency_overrides when they finish.
    api.dependency_overrides[require_session] = lambda: TEST_USER
    yield
    api.dependency_overrides.pop(require_session, None)
