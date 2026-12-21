# api/tests/services/test_recipe_service.py

import copy
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from app.clients.spoonacular_client import SPOONACULAR_API_BASE_URL, SpoonacularClient
from app.models.schemas import (
    RecipeRecommendation,
    RecipeRequest,
    RecipeSelection,
    RecipeSelectionResult,
)
from app.services.recipe_service import (
    INVALID_INGREDIENTS,
    PROVIDER_AUTH_ERROR,
    PROVIDER_ERROR,
    PROVIDER_INVALID_RESPONSE,
    PROVIDER_QUOTA_EXHAUSTED,
    PROVIDER_RATE_LIMITED,
    PROVIDER_UNAVAILABLE,
    UNSUPPORTED_FILTER,
    RecipeService,
    RecipeServiceError,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

TEST_API_KEY = "test_spoonacular_api_key"

# Sentinel meaning "remove this key from the recipe".
ABSENT = object()

# A complete provider recipe, shaped like a real complexSearch result with
# addRecipeInformation=true and addRecipeInstructions=true.
BASE_RECIPE: dict[str, Any] = {
    "id": 716429,
    "title": "Garlic Lemon Rice",
    "image": "https://img.example.com/716429.jpg",
    "usedIngredientCount": 2,
    "missedIngredientCount": 1,
    "usedIngredients": [{"name": "rice"}, {"name": "garlic"}],
    "missedIngredients": [{"name": "lemon"}],
    "readyInMinutes": 30,
    "sourceUrl": "https://example.com/garlic-lemon-rice",
    "summary": "<p>A <b>simple</b> rice dish.</p>",
    "analyzedInstructions": [
        {
            "name": "",
            "steps": [
                {"number": 1, "step": "Boil the rice."},
                {"number": 2, "step": "Add garlic."},
            ],
        }
    ],
    "vegetarian": True,
    "vegan": True,
    "glutenFree": True,
    "dairyFree": True,
}


def make_recipe(**changes: Any) -> dict[str, Any]:
    recipe = copy.deepcopy(BASE_RECIPE)
    for key, value in changes.items():
        if value is ABSENT:
            recipe.pop(key, None)
        else:
            recipe[key] = value
    return recipe


def search_body(*recipes: dict[str, Any]) -> dict[str, Any]:
    return {
        "results": list(recipes),
        "offset": 0,
        "number": len(recipes),
        "totalResults": len(recipes),
    }


def build_service(
    captured: list[httpx2.Request],
    *,
    body: Any = None,
    status_code: int = 200,
    content: bytes | None = None,
    error: Exception | None = None,
) -> RecipeService:
    """Builds a RecipeService backed by the production client and a mock transport."""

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

    chat_model = Mock(spec=BaseChatModel)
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
        client=SpoonacularClient(api_key=TEST_API_KEY, client=http_client),
        chat_model=chat_model,
    )

    service._select_recipes = AsyncMock(
        side_effect=lambda recipes, max_results: recipes[:max_results]
    )

    return service


def build_selection_service(
    response: RecipeSelectionResult,
) -> tuple[RecipeService, Mock]:
    """Build a RecipeService with a mocked structured LLM response."""
    structured_model = Mock()
    structured_model.ainvoke = AsyncMock(return_value=response)

    chat_model = Mock(spec=BaseChatModel)
    chat_model.with_structured_output.return_value = structured_model

    service = RecipeService(
        client=Mock(spec=SpoonacularClient),
        chat_model=chat_model,
    )

    return service, chat_model


def make_request(**changes: Any) -> RecipeRequest:
    data: dict[str, Any] = {"ingredients": ["rice", "garlic"]}
    data.update(changes)
    return RecipeRequest(**data)


@pytest.fixture
def captured_requests() -> list[httpx2.Request]:
    return []


# --- Successful searches ----------------------------------------------------


