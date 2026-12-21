import asyncio
import json
from unittest.mock import AsyncMock, Mock

from app.clients.spoonacular_client import SpoonacularClient
from app.tools.recipe_search import create_recipe_search_tool


def test_recipe_search_tool_definition():
    client = Mock(spec=SpoonacularClient)

    search_tool = create_recipe_search_tool(
        client,
        ingredients=["rice", "garlic"],
        max_cooking_time=30,
        diet="vegetarian",
        intolerances=["gluten"],
        cuisines=["Mediterranean"],
    )

    assert search_tool.name == "search_recipes"
    assert search_tool.args == {}


def test_recipe_search_tool_executes_search_and_returns_json():
    recipe_data = {
        "id": 716429,
        "title": "Garlic Lemon Rice",
        "readyInMinutes": 30,
    }

    recipe = Mock()
    recipe.model_dump.return_value = recipe_data

    client = Mock(spec=SpoonacularClient)
    client.search_recipes = AsyncMock(return_value=[recipe])

    search_tool = create_recipe_search_tool(
        client,
        ingredients=["rice", "garlic"],
        max_cooking_time=30,
        diet="vegetarian",
        intolerances=["gluten"],
        cuisines=["Mediterranean"],
    )

    result = asyncio.run(search_tool.ainvoke({}))

    client.search_recipes.assert_awaited_once_with(
        ingredients=["rice", "garlic"],
        max_cooking_time=30,
        diet="vegetarian",
        intolerances=["gluten"],
        cuisines=["Mediterranean"],
    )

    assert json.loads(result) == [recipe_data]


def test_recipe_search_tool_returns_empty_list():
    client = Mock(spec=SpoonacularClient)
    client.search_recipes = AsyncMock(return_value=[])

    search_tool = create_recipe_search_tool(
        client,
        ingredients=["rice"],
        max_cooking_time=None,
        diet=None,
        intolerances=[],
        cuisines=[],
    )

    result = asyncio.run(search_tool.ainvoke({}))

    assert json.loads(result) == []
