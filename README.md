# Kitchen Assistant Development Setup

This project uses Docker Compose to manage the development environment.

## Setup

1. Ensure you have Docker and Docker Compose installed.
2. Set up your environment variables by copying `.env.example` to `.env` and filling in `OPENROUTER_API_KEY`.

## Running the Application

To start the API server, run:

```bash
docker compose up api
```

## Running Claude Code

Claude Code is now integrated directly into the API container. You can start an interactive Claude Code session within the running API container using the following command:

```bash
docker compose exec api claude
```

This will provide you with a terminal inside the API container where you can execute commands and interact with Claude Code.

## Development Commands

Once Claude Code is running inside the container, you can execute the following commands:

- **Run tests:**
  ```bash
  docker compose exec api python -m pytest
  ```

- **Ruff checks:**
  ```bash
  docker compose exec api ruff check .
  ```

- **Ruff format check:**
  ```bash
  docker compose exec api ruff format --check .
  ```

- **Fix format errors:**
  ```bash
  docker compose exec api ruff format .
  ```

- **API server and HTTP requests:**
  You can interact with the API server by sending HTTP requests to `http://localhost:${API_PORT:-8022}` (or the port specified in your `.env` file).

## Project Structure

- `api/`: Contains the FastAPI application code.
- `docker/`: Contains Docker-related configurations.
- `compose.yaml`: Docker Compose configuration file.
- `.env`: Environment variables file (create from `.env.example`).
