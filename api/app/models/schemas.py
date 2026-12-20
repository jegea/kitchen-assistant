from uuid import UUID

import uuid6
from pydantic import BaseModel, Field


class RecipeRequest(BaseModel):
    ingredients: list[str] = Field(
        ..., min_length=1, description="List of available ingredients."
    )
    preferences: list[str] | None = Field(
        None, description="Optional culinary preferences."
    )
    dietary_restrictions: list[str] | None = Field(
        None, description="Optional dietary restrictions."
    )
    max_cooking_time: int | None = Field(
        None, gt=0, description="Maximum cooking time in minutes."
    )
    max_results: int = Field(
        3, ge=1, le=5, description="Maximum number of recipes to return."
    )


class RecipeRecommendation(BaseModel):
    recipe_id: str
    name: str
    description: str
    ingredients: list[str]
    available_ingredients: list[str]
    missing_ingredients: list[str]
    instructions: list[str]  # Changed from str to List[str]
    cooking_time: int
    match_reasons: list[str]  # Changed from str to List[str]
    source_url: str


class RecipeResponse(BaseModel):
    request_id: UUID = Field(default_factory=uuid6.uuid7)
    recommendations: list[RecipeRecommendation]


class RecipeSelection(BaseModel):
    recipe_id: str = Field(description="ID of a recipe returned by the recipe search.")
    reason: str = Field(
        description="Brief explanation of why this recipe is recommended."
    )


class RecipeSelectionResult(BaseModel):
    selections: list[RecipeSelection] = Field(
        description="Selected recipes, ordered by recommendation relevance."
    )
