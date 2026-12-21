# api/app/services/recipe_service.py

import json
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import ClassVar
from urllib.parse import urlparse

import httpx2
from app.clients.spoonacular_client import SpoonacularClient, SpoonacularResponseError
from app.core.logging import get_logger
from app.models.schemas import (
    RecipeRecommendation,
    RecipeRequest,
    RecipeSelectionResult,
)
from app.models.spoonacular_models import (
    SpoonacularInstructionSection,
    SpoonacularRecipeSearchResponse,
)
from app.tools.recipe_search import create_recipe_search_tool
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

logger = get_logger(__name__)

# --- Stable error codes -----------------------------------------------------

UNSUPPORTED_FILTER = "unsupported_filter"
INVALID_INGREDIENTS = "invalid_ingredients"
PROVIDER_AUTH_ERROR = "provider_auth_error"
PROVIDER_QUOTA_EXHAUSTED = "provider_quota_exhausted"
PROVIDER_RATE_LIMITED = "provider_rate_limited"
PROVIDER_ERROR = "provider_error"
PROVIDER_UNAVAILABLE = "provider_unavailable"
PROVIDER_INVALID_RESPONSE = "provider_invalid_response"


class RecipeServiceError(Exception):
    """
    Application-level failure with a stable code. The API layer maps codes to
    HTTP status codes. Messages are generic and never contain provider payloads,
    URLs or credentials.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# --- Supported filters ------------------------------------------------------


@dataclass(frozen=True)
class DietRule:
    """
    Maps a public dietary restriction to Spoonacular filter parameters and to
    the boolean flag that must be confirmed on each returned recipe.
    """

    label: str
    recipe_flag: str  # Attribute name on SpoonacularRecipeSearchResponse.
    diet: str | None = None  # Value for Spoonacular's `diet` parameter.
    intolerance: str | None = None  # Value for Spoonacular's `intolerances` parameter.


DIET_RULES: dict[str, DietRule] = {
    "vegetarian": DietRule("vegetarian", "vegetarian", diet="vegetarian"),
    "vegan": DietRule("vegan", "vegan", diet="vegan"),
    "gluten-free": DietRule("gluten-free", "glutenFree", intolerance="gluten"),
    "dairy-free": DietRule("dairy-free", "dairyFree", intolerance="dairy"),
}


def _provider_diet(rules: list[DietRule]) -> str | None:
    """
    Spoonacular's `diet` parameter takes a single value. Vegan is stricter than
    vegetarian, so it is sent when both are requested. Every restriction is
    still verified against the recipe flags.
    """
    values = {rule.diet for rule in rules if rule.diet}
    if "vegan" in values:
        return "vegan"
    if "vegetarian" in values:
        return "vegetarian"
    return None


def _provider_intolerances(rules: list[DietRule]) -> list[str]:
    return list(dict.fromkeys(rule.intolerance for rule in rules if rule.intolerance))


# Cuisines accepted by Spoonacular's cuisine filter, keyed by lowercase name.
SUPPORTED_CUISINES: dict[str, str] = {
    name.lower(): name
    for name in (
        "African",
        "Asian",
        "American",
        "British",
        "Cajun",
        "Caribbean",
        "Chinese",
        "Eastern European",
        "European",
        "French",
        "German",
        "Greek",
        "Indian",
        "Irish",
        "Italian",
        "Japanese",
        "Jewish",
        "Korean",
        "Latin American",
        "Mediterranean",
        "Mexican",
        "Middle Eastern",
        "Nordic",
        "Southern",
        "Spanish",
        "Thai",
        "Vietnamese",
    )
}

# --- Request validation -----------------------------------------------------


def _normalise_ingredients(ingredients: list[str]) -> list[str]:
    cleaned = [item.strip() for item in ingredients if item.strip()]
    if not cleaned:
        raise RecipeServiceError(
            INVALID_INGREDIENTS, "At least one non-blank ingredient is required."
        )
    # Spoonacular joins includeIngredients with commas, so a comma inside a
    # name would silently change the meaning of the filter.
    if any("," in item for item in cleaned):
        raise RecipeServiceError(
            INVALID_INGREDIENTS,
            "Ingredient names must not contain commas; send each ingredient separately.",
        )
    return cleaned


def _resolve_diet_rules(restrictions: list[str] | None) -> list[DietRule]:
    rules: list[DietRule] = []
    for raw in restrictions or []:
        rule = DIET_RULES.get(raw.strip().lower())
        if rule is None:
            raise RecipeServiceError(
                UNSUPPORTED_FILTER,
                f"Unsupported dietary restriction: {raw!r}. "
                f"Supported values: {', '.join(DIET_RULES)}.",
            )
        rules.append(rule)
    return list(dict.fromkeys(rules))  # Remove duplicates, keep order.


def _resolve_cuisines(preferences: list[str] | None) -> list[str]:
    cuisines: list[str] = []
    for raw in preferences or []:
        cuisine = SUPPORTED_CUISINES.get(raw.strip().lower())
        if cuisine is None:
            raise RecipeServiceError(
                UNSUPPORTED_FILTER,
                f"Unsupported culinary preference: {raw!r}. Only Spoonacular "
                "cuisines are supported at this stage.",
            )
        cuisines.append(cuisine)
    return list(dict.fromkeys(cuisines))


# --- Provider data processing -----------------------------------------------


class _TextExtractor(HTMLParser):
    """Collects text content from HTML, dropping script and style contents."""

    _SKIPPED_TAGS: ClassVar[frozenset[str]] = frozenset({"script", "style"})
    _BLOCK_TAGS: ClassVar[frozenset[str]] = frozenset({"p", "br", "li", "div"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skipping = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIPPED_TAGS:
            self._skipping = True
        elif tag in self._BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIPPED_TAGS:
            self._skipping = False

    def handle_data(self, data: str) -> None:
        if not self._skipping:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)


def _html_to_text(html: str) -> str:
    """Returns plain text from provider HTML. Output is never interpreted as markup."""
    extractor = _TextExtractor()
    extractor.feed(html)
    extractor.close()
    return " ".join(extractor.text().split())


def _valid_http_url(url: str | None) -> str | None:
    if not url:
        return None
    candidate = url.strip()
    if any(char.isspace() or ord(char) < 32 for char in candidate):
        return None
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return candidate


def _extract_instructions(
    sections: list[SpoonacularInstructionSection] | None,
) -> list[str]:
    steps: list[str] = []
    for section in sections or []:
        for step in section.steps or []:
            text = (step.step or "").strip()
            if text:
                steps.append(text)
    return steps


def _status_error(status_code: int) -> RecipeServiceError:
    if status_code in (401, 403):
        return RecipeServiceError(
            PROVIDER_AUTH_ERROR, "Recipe provider rejected the service credentials."
        )
    if status_code == 402:
        return RecipeServiceError(
            PROVIDER_QUOTA_EXHAUSTED, "Recipe provider quota is exhausted."
        )
    if status_code == 429:
        return RecipeServiceError(
            PROVIDER_RATE_LIMITED, "Recipe provider rate limit reached."
        )
    return RecipeServiceError(PROVIDER_ERROR, "Recipe provider returned an error.")


# --- Service ----------------------------------------------------------------


class RecipeService:
    """
    Searches recipes through the Spoonacular client and applies deterministic
    eligibility rules. Contains no FastAPI or HTTP status logic.
    """

    def __init__(
        self,
        client: SpoonacularClient,
        chat_model: BaseChatModel,
    ):
        self._client = client
        self._chat_model = chat_model

    async def recommend(
        self,
        request: RecipeRequest,
    ) -> list[RecipeRecommendation]:
        """
        Returns up to request.max_results eligible recipes, in provider order.
        """
        logger.info(
            "Recipe recommendation started. Max results: %s.",
            request.max_results,
        )

        eligible = await self._find_eligible_recipes(request)

        if not eligible:
            logger.info("No eligible recipes found. Recommendation completed.")
            return []

        recommendations = await self._select_recipes(
            eligible,
            request.max_results,
        )

        logger.info(
            "Recipe recommendation completed. Returned %s recommendations.",
            len(recommendations),
        )

        return recommendations

    async def _find_eligible_recipes(
        self,
        request: RecipeRequest,
    ) -> list[RecipeRecommendation]:
        """
        Searches the provider and returns all deterministically eligible recipes.
        """
        ingredients = _normalise_ingredients(request.ingredients)
        diet_rules = _resolve_diet_rules(request.dietary_restrictions)
        cuisines = _resolve_cuisines(request.preferences)

        logger.debug(
            "Recipe search criteria prepared. Ingredients: %s, dietary restrictions: %s, cuisines: %s.",
            len(ingredients),
            len(diet_rules),
            len(cuisines),
        )

        search_tool = create_recipe_search_tool(
            self._client,
            ingredients=ingredients,
            max_cooking_time=request.max_cooking_time,
            diet=_provider_diet(diet_rules),
            intolerances=_provider_intolerances(diet_rules),
            cuisines=cuisines,
        )

        try:
            model_with_tools = self._chat_model.bind_tools([search_tool])

            logger.info("Requesting recipe search through LLM tool calling.")

            response = await model_with_tools.ainvoke(
                [
                    SystemMessage(
                        content=(
                            "You are a recipe search assistant. "
                            "You must call the search_recipes tool exactly once "
                            "to retrieve recipes. Do not invent or modify search "
                            "criteria."
                        )
                    ),
                    HumanMessage(
                        content="Search for recipes matching the validated criteria."
                    ),
                ]
            )

            tool_calls = response.tool_calls

            logger.info(
                "LLM returned %s tool calls.",
                len(tool_calls),
            )

            if len(tool_calls) != 1 or tool_calls[0]["name"] != "search_recipes":
                raise RecipeServiceError(
                    "llm_tool_call_failed",
                    "The recipe assistant did not request a valid recipe search.",
                )

            logger.info("Executing search_recipes tool.")

            tool_result = await search_tool.ainvoke(tool_calls[0])

            recipes_data = json.loads(tool_result.content)

            recipes = [
                SpoonacularRecipeSearchResponse.model_validate(item)
                for item in recipes_data
            ]

            logger.info(
                "Spoonacular search completed. %s recipes returned.",
                len(recipes),
            )

        except httpx2.HTTPStatusError as exc:
            raise _status_error(exc.response.status_code) from None
        except httpx2.RequestError:
            raise RecipeServiceError(
                PROVIDER_UNAVAILABLE, "Recipe provider is unavailable or timed out."
            ) from None
        except SpoonacularResponseError:
            logger.error(
                "LLM tool calling failed. Expected exactly one search_recipes call, received %s.",
                len(tool_calls),
            )
            raise RecipeServiceError(
                PROVIDER_INVALID_RESPONSE,
                "Recipe provider returned an invalid response.",
            ) from None

        eligible: list[RecipeRecommendation] = []

        for recipe in recipes:
            recommendation = _to_recommendation(
                recipe, request.max_cooking_time, diet_rules
            )
            if recommendation is not None:
                eligible.append(recommendation)

        return eligible

    def _get_structured_chat_model(self):
        return self._chat_model.with_structured_output(RecipeSelectionResult)

    async def _select_recipes(
        self,
        recipes: list[RecipeRecommendation],
        max_results: int,
    ) -> list[RecipeRecommendation]:
        structured_model = self._get_structured_chat_model()

        candidates = [
            {
                "recipe_id": recipe.recipe_id,
                "name": recipe.name,
                "ingredients": recipe.ingredients,
                "available_ingredients": recipe.available_ingredients,
                "missing_ingredients": recipe.missing_ingredients,
                "cooking_time": recipe.cooking_time,
            }
            for recipe in recipes
        ]

        logger.info(
            "Starting structured recipe selection. %s candidates, maximum %s results.",
            len(recipes),
            max_results,
        )

        response = await structured_model.ainvoke(
            [
                SystemMessage(
                    content=(
                        "You are a recipe recommendation assistant. "
                        "Select up to the requested number of recipes from "
                        "the provided candidates. Consider ingredient matches, "
                        "missing ingredients and cooking time. "
                        "Only select recipes from the candidates. "
                        "Return their exact recipe IDs and a brief reason "
                        "for each selection."
                    )
                ),
                HumanMessage(
                    content=json.dumps(
                        {
                            "max_results": max_results,
                            "recipes": candidates,
                        }
                    )
                ),
            ]
        )

        recipes_by_id = {recipe.recipe_id: recipe for recipe in recipes}
        selected: list[RecipeRecommendation] = []
        seen_ids: set[str] = set()

        for selection in response.selections:
            if selection.recipe_id in seen_ids:
                logger.warning(
                    "Ignoring duplicate recipe selection: %s",
                    selection.recipe_id,
                )
                continue

            seen_ids.add(selection.recipe_id)

            recipe = recipes_by_id.get(selection.recipe_id)
            if recipe is None:
                logger.warning(
                    "Ignoring unknown recipe selection: %s",
                    selection.recipe_id,
                )
                continue

            selected.append(
                recipe.model_copy(update={"match_reasons": [selection.reason]})
            )

            if len(selected) >= max_results:
                break

        logger.info(
            "Structured recipe selection completed. %s recipes selected.",
            len(selected),
        )

        return selected


def _log_discard(recipe_id: int, reason: str) -> None:
    logger.info("Discarding Spoonacular recipe %s: %s.", recipe_id, reason)


def _to_recommendation(
    recipe: SpoonacularRecipeSearchResponse,
    max_cooking_time: int | None,
    diet_rules: list[DietRule],
) -> RecipeRecommendation | None:
    """
    Maps one provider recipe to the public recommendation, or returns None
    when the recipe is not eligible. Discard reasons are logged without
    any recipe content.
    """

    if recipe.readyInMinutes is None:
        _log_discard(recipe.id, "cooking time not provided")
        return None
    if max_cooking_time is not None and recipe.readyInMinutes > max_cooking_time:
        _log_discard(recipe.id, "exceeds maximum cooking time")
        return None

    for rule in diet_rules:
        # Missing, null and false all mean the restriction is not confirmed.
        if getattr(recipe, rule.recipe_flag) is not True:
            _log_discard(recipe.id, f"{rule.label} flag not confirmed")
            return None

    source_url = _valid_http_url(recipe.sourceUrl)
    if source_url is None:
        _log_discard(recipe.id, "missing or invalid source URL")
        return None

    instructions = _extract_instructions(recipe.analyzedInstructions)
    if not instructions:
        _log_discard(recipe.id, "no usable instructions")
        return None

    available = [item.name for item in recipe.usedIngredients]
    missing = [item.name for item in recipe.missedIngredients]

    match_reasons = [
        f"Uses {len(available)} of the ingredients you provided.",
        f"Ready in {recipe.readyInMinutes} minutes.",
    ]
    if max_cooking_time is not None:
        match_reasons.append(f"Within your {max_cooking_time} minute limit.")
    for rule in diet_rules:
        match_reasons.append(f"Meets the {rule.label} restriction, per recipe data.")

    return RecipeRecommendation(
        recipe_id=str(recipe.id),  # Temporary provider-ID mapping.
        name=recipe.title,
        description=_html_to_text(recipe.summary or ""),
        ingredients=list(dict.fromkeys(available + missing)),
        available_ingredients=available,
        missing_ingredients=missing,
        instructions=instructions,
        cooking_time=recipe.readyInMinutes,
        match_reasons=match_reasons,
        source_url=source_url,
    )