@pytest.mark.anyio
async def test_ingredients_only_search_maps_recipe(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body(make_recipe()))

    recommendations = await service.recommend(make_request())

    assert len(recommendations) == 1
    recommendation = recommendations[0]
    assert recommendation.recipe_id == "716429"
    assert recommendation.name == "Garlic Lemon Rice"
    assert recommendation.description == "A simple rice dish."
    assert recommendation.available_ingredients == ["rice", "garlic"]
    assert recommendation.missing_ingredients == ["lemon"]
    assert recommendation.ingredients == ["rice", "garlic", "lemon"]
    assert recommendation.instructions == ["Boil the rice.", "Add garlic."]
    assert recommendation.cooking_time == 30
    assert recommendation.source_url == "https://example.com/garlic-lemon-rice"
    assert "Ready in 30 minutes." in recommendation.match_reasons

    params = dict(captured_requests[0].url.params)
    assert params["includeIngredients"] == "rice,garlic"
    assert params["fillIngredients"] == "true"
    assert params["addRecipeInformation"] == "true"
    assert params["addRecipeInstructions"] == "true"
    assert "maxReadyTime" not in params
    assert "diet" not in params
    assert "cuisine" not in params


@pytest.mark.anyio
async def test_max_cooking_time_is_sent_and_enforced(
    captured_requests: list[httpx2.Request],
):
    recipes = [
        make_recipe(id=1, readyInMinutes=50),
        make_recipe(id=2, readyInMinutes=45),
    ]
    service = build_service(captured_requests, body=search_body(*recipes))

    recommendations = await service.recommend(make_request(max_cooking_time=45))

    assert [r.recipe_id for r in recommendations] == ["2"]
    assert dict(captured_requests[0].url.params)["maxReadyTime"] == "45"
    assert "45 minute limit" in " ".join(recommendations[0].match_reasons)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("restrictions", "expected_diet", "expected_intolerances"),
    [
        ([], None, None),
        (["vegetarian"], "vegetarian", None),
        (["vegan"], "vegan", None),
        (["gluten-free"], None, "gluten"),
        (["dairy-free"], None, "dairy"),
        (["Vegan"], "vegan", None),
        # Spoonacular's diet parameter takes one value; vegan is the stricter one.
        (["vegetarian", "vegan"], "vegan", None),
        (["vegan", "gluten-free"], "vegan", "gluten"),
        (["vegetarian", "gluten-free", "dairy-free"], "vegetarian", "gluten,dairy"),
        (["gluten-free", "dairy-free"], None, "gluten,dairy"),
        (["vegan", "vegetarian", "gluten-free", "dairy-free"], "vegan", "gluten,dairy"),
    ],
)
async def test_dietary_restrictions_map_to_spoonacular_parameters(
    captured_requests: list[httpx2.Request],
    restrictions: list[str],
    expected_diet: str | None,
    expected_intolerances: str | None,
):
    service = build_service(captured_requests, body=search_body(make_recipe()))

    recommendations = await service.recommend(
        make_request(dietary_restrictions=restrictions)
    )

    assert len(recommendations) == 1
    params = dict(captured_requests[0].url.params)
    assert params.get("diet") == expected_diet
    assert params.get("intolerances") == expected_intolerances


@pytest.mark.anyio
async def test_cuisine_preferences_are_sent_as_filter(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body(make_recipe()))

    recommendations = await service.recommend(
        make_request(preferences=["italian", "Thai"])
    )

    assert len(recommendations) == 1
    assert dict(captured_requests[0].url.params)["cuisine"] == "Italian,Thai"


@pytest.mark.anyio
async def test_fewer_provider_results_than_requested(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body(make_recipe()))

    recommendations = await service.recommend(make_request(max_results=5))

    assert len(recommendations) == 1


