import json

from app.clients.spoonacular_client import SpoonacularClient
from app.core.logging import get_logger
from langchain_core.tools import BaseTool, tool

logger = get_logger(__name__)


def create_recipe_search_tool(
    client: SpoonacularClient,
    *,
    ingredients: list[str],
    max_cooking_time: int | None,
    diet: str | None,
    intolerances: list[str],
    cuisines: list[str],
) -> BaseTool:
    """Create a recipe search tool bound to validated search criteria."""

    @tool
    async def search_recipes() -> str:
        """Search Spoonacular for recipes matching the user's validated criteria."""

        logger.info("Executing recipe search tool.")

        logger.info("Searching Spoonacular for recipes.")

        recipes = await client.search_recipes(
            ingredients=ingredients,
            max_cooking_time=max_cooking_time,
            diet=diet,
            intolerances=intolerances,
            cuisines=cuisines,
        )

        logger.info(
            "Recipe search tool completed. Recipes returned: %s.",
            len(recipes),
        )

        return json.dumps(
            [recipe.model_dump(mode="json") for recipe in recipes],
            ensure_ascii=False,
        )

    return search_recipes
