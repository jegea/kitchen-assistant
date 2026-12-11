# api/tests/clients/test_spoonacular_client.py

import copy
from typing import Any

import httpx2
import pytest

# Import the client and models
from app.clients.spoonacular_client import (
    SPOONACULAR_API_BASE_URL,
    SpoonacularClient,
    SpoonacularResponseError,
)
from app.models.spoonacular_models import (
    SpoonacularIngredient,
    SpoonacularRecipeSearchResponse,
)

# Mock API Key used to verify that it is sent only in the x-api-key header
TEST_API_KEY = "test_spoonacular_api_key"

# --- Mock Responses ---

# A successful response for complexSearch with fillIngredients=true
SUCCESS_RECIPE_JSON: dict[str, Any] = {
    "id": 632215,
    "title": "Chicken and Chorizo Paella",
    "image": "https://spoonacular.com/recipeImages/632215-312x231.jpg",
    "imageType": "jpg",
    "usedIngredientCount": 3,
    "usedIngredients": [
        {"id": 1005, "name": "chicken", "amount": 1.0, "unit": "lb"},
        {"id": 2007, "name": "chorizo", "amount": 2.0, "unit": "links"},
        {"id": 1009, "name": "rice", "amount": 2.0, "unit": "cups"},
    ],
    "unusedIngredients": [],
    "missedIngredientCount": 1,
    "missedIngredients": [
        {
            "id": 1003,
            "amount": 1.0,
            "unit": "cup",
            "unitLong": "cup",
            "unitShort": "cup",
            "aisle": "Spices and Seasonings",
            "name": "paprika",
            "original": "1 cup paprika",
            "originalName": "paprika",
            "meta": [],
            "image": "https://spoonacular.com/cdn/ingredients/paprika.jpg",
        }
    ],
    "likes": 250,
}

SUCCESS_RESPONSE_JSON: dict[str, Any] = {
    "results": [SUCCESS_RECIPE_JSON],
    "offset": 0,
    "number": 1,
    "totalResults": 100,
}

# An error response for invalid API key
INVALID_API_KEY_RESPONSE_JSON: dict[str, Any] = {
    "status": "failure",
    "message": "Invalid API key. Please try again.",
}

# An empty response
EMPTY_RESPONSE_JSON: dict[str, Any] = {
    "results": [],
    "offset": 0,
    "number": 0,
    "totalResults": 0,
}

# Required recipe fields that must be present for parsing to succeed
REQUIRED_RECIPE_FIELDS = [
    "id",
    "title",
    "usedIngredientCount",
    "missedIngredientCount",
    "usedIngredients",
    "missedIngredients",
]

# --- Helpers and Fixtures ---


@pytest.fixture
def captured_requests() -> list[httpx2.Request]:
    """Collects every request sent through the mocked transport."""
    return []


def build_client(
    captured: list[httpx2.Request],
    status_code: int = 200,
    json_body: Any = None,
) -> SpoonacularClient:
    """
    Builds a SpoonacularClient whose injected httpx2.AsyncClient answers every
    request with the given status and JSON body, recording each request.
    """

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured.append(request)
        return httpx2.Response(status_code, json=json_body)

    http_client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        base_url=SPOONACULAR_API_BASE_URL,
    )
    return SpoonacularClient(api_key=TEST_API_KEY, client=http_client)


def search_body(recipe: dict[str, Any]) -> dict[str, Any]:
    """Wraps a single recipe in a complexSearch response body."""
    return {"results": [recipe], "offset": 0, "number": 1, "totalResults": 1}


# --- Tests: request construction ---


@pytest.mark.anyio
async def test_search_recipes_success(captured_requests: list[httpx2.Request]):
    """
    Tests successful recipe search and the outgoing complexSearch request.
    """
    client = build_client(captured_requests, json_body=SUCCESS_RESPONSE_JSON)

    recipes = await client.search_recipes(
        ingredients=["chicken", "chorizo"], max_cooking_time=30
    )

    assert len(recipes) == 1
    assert isinstance(recipes[0], SpoonacularRecipeSearchResponse)
    assert recipes[0].id == 632215
    assert recipes[0].title == "Chicken and Chorizo Paella"
    assert recipes[0].usedIngredientCount == 3
    assert recipes[0].missedIngredientCount == 1

    assert len(captured_requests) == 1
    request = captured_requests[0]
    assert request.method == "GET"
    assert request.url.path == "/recipes/complexSearch"
    # The API key is sent only in the header...
    assert request.headers["x-api-key"] == TEST_API_KEY
    # ...and never in the URL.
    assert TEST_API_KEY not in str(request.url)
    assert dict(request.url.params) == {
        "includeIngredients": "chicken,chorizo",
        "fillIngredients": "true",
        "sort": "max-used-ingredients",
        "sortDirection": "desc",
        "ignorePantry": "false",
        "number": "5",
        "maxReadyTime": "30",
        "addRecipeInformation": "true",
        "addRecipeInstructions": "true",
    }


