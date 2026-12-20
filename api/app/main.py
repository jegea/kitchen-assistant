import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2
from app.clients.llm_client import create_chat_model
from app.clients.spoonacular_client import SPOONACULAR_API_BASE_URL, SpoonacularClient
from app.routers import health, recipes
from app.services.recipe_service import RecipeService
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Creates one shared HTTP client for the application's lifetime and closes it
    on shutdown. The Spoonacular client and recipe service are built once here.
    """
    api_key = os.getenv("SPOONACULAR_API_KEY")
    if not api_key:
        raise RuntimeError("SPOONACULAR_API_KEY must be set.")

    http_client = httpx2.AsyncClient(base_url=SPOONACULAR_API_BASE_URL)
    app.state.http_client = http_client
    app.state.recipe_service = RecipeService(
        SpoonacularClient(api_key=api_key, client=http_client),
        chat_model=create_chat_model(),
    )
    try:
        yield
    finally:
        await http_client.aclose()


app = FastAPI(
    title="Kitchen Assistant API",
    description="An AI-powered cooking assistant.",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(recipes.router)
app.include_router(health.router)
