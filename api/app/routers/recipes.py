# api/app/routers/recipes.py

from typing import Annotated

from app.models.schemas import RecipeRequest, RecipeResponse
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
from fastapi import APIRouter, Depends, HTTPException, Request

router = APIRouter(prefix="/api/v1/recipes", tags=["recipes"])

# HTTP status for each stable service error code.
ERROR_STATUS_CODES: dict[str, int] = {
    UNSUPPORTED_FILTER: 422,
    INVALID_INGREDIENTS: 422,
    PROVIDER_AUTH_ERROR: 502,
    PROVIDER_QUOTA_EXHAUSTED: 503,
    PROVIDER_RATE_LIMITED: 503,
    PROVIDER_ERROR: 502,
    PROVIDER_UNAVAILABLE: 504,
    PROVIDER_INVALID_RESPONSE: 502,
}


def get_recipe_service(request: Request) -> RecipeService:
    """Returns the RecipeService created once during application startup."""
    return request.app.state.recipe_service


@router.post("/recommendations", response_model=RecipeResponse)
async def recommend_recipes(
    payload: RecipeRequest,
    service: Annotated[RecipeService, Depends(get_recipe_service)],
) -> RecipeResponse:
    try:
        recommendations = await service.recommend(payload)
    except RecipeServiceError as exc:
        raise HTTPException(
            status_code=ERROR_STATUS_CODES[exc.code],
            detail={"code": exc.code, "message": exc.message},
        ) from None
    return RecipeResponse(recommendations=recommendations)