@pytest.mark.anyio
async def test_search_recipes_omits_max_ready_time_when_not_given(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that maxReadyTime is only sent when a maximum cooking time is provided.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)

    await client.search_recipes(ingredients=["chicken"])

    assert len(captured_requests) == 1
    params = dict(captured_requests[0].url.params)
    assert "maxReadyTime" not in params
    assert params["fillIngredients"] == "true"
    assert params["sort"] == "max-used-ingredients"
    assert params["sortDirection"] == "desc"
    assert params["ignorePantry"] == "false"


@pytest.mark.anyio
async def test_search_recipes_does_not_send_ranking(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that the findByIngredients-only 'ranking' parameter is not sent.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)

    await client.search_recipes(ingredients=["chicken"], max_cooking_time=15)

    assert "ranking" not in dict(captured_requests[0].url.params)


@pytest.mark.anyio
async def test_search_recipes_no_ingredients(captured_requests: list[httpx2.Request]):
    """
    Tests that an error is raised when no ingredients are provided.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)

    with pytest.raises(ValueError, match="At least one ingredient is required"):
        await client.search_recipes(ingredients=[])

    assert captured_requests == []


@pytest.mark.anyio
async def test_search_recipes_invalid_max_cooking_time(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that an error is raised for invalid max_cooking_time.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)
    ingredients = ["chicken"]

    with pytest.raises(
        ValueError, match="max_cooking_time must be a positive integer."
    ):
        await client.search_recipes(ingredients=ingredients, max_cooking_time=0)
    with pytest.raises(
        ValueError, match="max_cooking_time must be a positive integer."
    ):
        await client.search_recipes(ingredients=ingredients, max_cooking_time=-10)

    assert captured_requests == []


# --- Tests: error handling ---


@pytest.mark.anyio
async def test_search_recipes_invalid_api_key(captured_requests: list[httpx2.Request]):
    """
    Tests handling of an invalid API key response, and that the key does not
    appear in the URL of the error.
    """
    client = build_client(
        captured_requests, status_code=401, json_body=INVALID_API_KEY_RESPONSE_JSON
    )

    with pytest.raises(httpx2.HTTPStatusError) as excinfo:
        await client.search_recipes(ingredients=["chicken"])

    assert excinfo.value.response.status_code == 401
    assert "Invalid API key." in excinfo.value.response.text
    assert TEST_API_KEY not in str(excinfo.value)
    assert TEST_API_KEY not in str(excinfo.value.request.url)


@pytest.mark.anyio
async def test_search_recipes_server_error(captured_requests: list[httpx2.Request]):
    """
    Tests handling of a server error response.
    """
    client = build_client(
        captured_requests,
        status_code=500,
        json_body={"status": "error", "message": "Internal Server Error"},
    )

    with pytest.raises(httpx2.HTTPStatusError) as excinfo:
        await client.search_recipes(ingredients=["chicken"])

    assert excinfo.value.response.status_code == 500


@pytest.mark.anyio
async def test_search_recipes_empty_results(captured_requests: list[httpx2.Request]):
    """
    Tests handling of an empty recipe list response.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)

    recipes = await client.search_recipes(ingredients=["unobtainium"])

    assert recipes == []


# --- Tests: response parsing ---


