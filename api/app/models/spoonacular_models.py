# api/app/models/spoonacular_models.py


from typing import Any

from pydantic import BaseModel


class SpoonacularIngredient(BaseModel):
    """
    A minimal ingredient entry from the usedIngredients or missedIngredients
    lists returned by complexSearch when fillIngredients=true.
    """

    name: str
    # We intentionally omit other fields to keep the model lean and MVP-focused.


class SpoonacularInstructionStep(BaseModel):
    """
    A single step from analyzedInstructions. The text may be empty or
    whitespace-only; the recipe service filters those out.
    """

    step: str | None = None
    # number, ingredients, equipment and length are intentionally omitted.


class SpoonacularInstructionSection(BaseModel):
    """
    A group of steps from analyzedInstructions returned when
    addRecipeInstructions=true.
    """

    steps: list[SpoonacularInstructionStep] | None = None


class SpoonacularRecipeSearchResponse(BaseModel):
    """
    Represents the fields used from Spoonacular's complexSearch API response
    for a single recipe, when addRecipeInformation=true and
    addRecipeInstructions=true are requested.

    Fields that are optional at this level are validated for presence by the
    recipe service, so that one incomplete recipe only removes that recipe.
    """

    id: int
    title: str
    usedIngredientCount: int
    missedIngredientCount: int
    usedIngredients: list[SpoonacularIngredient]
    missedIngredients: list[SpoonacularIngredient]
    image: str | None = None
    sourceUrl: str | None = None
    summary: str | None = None
    readyInMinutes: int | None = None
    analyzedInstructions: list[SpoonacularInstructionSection] | None = None
    # Diet flags. None means the provider did not report the flag, which the
    # service treats the same as False when a restriction is requested.
    vegetarian: bool | None = None
    vegan: bool | None = None
    glutenFree: bool | None = None
    dairyFree: bool | None = None
    # extendedIngredients, cuisines, diets and the other provider fields are
    # intentionally omitted; they are not needed by the current response schema.


class SpoonacularRecipeListResponse(BaseModel):
    """
    The complexSearch envelope. Each entry in results is kept raw here and
    validated individually by the client, so one malformed recipe does not
    invalidate the others.
    """

    results: list[Any]
