# api/app/clients/spoonacular_client.py

from typing import Any

import httpx2
from app.core.logging import get_logger

# Import the Spoonacular response models
from app.models.spoonacular_models import (
    SpoonacularRecipeListResponse,
    SpoonacularRecipeSearchResponse,
)
from pydantic import ValidationError

logger = get_logger(__name__)

# Keep the Spoonacular base URL as a constant as per instructions.
# It's not configurable via environment variable for now.
# Reference: https://spoonacular.com/food-api/docs#Search-All-Recipes
SPOONACULAR_API_BASE_URL = "https://api.spoonacular.com"
COMPLEX_SEARCH_PATH = "/recipes/complexSearch"


class SpoonacularResponseError(Exception):
    """
    Raised when the complexSearch response envelope is not valid JSON or does
    not contain a list of results.
    """


class SpoonacularClient:
    """
    A client for interacting with the Spoonacular API's complexSearch endpoint.
    """

    def __init__(self, api_key: str, client: httpx2.AsyncClient | None = None):
        """
        Initializes the SpoonacularClient.

        Args:
            api_key: The Spoonacular API key. It is sent in the x-api-key header
                    on every request and never in the URL or query parameters.
            client: An optional httpx2.AsyncClient instance. If not provided,
                    a default one will be created. This allows for easy mocking
                    in tests by passing a client configured with MockTransport.
        """
        self.api_key = api_key
        self.client = (
            client if client else httpx2.AsyncClient(base_url=SPOONACULAR_API_BASE_URL)
        )

    async def search_recipes(
        self,
        ingredients: list[str],
        max_cooking_time: int | None = None,
        diet: str | None = None,
        intolerances: list[str] | None = None,
        cuisines: list[str] | None = None,
    ) -> list[SpoonacularRecipeSearchResponse]:
        """
        Searches for recipes using Spoonacular's complexSearch endpoint.

        Args:
            ingredients: The ingredients the user has available.
            max_cooking_time: Maximum time in minutes.
            diet: Spoonacular `diet` filter value (for example 'vegan').
            intolerances: Spoonacular `intolerances` filter values (for example 'gluten').
            cuisines: Spoonacular cuisine filter values (for example 'Italian').

        Returns:
            A list of SpoonacularRecipeSearchResponse models. Recipes that
            fail validation individually are logged and omitted.

        Raises:
            httpx2.HTTPStatusError: If the API returns an error status code.
            httpx2.RequestError: If a network or connection error occurs.
            SpoonacularResponseError: If the response envelope is invalid.
            ValueError: For invalid input parameters.
        """
        if not ingredients:
            raise ValueError("At least one ingredient is required for recipe search.")

        params: dict[str, Any] = {
            "includeIngredients": ",".join(ingredients),
            # Return usedIngredients, missedIngredients and unusedIngredients
            "fillIngredients": True,
            # Return readyInMinutes, sourceUrl, summary, analyzedInstructions and diet flags
            "addRecipeInformation": True,
            "addRecipeInstructions": True,
            # Prioritize recipes that use more of the supplied ingredients
            "sort": "max-used-ingredients",
            "sortDirection": "desc",
            "ignorePantry": False,  # Consider ingredients in the user's pantry
            "number": 5,  # Limit to 5 results for MVP
        }

        if max_cooking_time is not None:
            if max_cooking_time <= 0:
                raise ValueError("max_cooking_time must be a positive integer.")
            params["maxReadyTime"] = max_cooking_time

        if diet:
            params["diet"] = diet
        if intolerances:
            params["intolerances"] = ",".join(intolerances)
        if cuisines:
            params["cuisine"] = ",".join(cuisines)

        # The API key is sent only as a header so it never appears in the URL,
        # in exception messages built from the request, or in query logs.
        headers = {"x-api-key": self.api_key}

        response = await self.client.get(
            COMPLEX_SEARCH_PATH, params=params, headers=headers
        )
        # Raises httpx2.HTTPStatusError for 4xx and 5xx responses.
        response.raise_for_status()

        return self._parse_recipes(response)

    def _parse_recipes(
        self, response: httpx2.Response
    ) -> list[SpoonacularRecipeSearchResponse]:
        """
        Parses the envelope, then validates each recipe independently so that a
        single malformed recipe does not discard the valid ones.
        """
        try:
            # Spoonacular wraps the recipes in a 'results' key.
            envelope = SpoonacularRecipeListResponse.model_validate(response.json())
        except ValueError as exc:  # Includes JSON decoding and pydantic errors.
            raise SpoonacularResponseError(
                "Spoonacular response envelope is invalid."
            ) from exc

        recipes: list[SpoonacularRecipeSearchResponse] = []
        for index, raw_recipe in enumerate(envelope.results):
            try:
                recipes.append(
                    SpoonacularRecipeSearchResponse.model_validate(raw_recipe)
                )
            except ValidationError:
                # Log the position only; the raw payload is not logged.
                logger.warning(
                    "Skipping malformed Spoonacular recipe at index %d.", index
                )
        return recipes
