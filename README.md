# Kitchen Assistant

An AI-powered recipe recommendation API that helps users find recipes based on the ingredients they have available, their culinary preferences, dietary restrictions, and cooking time.

The project explores practical AI engineering patterns using LangChain, tool calling, structured output, and external API integration.

## Features

- Recipe search using the Spoonacular API.
- AI-powered recipe selection and ranking.
- Dietary restrictions enforced by application-level validation.
- Structured JSON responses.
- Asynchronous API built with FastAPI.

## Architecture

The application combines deterministic Python logic with LLM capabilities:

1. **Request validation:** FastAPI validates the user's input.
2. **Search criteria preparation:** Python normalizes ingredients and prepares validated search filters.
3. **Tool calling:** Gemini uses LangChain tool calling to request the `search_recipes` tool.
4. **External search:** Python executes the tool, which calls the Spoonacular API.
5. **Eligibility validation:** Python applies deterministic checks, including cooking time, dietary restrictions, and required recipe data.
6. **Recipe selection:** Gemini uses structured output to select and rank eligible recipes and provide recommendation reasons.
7. **Response construction:** Python validates the selected recipe IDs and builds the final API response using the original recipe data.

The LLM does not control dietary restrictions or determine recipe eligibility. Those responsibilities remain in the application code.

## Tech Stack

- Python
- FastAPI
- LangChain
- OpenRouter / Gemini
- Spoonacular API
- Pydantic
- HTTPX
- Pytest
- Ruff
- Docker Compose

## Getting Started

### Prerequisites

- Docker and Docker Compose
- An [OpenRouter API key](https://openrouter.ai/)
- A [Spoonacular API key](https://spoonacular.com/food-api)

### Configuration

Create your local environment file:

```bash
cp .env.example .env
```

Set the following values in `.env`:

```env
API_PORT=8022
OPENROUTER_API_KEY=your_openrouter_api_key
LLM_MODEL=google/gemini-2.5-flash-lite
SPOONACULAR_API_KEY=your_spoonacular_api_key
```

### Run the API

Build and start the application:

```bash
docker compose up --build -d api
```

The API will be available at:

```text
http://localhost:8022
```

If you change `API_PORT` in `.env`, use that port instead.

Interactive API documentation is available at:

```text
http://localhost:8022/docs
```

## Example Request

Send a `POST` request to `/api/v1/recipes/recommendations`:

```json
{
  "ingredients": [
    "chicken breast",
    "rice",
    "onion",
    "tomato",
    "olive oil"
  ],
  "preferences": [
    "Mediterranean"
  ],
  "dietary_restrictions": [],
  "max_cooking_time": 45,
  "max_results": 3
}
```

Request fields:

| Field | Required | Description |
|---|---|---|
| `ingredients` | Yes | Available ingredients. |
| `preferences` | No | Culinary preferences, using supported Spoonacular cuisines. |
| `dietary_restrictions` | No | Dietary restrictions. |
| `max_cooking_time` | No | Maximum cooking time in minutes. |
| `max_results` | No | Maximum number of recommendations (1–5, default: 3). |

Supported dietary restrictions currently include `vegetarian`, `vegan`, `gluten-free`, and `dairy-free`.

Dietary checks rely on the information provided by Spoonacular. They do not guarantee the absence of allergens, traces, or cross-contamination.

## Development

### Run tests

```bash
docker compose exec api pytest
```

### Run Ruff checks

```bash
docker compose exec api ruff check .
```

### Check formatting

```bash
docker compose exec api ruff format --check .
```

### Apply formatting

```bash
docker compose exec api ruff format .
```

## Claude Code

Claude Code is available inside the API container:

```bash
docker compose exec api claude
```

## Project Structure

```text
api/
  app/
    clients/      # External API clients
    models/       # Pydantic models and schemas
    routers/      # FastAPI endpoints
    services/     # Application workflow and business logic
    tools/        # LangChain tools
  tests/
docker/
compose.yaml
.env.example
CLAUDE.md
README.md
```