@pytest.mark.anyio
async def test_max_results_limits_output_in_provider_order(
    captured_requests: list[httpx2.Request],
):
    recipes = [make_recipe(id=1), make_recipe(id=2), make_recipe(id=3)]
    service = build_service(captured_requests, body=search_body(*recipes))

    recommendations = await service.recommend(make_request(max_results=2))

    assert [r.recipe_id for r in recommendations] == ["1", "2"]


@pytest.mark.anyio
async def test_no_eligible_recipes_returns_empty_list(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body())

    assert await service.recommend(make_request()) == []


# --- Eligibility and validation --------------------------------------------


@pytest.mark.anyio
async def test_recipe_without_cooking_time_is_discarded(
    captured_requests: list[httpx2.Request],
):
    service = build_service(
        captured_requests,
        body=search_body(make_recipe(readyInMinutes=None)),
    )

    assert await service.recommend(make_request()) == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("restriction", "flag"),
    [
        ("vegetarian", "vegetarian"),
        ("vegan", "vegan"),
        ("gluten-free", "glutenFree"),
        ("dairy-free", "dairyFree"),
    ],
)
@pytest.mark.parametrize("flag_value", [False, None, ABSENT])
async def test_unconfirmed_dietary_flag_is_discarded(
    captured_requests: list[httpx2.Request],
    restriction: str,
    flag: str,
    flag_value: Any,
):
    """A false, null or missing flag means the restriction is not confirmed."""
    recipe = make_recipe(**{flag: flag_value})
    service = build_service(captured_requests, body=search_body(recipe))

    recommendations = await service.recommend(
        make_request(dietary_restrictions=[restriction])
    )

    assert recommendations == []


@pytest.mark.anyio
async def test_recipe_incompatible_with_one_restriction_is_discarded(
    captured_requests: list[httpx2.Request],
):
    recipes = [
        make_recipe(id=1, vegetarian=False),
        make_recipe(id=2, vegetarian=True),
    ]
    service = build_service(captured_requests, body=search_body(*recipes))

    recommendations = await service.recommend(
        make_request(dietary_restrictions=["vegetarian"])
    )

    assert [r.recipe_id for r in recommendations] == ["2"]


@pytest.mark.anyio
@pytest.mark.parametrize("instructions", [ABSENT, None, []])
async def test_recipe_without_instructions_is_discarded(
    captured_requests: list[httpx2.Request],
    instructions: Any,
):
    recipe = make_recipe(analyzedInstructions=instructions)
    service = build_service(captured_requests, body=search_body(recipe))

    assert await service.recommend(make_request()) == []


@pytest.mark.anyio
async def test_blank_instruction_steps_are_discarded(
    captured_requests: list[httpx2.Request],
):
    recipe = make_recipe(
        analyzedInstructions=[
            {"steps": [{"step": "   "}, {"step": ""}, {"step": None}]}
        ]
    )
    service = build_service(captured_requests, body=search_body(recipe))

    assert await service.recommend(make_request()) == []


@pytest.mark.anyio
async def test_mixed_instruction_steps_keep_only_valid_text(
    captured_requests: list[httpx2.Request],
):
    recipe = make_recipe(
        analyzedInstructions=[
            {
                "steps": [
                    {"step": "   "},
                    {"step": "Boil."},
                    {"step": None},
                    {"step": " Serve. "},
                ]
            }
        ]
    )
    service = build_service(captured_requests, body=search_body(recipe))

    recommendations = await service.recommend(make_request())

    assert recommendations[0].instructions == ["Boil.", "Serve."]


@pytest.mark.anyio
async def test_summary_html_is_cleaned(captured_requests: list[httpx2.Request]):
    summary = "<p>Rice &amp; <b>beans</b></p><script>alert(1)</script><div>Enjoy</div>"
    service = build_service(
        captured_requests, body=search_body(make_recipe(summary=summary))
    )

    recommendations = await service.recommend(make_request())

    assert recommendations[0].description == "Rice & beans Enjoy"
    assert "<" not in recommendations[0].description
    assert "alert" not in recommendations[0].description


