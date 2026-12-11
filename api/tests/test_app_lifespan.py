# api/tests/test_app_lifespan.py

import httpx2
import pytest
from app.main import app
from fastapi.testclient import TestClient


def test_lifespan_creates_shared_client_and_closes_it_on_shutdown(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("SPOONACULAR_API_KEY", "test-key")

    with TestClient(app):
        http_client = app.state.http_client
        assert isinstance(http_client, httpx2.AsyncClient)
        assert not http_client.is_closed
        # The recipe service must reuse the shared HTTP client, not create its own.
        # Accessing the private attribute is deliberate here: it is the wiring under test.
        assert app.state.recipe_service._client.client is http_client

    assert http_client.is_closed


def test_lifespan_fails_fast_without_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SPOONACULAR_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="SPOONACULAR_API_KEY"), TestClient(app):
        pass
