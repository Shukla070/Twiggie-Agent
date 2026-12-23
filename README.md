# Twiggy Genie

Order food from any AI assistant, safely. Twiggy is a food delivery backend whose rules
(diet, allergens, confirmation before ordering) are enforced in code, so they hold for every agent.

**Status:** the commerce API is ready. The MCP server, the Genie web agent and the evals are next.

## Run it locally

You need Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d --wait

cd backend
uv sync
uv run alembic upgrade head     # create the tables
uv run python -m app.seed       # load 120 restaurants and 3,000 dishes
uv run uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs to try the API in the browser.

## Get a test token

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

This creates a fresh user and returns `{"token": "..."}`. Send it as `Authorization: Bearer <token>`.

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: any of `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`
- `city`: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune

## Test

```bash
cd backend
uv run pytest
uv run ruff check .
```

The tests create their own database (`twiggy_test`), so your local data is not touched.