@pytest.mark.anyio
@pytest.mark.parametrize(
    "source_url",
    [
        ABSENT,
        None,
        "javascript:alert(1)",
        "ftp://example.com/recipe",
        "not a url",
        "https://",
    ],
)
async def test_invalid_source_url_is_discarded(
    captured_requests: list[httpx2.Request],
    source_url: Any,
):
    service = build_service(
        captured_requests,
        body=search_body(make_recipe(sourceUrl=source_url)),
    )

    assert await service.recommend(make_request()) == []


@pytest.mark.anyio
async def test_malformed_recipe_does_not_invalidate_valid_ones(
    captured_requests: list[httpx2.Request],
):
    malformed = make_recipe(id=1, title=ABSENT)
    valid = make_recipe(id=2)
    service = build_service(captured_requests, body=search_body(malformed, valid))

    recommendations = await service.recommend(make_request())

    assert [r.recipe_id for r in recommendations] == ["2"]


# --- Input validation -------------------------------------------------------


@pytest.mark.anyio
async def test_unsupported_dietary_restriction_is_rejected_before_provider_call(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body(make_recipe()))

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request(dietary_restrictions=["keto"]))

    assert excinfo.value.code == UNSUPPORTED_FILTER
    assert captured_requests == []


@pytest.mark.anyio
async def test_unsupported_restriction_mixed_with_supported_is_rejected(
    captured_requests: list[httpx2.Request],
):
    """A single unsupported value rejects the whole request; nothing is dropped silently."""
    service = build_service(captured_requests, body=search_body(make_recipe()))

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(
            make_request(dietary_restrictions=["vegan", "keto", "gluten-free"])
        )

    assert excinfo.value.code == UNSUPPORTED_FILTER
    assert captured_requests == []


@pytest.mark.anyio
async def test_unsupported_cuisine_preference_is_rejected_before_provider_call(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body(make_recipe()))

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request(preferences=["healthy"]))

    assert excinfo.value.code == UNSUPPORTED_FILTER
    assert captured_requests == []


@pytest.mark.anyio
async def test_blank_ingredients_are_rejected(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body())

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request(ingredients=["  ", ""]))

    assert excinfo.value.code == INVALID_INGREDIENTS
    assert captured_requests == []


@pytest.mark.anyio
async def test_ingredient_containing_comma_is_rejected(
    captured_requests: list[httpx2.Request],
):
    service = build_service(captured_requests, body=search_body())

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request(ingredients=["salt, pepper"]))

    assert excinfo.value.code == INVALID_INGREDIENTS
    assert captured_requests == []


# --- Provider error translation --------------------------------------------

PROVIDER_SECRET_DETAIL = "provider-secret-detail"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status_code", "expected_code"),
    [
        (401, PROVIDER_AUTH_ERROR),
        (403, PROVIDER_AUTH_ERROR),
        (402, PROVIDER_QUOTA_EXHAUSTED),
        (429, PROVIDER_RATE_LIMITED),
        (400, PROVIDER_ERROR),
        (500, PROVIDER_ERROR),
    ],
)
async def test_provider_http_status_is_translated(
    captured_requests: list[httpx2.Request],
    status_code: int,
    expected_code: str,
):
    service = build_service(
        captured_requests,
        status_code=status_code,
        body={"status": "failure", "message": PROVIDER_SECRET_DETAIL},
    )

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request())

    assert excinfo.value.code == expected_code
    # Neither the raw provider message nor the key may leak into the error.
    assert PROVIDER_SECRET_DETAIL not in excinfo.value.message
    assert TEST_API_KEY not in str(excinfo.value)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [httpx2.ConnectError("connection refused"), httpx2.ReadTimeout("timed out")],
)
async def test_connection_and_timeout_errors_are_translated(
    captured_requests: list[httpx2.Request],
    error: Exception,
):
    service = build_service(captured_requests, error=error)

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request())

    assert excinfo.value.code == PROVIDER_UNAVAILABLE


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("content", "body"),
    [
        (b"<html>not json</html>", None),
        (None, {"unexpected": True}),
    ],
)
async def test_invalid_provider_response_is_translated(
    captured_requests: list[httpx2.Request],
    content: bytes | None,
    body: Any,
):
    service = build_service(captured_requests, content=content, body=body)

    with pytest.raises(RecipeServiceError) as excinfo:
        await service.recommend(make_request())

    assert excinfo.value.code == PROVIDER_INVALID_RESPONSE


