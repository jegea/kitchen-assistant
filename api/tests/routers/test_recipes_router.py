# api/tests/routers/test_recipes_router.py

import uuid
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from app.clients.spoonacular_client import SPOONACULAR_API_BASE_URL, SpoonacularClient
from app.main import app
from app.routers.recipes import get_recipe_service
from app.services.recipe_service import RecipeService
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

TEST_API_KEY = "test_spoonacular_api_key"
PROVIDER_SECRET_DETAIL = "provider-secret-detail"

RECIPE: dict[str, Any] = {
    "id": 716429,
    "title": "Garlic Lemon Rice",
    "usedIngredientCount": 2,
    "missedIngredientCount": 1,
    "usedIngredients": [{"name": "rice"}, {"name": "garlic"}],
    "missedIngredients": [{"name": "lemon"}],
    "readyInMinutes": 30,
    "sourceUrl": "https://example.com/garlic-lemon-rice",
    "summary": "<p>A simple rice dish.</p>",
    "analyzedInstructions": [{"steps": [{"step": "Boil the rice."}]}],
    "vegetarian": True,
    "vegan": True,
    "glutenFree": True,
    "dairyFree": True,
}

VALID_PAYLOAD = {"ingredients": ["rice", "garlic"]}


@pytest.fixture
def use_provider() -> Iterator[Any]:
    """
    Replaces the recipe service with one backed by a mock Spoonacular transport.
    Call the returned function with the provider response to use.
    """
    captured: list[httpx2.Request] = []

    def configure(
        *,
        body: Any = None,
        status_code: int = 200,
        error: Exception | None = None,
        content: bytes | None = None,
    ) -> list[httpx2.Request]:
        async def handler(request: httpx2.Request) -> httpx2.Response:
            captured.append(request)
            if error is not None:
                raise error
            if content is not None:
                return httpx2.Response(status_code, content=content)
            return httpx2.Response(status_code, json=body)

        http_client = httpx2.AsyncClient(
            transport=httpx2.MockTransport(handler),
            base_url=SPOONACULAR_API_BASE_URL,
        )
        chat_model = Mock()
        model_with_tools = Mock()

        model_with_tools.ainvoke = AsyncMock(
            return_value=AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_recipes",
                        "args": {},
                        "id": "call_1",
                        "type": "tool_call",
                    }
                ],
            )
        )

        chat_model.bind_tools.return_value = model_with_tools

        service = RecipeService(
            SpoonacularClient(api_key=TEST_API_KEY, client=http_client),
            chat_model=chat_model,
        )
        service._select_recipes = AsyncMock(
            side_effect=lambda recipes, max_results: recipes[:max_results]
        )
        app.dependency_overrides[get_recipe_service] = lambda: service
        return captured

    yield configure
    app.dependency_overrides.pop(get_recipe_service, None)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_recommendations_returns_response_schema(client: TestClient, use_provider):
    use_provider(
        body={"results": [RECIPE], "offset": 0, "number": 1, "totalResults": 1}
    )

    response = client.post("/api/v1/recipes/recommendations", json=VALID_PAYLOAD)

    assert response.status_code == 200
    data = response.json()
    assert uuid.UUID(data["request_id"]).version == 7
    assert len(data["recommendations"]) == 1
    recommendation = data["recommendations"][0]
    assert recommendation["recipe_id"] == "716429"
    assert recommendation["name"] == "Garlic Lemon Rice"
    assert recommendation["description"] == "A simple rice dish."
    assert recommendation["instructions"] == ["Boil the rice."]
    assert recommendation["cooking_time"] == 30
    assert recommendation["missing_ingredients"] == ["lemon"]
    assert recommendation["source_url"] == "https://example.com/garlic-lemon-rice"


def test_no_eligible_recipes_returns_empty_list(client: TestClient, use_provider):
    use_provider(body={"results": [], "offset": 0, "number": 0, "totalResults": 0})

    response = client.post("/api/v1/recipes/recommendations", json=VALID_PAYLOAD)

    assert response.status_code == 200
    assert response.json()["recommendations"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {"ingredients": []},
        {"ingredients": ["rice"], "max_results": 6},
        {"ingredients": ["rice"], "max_cooking_time": 0},
    ],
)
def test_invalid_request_returns_422(client: TestClient, use_provider, payload):
    captured = use_provider(
        body={"results": [], "offset": 0, "number": 0, "totalResults": 0}
    )

    response = client.post("/api/v1/recipes/recommendations", json=payload)

    assert response.status_code == 422
    assert captured == []


def test_unsupported_dietary_restriction_returns_422(client: TestClient, use_provider):
    captured = use_provider(
        body={"results": [], "offset": 0, "number": 0, "totalResults": 0}
    )

    response = client.post(
        "/api/v1/recipes/recommendations",
        json={"ingredients": ["rice"], "dietary_restrictions": ["keto"]},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_filter"
    assert captured == []


def test_unsupported_preference_returns_422(client: TestClient, use_provider):
    captured = use_provider(
        body={"results": [], "offset": 0, "number": 0, "totalResults": 0}
    )

    response = client.post(
        "/api/v1/recipes/recommendations",
        json={"ingredients": ["rice"], "preferences": ["quick"]},
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_filter"
    assert captured == []


@pytest.mark.parametrize(
    ("provider", "status_code", "expected_code"),
    [
        ({"status_code": 401}, 502, "provider_auth_error"),
        ({"status_code": 402}, 503, "provider_quota_exhausted"),
        ({"status_code": 429}, 503, "provider_rate_limited"),
        ({"status_code": 500}, 502, "provider_error"),
        ({"error": httpx2.ReadTimeout("timed out")}, 504, "provider_unavailable"),
        ({"error": httpx2.ConnectError("refused")}, 504, "provider_unavailable"),
        ({"content": b"<html>bad</html>"}, 502, "provider_invalid_response"),
    ],
)
def test_provider_failures_map_to_controlled_errors(
    client: TestClient,
    use_provider,
    provider: dict[str, Any],
    status_code: int,
    expected_code: str,
):
    if "status_code" in provider and "content" not in provider:
        use_provider(
            status_code=provider["status_code"],
            body={"status": "failure", "message": PROVIDER_SECRET_DETAIL},
        )
    else:
        use_provider(**provider)

    response = client.post("/api/v1/recipes/recommendations", json=VALID_PAYLOAD)

    assert response.status_code == status_code
    assert response.json()["detail"]["code"] == expected_code
    # API consumers must not see the key or raw provider details.
    assert PROVIDER_SECRET_DETAIL not in response.text
    assert TEST_API_KEY not in response.text
