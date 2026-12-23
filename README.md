# Twiggy Genie

Order food from any AI assistant, safely. Twiggy is a food delivery backend whose rules
(diet, allergens, confirmation before ordering) are enforced in code, so they hold for every agent.

**Status:** the commerce API and the MCP server are ready. The Genie web agent and the evals are next.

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

## Connect an AI assistant

The MCP server uses Streamable HTTP at `/mcp`. Every request needs the token from the step above.

**Cursor** and other clients that support remote servers (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN" }
    }
  }
}
```

**Desktop apps that only start local servers** can use the `mcp-remote` bridge (needs Node.js):

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://127.0.0.1:8000/mcp", "--header", "Authorization:${AUTH}"],
      "env": { "AUTH": "Bearer YOUR_TOKEN" }
    }
  }
}
```

**MCP Inspector**, to try the tools by hand:

```bash
npx @modelcontextprotocol/inspector@latest --cli http://127.0.0.1:8000/mcp --transport http \
  --header "Authorization: Bearer YOUR_TOKEN" \
  --method tools/call --tool-name search_restaurants --tool-arg query=dosa
```

### Tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds open restaurants that deliver to the user, with dishes that are safe for them |
| `get_menu` | One menu, split into safe and blocked dishes |
| `add_to_cart` | Adds a dish. Refuses dishes that break the diet or allergies |
| `update_cart_item` | Changes a quantity. 0 removes the dish |
| `view_cart` | Items, total and delivery time |
| `preview_order` | Final summary and a `confirmation_id`. Does not order |
| `place_order` | Needs a valid `confirmation_id` for the exact same cart, at most 10 minutes old |
| `track_order` | Current status |
| `cancel_order` | Works until the restaurant starts preparing |

Orders above ₹2,000 need a second yes. If the client supports MCP elicitation, the server asks the
person directly. Otherwise `place_order` returns a `second_code` and tells the agent to ask again.

## Test

```bash
cd backend
uv run pytest
uv run ruff check .
```

The tests create their own database (`twiggy_test`), so your local data is not touched.