# --- LLM recipe selection ---------------------------------------------------


@pytest.mark.anyio
async def test_select_recipes_returns_valid_selections_with_model_reasons():
    recipes = [
        RecipeRecommendation(
            recipe_id="716429",
            name="Garlic Lemon Rice",
            description="A simple rice dish.",
            ingredients=["rice", "garlic", "lemon"],
            available_ingredients=["rice", "garlic"],
            missing_ingredients=["lemon"],
            instructions=["Boil the rice.", "Add garlic."],
            cooking_time=30,
            match_reasons=["Uses 2 of the ingredients you provided."],
            source_url="https://example.com/garlic-lemon-rice",
        ),
        RecipeRecommendation(
            recipe_id="123456",
            name="Chicken Rice",
            description="A chicken and rice dish.",
            ingredients=["chicken", "rice", "onion"],
            available_ingredients=["chicken", "rice"],
            missing_ingredients=["onion"],
            instructions=["Cook the chicken.", "Add the rice."],
            cooking_time=40,
            match_reasons=["Ready in 40 minutes."],
            source_url="https://example.com/chicken-rice",
        ),
    ]

    llm_response = RecipeSelectionResult(
        selections=[
            RecipeSelection(
                recipe_id="123456",
                reason="A good match with your available ingredients.",
            ),
            RecipeSelection(
                recipe_id="716429",
                reason="A simple dish with only one missing ingredient.",
            ),
        ]
    )

    service, chat_model = build_selection_service(llm_response)

    recommendations = await service._select_recipes(recipes, max_results=2)

    assert [recipe.recipe_id for recipe in recommendations] == [
        "123456",
        "716429",
    ]

    assert recommendations[0].name == "Chicken Rice"
    assert recommendations[0].ingredients == ["chicken", "rice", "onion"]
    assert recommendations[0].instructions == [
        "Cook the chicken.",
        "Add the rice.",
    ]
    assert recommendations[0].source_url == "https://example.com/chicken-rice"
    assert recommendations[0].match_reasons == [
        "A good match with your available ingredients."
    ]

    assert recommendations[1].match_reasons == [
        "A simple dish with only one missing ingredient."
    ]

    chat_model.with_structured_output.assert_called_once_with(
        RecipeSelectionResult
    )


@pytest.mark.anyio
async def test_select_recipes_ignores_unknown_recipe_ids():
    recipes = [
        RecipeRecommendation(
            recipe_id="716429",
            name="Garlic Lemon Rice",
            description="A simple rice dish.",
            ingredients=["rice", "garlic", "lemon"],
            available_ingredients=["rice", "garlic"],
            missing_ingredients=["lemon"],
            instructions=["Boil the rice."],
            cooking_time=30,
            match_reasons=[],
            source_url="https://example.com/garlic-lemon-rice",
        ),
        RecipeRecommendation(
            recipe_id="123456",
            name="Chicken Rice",
            description="A chicken and rice dish.",
            ingredients=["chicken", "rice"],
            available_ingredients=["chicken", "rice"],
            missing_ingredients=[],
            instructions=["Cook the chicken."],
            cooking_time=40,
            match_reasons=[],
            source_url="https://example.com/chicken-rice",
        ),
    ]

    llm_response = RecipeSelectionResult(
        selections=[
            RecipeSelection(recipe_id="123456", reason="Good ingredient match."),
            RecipeSelection(recipe_id="999999", reason="Another good recipe."),
            RecipeSelection(recipe_id="716429", reason="Quick and simple."),
        ]
    )

    service, _ = build_selection_service(llm_response)

    recommendations = await service._select_recipes(recipes, max_results=3)

    assert [recipe.recipe_id for recipe in recommendations] == [
        "123456",
        "716429",
    ]