@pytest.mark.anyio
async def test_search_recipes_parses_used_and_missed_ingredients(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that used and missed ingredients are parsed into minimal DTOs.
    """
    client = build_client(captured_requests, json_body=SUCCESS_RESPONSE_JSON)

    recipes = await client.search_recipes(ingredients=["chicken", "chorizo"])

    recipe = recipes[0]
    assert all(isinstance(i, SpoonacularIngredient) for i in recipe.usedIngredients)
    assert [i.name for i in recipe.usedIngredients] == ["chicken", "chorizo", "rice"]
    assert [i.name for i in recipe.missedIngredients] == ["paprika"]


@pytest.mark.anyio
async def test_search_recipes_accepts_empty_ingredient_lists(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that empty used and missed ingredient lists are valid.
    """
    recipe = copy.deepcopy(SUCCESS_RECIPE_JSON)
    recipe["usedIngredients"] = []
    recipe["missedIngredients"] = []
    client = build_client(captured_requests, json_body=search_body(recipe))

    recipes = await client.search_recipes(ingredients=["chicken"])

    assert recipes[0].usedIngredients == []
    assert recipes[0].missedIngredients == []


@pytest.mark.anyio
async def test_search_recipes_accepts_missing_optional_fields(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that a recipe without the optional image field still parses.
    """
    recipe = copy.deepcopy(SUCCESS_RECIPE_JSON)
    del recipe["image"]
    client = build_client(captured_requests, json_body=search_body(recipe))

    recipes = await client.search_recipes(ingredients=["chicken"])

    assert recipes[0].image is None
    assert recipes[0].title == "Chicken and Chorizo Paella"


@pytest.mark.anyio
@pytest.mark.parametrize("missing_field", REQUIRED_RECIPE_FIELDS)
async def test_search_recipes_skips_recipe_missing_required_field(
    captured_requests: list[httpx2.Request], missing_field: str
):
    """
    Tests that a recipe missing a required field is omitted rather than
    failing the whole response.
    """
    recipe = copy.deepcopy(SUCCESS_RECIPE_JSON)
    del recipe[missing_field]
    client = build_client(captured_requests, json_body=search_body(recipe))

    assert await client.search_recipes(ingredients=["chicken"]) == []


@pytest.mark.anyio
async def test_search_recipes_skips_ingredient_without_name(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that a recipe with an ingredient entry lacking a name is omitted.
    """
    recipe = copy.deepcopy(SUCCESS_RECIPE_JSON)
    del recipe["usedIngredients"][0]["name"]
    client = build_client(captured_requests, json_body=search_body(recipe))

    assert await client.search_recipes(ingredients=["chicken"]) == []


@pytest.mark.anyio
async def test_search_recipes_keeps_valid_recipes_next_to_malformed_one(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that a malformed recipe does not invalidate valid recipes in the
    same response.
    """
    malformed = copy.deepcopy(SUCCESS_RECIPE_JSON)
    del malformed["title"]
    valid = copy.deepcopy(SUCCESS_RECIPE_JSON)
    valid["id"] = 999
    body = {"results": [malformed, valid], "offset": 0, "number": 2, "totalResults": 2}
    client = build_client(captured_requests, json_body=body)

    recipes = await client.search_recipes(ingredients=["chicken"])

    assert [recipe.id for recipe in recipes] == [999]


@pytest.mark.anyio
async def test_search_recipes_parses_information_fields(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that the fields requested through addRecipeInformation and
    addRecipeInstructions are parsed, and that null values are accepted.
    """
    recipe = copy.deepcopy(SUCCESS_RECIPE_JSON)
    recipe.update(
        {
            "readyInMinutes": 35,
            "sourceUrl": "https://example.com/paella",
            "summary": "<p>A <b>classic</b> paella.</p>",
            "analyzedInstructions": [
                {"name": "", "steps": [{"number": 1, "step": "Fry the chorizo."}]}
            ],
            "vegetarian": False,
            "vegan": False,
            "glutenFree": True,
            "dairyFree": None,
        }
    )
    client = build_client(captured_requests, json_body=search_body(recipe))

    recipes = await client.search_recipes(ingredients=["chicken"])

    parsed = recipes[0]
    assert parsed.readyInMinutes == 35
    assert parsed.sourceUrl == "https://example.com/paella"
    assert parsed.summary == "<p>A <b>classic</b> paella.</p>"
    assert parsed.analyzedInstructions is not None
    assert parsed.analyzedInstructions[0].steps is not None
    assert parsed.analyzedInstructions[0].steps[0].step == "Fry the chorizo."
    assert parsed.vegetarian is False
    assert parsed.glutenFree is True
    assert parsed.dairyFree is None


@pytest.mark.anyio
async def test_search_recipes_sends_diet_and_cuisine_filters(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that diet and cuisine filters are sent when provided.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)

    await client.search_recipes(
        ingredients=["rice"],
        diet="vegan",
        intolerances=["gluten", "dairy"],
        cuisines=["Italian"],
    )

    params = dict(captured_requests[0].url.params)
    assert params["diet"] == "vegan"
    assert params["intolerances"] == "gluten,dairy"
    assert params["cuisine"] == "Italian"


@pytest.mark.anyio
async def test_search_recipes_omits_filters_when_not_given(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that diet and cuisine parameters are only sent when provided.
    """
    client = build_client(captured_requests, json_body=EMPTY_RESPONSE_JSON)

    await client.search_recipes(ingredients=["rice"], diet=None, intolerances=[])

    params = dict(captured_requests[0].url.params)
    assert "diet" not in params
    assert "intolerances" not in params
    assert "cuisine" not in params


@pytest.mark.anyio
async def test_search_recipes_rejects_envelope_without_results_list(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that a response without a results list raises SpoonacularResponseError.
    """
    client = build_client(captured_requests, json_body={"unexpected": True})

    with pytest.raises(SpoonacularResponseError):
        await client.search_recipes(ingredients=["chicken"])


@pytest.mark.anyio
async def test_search_recipes_rejects_non_json_body(
    captured_requests: list[httpx2.Request],
):
    """
    Tests that a non-JSON 200 response raises SpoonacularResponseError.
    """

    async def handler(request: httpx2.Request) -> httpx2.Response:
        captured_requests.append(request)
        return httpx2.Response(200, content=b"<html>not json</html>")

    http_client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        base_url=SPOONACULAR_API_BASE_URL,
    )
    client = SpoonacularClient(api_key=TEST_API_KEY, client=http_client)

    with pytest.raises(SpoonacularResponseError):
        await client.search_recipes(ingredients=["chicken"])
