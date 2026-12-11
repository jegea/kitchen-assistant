import uuid

import pytest

# Import models from the application's schema file
from app.models.schemas import RecipeRequest, RecipeResponse
from pydantic import ValidationError

# --- Test Cases ---


def test_recipe_request_valid_required_only():
    request_data = {"ingredients": ["chicken breast", "broccoli", "rice"]}
    request = RecipeRequest(**request_data)
    assert request.ingredients == ["chicken breast", "broccoli", "rice"]
    assert request.preferences is None
    assert request.dietary_restrictions is None
    assert request.max_cooking_time is None
    assert request.max_results == 3  # Default value


def test_recipe_request_valid_all_fields():
    request_data = {
        "ingredients": ["salmon", "asparagus", "lemon"],
        "preferences": ["healthy", "quick"],
        "dietary_restrictions": ["gluten-free"],
        "max_cooking_time": 30,
        "max_results": 5,
    }
    request = RecipeRequest(**request_data)
    assert request.ingredients == ["salmon", "asparagus", "lemon"]
    assert request.preferences == ["healthy", "quick"]
    assert request.dietary_restrictions == ["gluten-free"]
    assert request.max_cooking_time == 30
    assert request.max_results == 5


def test_recipe_request_default_max_results():
    request_data = {"ingredients": ["eggs", "cheese"]}
    request = RecipeRequest(**request_data)
    assert request.max_results == 3


def test_recipe_request_invalid_empty_ingredients():
    request_data = {"ingredients": []}
    with pytest.raises(ValidationError) as excinfo:
        RecipeRequest(**request_data)
    assert "ingredients" in str(excinfo.value)
    assert "at least 1 item" in str(excinfo.value)


def test_recipe_request_invalid_max_results_too_low():
    request_data = {"ingredients": ["flour", "sugar"], "max_results": 0}
    with pytest.raises(ValidationError) as excinfo:
        RecipeRequest(**request_data)
    assert "max_results" in str(excinfo.value)
    assert "1" in str(excinfo.value)  # Minimum value check


def test_recipe_request_invalid_max_results_too_high():
    request_data = {"ingredients": ["flour", "sugar"], "max_results": 6}
    with pytest.raises(ValidationError) as excinfo:
        RecipeRequest(**request_data)
    assert "max_results" in str(excinfo.value)
    assert "5" in str(excinfo.value)  # Maximum value check


def test_recipe_request_invalid_max_cooking_time_zero():
    request_data = {"ingredients": ["chicken", "potatoes"], "max_cooking_time": 0}
    with pytest.raises(ValidationError) as excinfo:
        RecipeRequest(**request_data)
    assert "max_cooking_time" in str(excinfo.value)
    assert "greater than 0" in str(excinfo.value)


def test_recipe_request_invalid_max_cooking_time_negative():
    request_data = {"ingredients": ["chicken", "potatoes"], "max_cooking_time": -10}
    with pytest.raises(ValidationError) as excinfo:
        RecipeRequest(**request_data)
    assert "max_cooking_time" in str(excinfo.value)
    assert "greater than 0" in str(excinfo.value)


def test_recipe_response_valid():
    recommendation_data = {
        "recipe_id": "12345",
        "name": "Lemon Herb Roasted Chicken",
        "description": "A simple and flavorful roasted chicken dish.",
        "ingredients": ["chicken", "lemon", "rosemary", "thyme", "olive oil"],
        "available_ingredients": ["chicken", "lemon", "olive oil"],
        "missing_ingredients": ["rosemary", "thyme"],
        "instructions": [
            "Preheat oven.",
            "Prepare chicken.",
            "Roast until cooked through.",
        ],
        "cooking_time": 60,
        "match_reasons": [
            "Uses available chicken and lemon.",
            "Fits dietary preference.",
        ],
        "source_url": "http://example.com/recipe/12345",
    }
    response_data = {"recommendations": [recommendation_data]}
    response = RecipeResponse(**response_data)
    assert len(response.recommendations) == 1
    assert response.recommendations[0].name == "Lemon Herb Roasted Chicken"


def test_recipe_request_accepts_empty_string_ingredient():
    # As per constraints, do not invent new business rules. An empty string in ingredients list is accepted.
    request_data = {"ingredients": ["apple", "", "banana"]}
    request = RecipeRequest(**request_data)
    assert request.ingredients == ["apple", "", "banana"]


def test_recipe_response_has_request_id():
    # Test that a request_id is automatically generated and is a UUID version 7
    response = RecipeResponse(recommendations=[])
    assert hasattr(response, "request_id")
    assert isinstance(response.request_id, uuid.UUID)
    # Explicitly check for UUID version 7
    assert response.request_id.version == 7


def test_recipe_response_request_ids_are_unique():
    # Test that two independently created response objects have different request_ids
    response1 = RecipeResponse(recommendations=[])
    response2 = RecipeResponse(recommendations=[])
    assert response1.request_id != response2.request_id