@pytest.mark.anyio
async def test_select_recipes_ignores_duplicate_recipe_ids():
    recipes = [
        RecipeRecommendation(
            recipe_id="716429",
            name="Garlic Lemon Rice",
            description="A simple rice dish.",
            ingredients=["rice", "garlic", "lemon"],
            available_ingredients=["rice", "garlic"],
            missing_ingredients=["lemon"],
            instructions=["Boil the rice."],
            cooking_time=30,
            match_reasons=[],
            source_url="https://example.com/garlic-lemon-rice",
        ),
        RecipeRecommendation(
            recipe_id="123456",
            name="Chicken Rice",
            description="A chicken and rice dish.",
            ingredients=["chicken", "rice"],
            available_ingredients=["chicken", "rice"],
            missing_ingredients=[],
            instructions=["Cook the chicken."],
            cooking_time=40,
            match_reasons=[],
            source_url="https://example.com/chicken-rice",
        ),
    ]

    llm_response = RecipeSelectionResult(
        selections=[
            RecipeSelection(
                recipe_id="123456",
                reason="Good ingredient match.",
            ),
            RecipeSelection(
                recipe_id="123456",
                reason="Another reason for the same recipe.",
            ),
            RecipeSelection(
                recipe_id="716429",
                reason="Quick and simple.",
            ),
        ]
    )

    service, _ = build_selection_service(llm_response)

    recommendations = await service._select_recipes(recipes, max_results=3)

    assert [recipe.recipe_id for recipe in recommendations] == [
        "123456",
        "716429",
    ]
    assert recommendations[0].match_reasons == ["Good ingredient match."]


@pytest.mark.anyio
async def test_select_recipes_respects_max_results():
    recipes = [
        RecipeRecommendation(
            recipe_id="716429",
            name="Garlic Lemon Rice",
            description="A simple rice dish.",
            ingredients=["rice", "garlic", "lemon"],
            available_ingredients=["rice", "garlic"],
            missing_ingredients=["lemon"],
            instructions=["Boil the rice."],
            cooking_time=30,
            match_reasons=[],
            source_url="https://example.com/garlic-lemon-rice",
        ),
        RecipeRecommendation(
            recipe_id="123456",
            name="Chicken Rice",
            description="A chicken and rice dish.",
            ingredients=["chicken", "rice"],
            available_ingredients=["chicken", "rice"],
            missing_ingredients=[],
            instructions=["Cook the chicken."],
            cooking_time=40,
            match_reasons=[],
            source_url="https://example.com/chicken-rice",
        ),
        RecipeRecommendation(
            recipe_id="789012",
            name="Tomato Rice",
            description="A tomato rice dish.",
            ingredients=["rice", "tomato"],
            available_ingredients=["rice", "tomato"],
            missing_ingredients=[],
            instructions=["Cook the rice with tomato."],
            cooking_time=25,
            match_reasons=[],
            source_url="https://example.com/tomato-rice",
        ),
    ]

    llm_response = RecipeSelectionResult(
        selections=[
            RecipeSelection(recipe_id="123456", reason="Best match."),
            RecipeSelection(recipe_id="789012", reason="Quick to prepare."),
            RecipeSelection(recipe_id="716429", reason="Another good option."),
        ]
    )

    service, _ = build_selection_service(llm_response)

    recommendations = await service._select_recipes(recipes, max_results=2)

    assert [recipe.recipe_id for recipe in recommendations] == [
        "123456",
        "789012",
    ]
