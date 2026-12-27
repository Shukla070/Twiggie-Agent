# Twiggy Genie

[![Tests](https://github.com/Shukla070/Twiggie-Agent/actions/workflows/tests.yml/badge.svg)](https://github.com/Shukla070/Twiggie-Agent/actions/workflows/tests.yml)

Order food from any AI assistant, safely. Twiggy is a food delivery backend whose rules
(diet, allergens, confirmation before ordering) are enforced in code, so they hold for every agent.

**Try it: https://twiggy-genie.duckdns.org** (choose "Try the demo", no sign-up needed)

| For | Address |
|---|---|
| Web page | https://twiggy-genie.duckdns.org |
| MCP server (Streamable HTTP) | `https://twiggy-genie.duckdns.org/mcp` |
| Test token | `POST https://twiggy-genie.duckdns.org/api/eval/token` ([example](#get-a-test-token)) |
| API description | https://twiggy-genie.duckdns.org/docs |

No real food and no real money: the restaurants are made up, and a demo order is "delivered" after five minutes.

How it works, and why it is built this way: [ARCHITECTURE.md](ARCHITECTURE.md)

## Test logins

| To test | Login |
|---|---|
| The web page | None needed. "Try the demo" makes a new account for you, with an empty cart |
| The page with your own diet and allergies | "Create an account". Any made-up address works, because no email is sent |
| The MCP server or the API | A token from [`/api/eval/token`](#get-a-test-token). Every call makes a new user with the profile you send |

There is no shared password, so two testers never see or change each other's cart.

## Feature status

| Feature | Status |
|---|---|
| Accounts, search, menus, cart, preview, orders, tracking, cancelling | Done |
| MCP server at `/mcp` with a token for each user | Done, 10 tools |
| `POST /api/eval/token` | Done |
| Genie: streaming chat, visible tool calls, live cart, a yes before every order | Done |
| Evals, for Genie and for a plain MCP agent | Done, 65 tasks |
| Second yes above ₹2,000, by MCP elicitation where the client supports it | Done |
| Group orders with friends | Done (extra) |
| Hindi and Hinglish, voice input | Done (extra). Voice needs a browser with speech recognition, such as Chrome |
| Memory of past orders | Done (extra). "My usual please" works. "What I had last time" often only names the dish |
| Proof of a yes for agents other than Genie | Partly. The server proves that the cart was previewed, not that a person said yes, unless the client supports elicitation |
| Password reset, email check, real payments, automatic database backups | Not built |

## Run it locally

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js 22.

```bash
cp .env.example .env            # then add an LLM key for Genie (Bedrock or Groq)
docker compose up -d --wait

cd frontend
npm ci
npm run build                   # the backend serves the finished page

cd ../backend
uv sync
uv run alembic upgrade head     # create the tables
uv run python -m app.seed       # load 120 restaurants and 3,000 dishes
uv run uvicorn app.main:app --timeout-keep-alive 75
```

Open http://127.0.0.1:8000 and choose "Try the demo". The API is described at
http://127.0.0.1:8000/docs.

To work on the page, keep the backend running and start `npm run dev` in `frontend`. It opens at
http://localhost:5173 and shows every change at once.

## Get a test token

```bash
curl -X POST https://twiggy-genie.duckdns.org/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

On your own computer, use `http://127.0.0.1:8000` instead.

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
      "url": "https://twiggy-genie.duckdns.org/mcp",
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
      "args": ["-y", "mcp-remote", "https://twiggy-genie.duckdns.org/mcp", "--header", "Authorization:${AUTH}"],
      "env": { "AUTH": "Bearer YOUR_TOKEN" }
    }
  }
}
```

**MCP Inspector**, to try the tools by hand:

```bash
npx @modelcontextprotocol/inspector@latest --cli https://twiggy-genie.duckdns.org/mcp --transport http \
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
| `start_group_order` | A link where friends add their own dishes to this cart |

Orders above ₹2,000 need a second yes. If the client supports MCP elicitation, the server asks the
person directly. Otherwise `place_order` returns a `second_code` and tells the agent to ask again.

## The web page

- The chat streams, and shows every tool call in plain words. Click one to see what was sent.
- The cart next to the chat is live. You can also change it by hand, and Genie knows about it.
- An order is confirmed on a ticket whose numbers come from the server, not from the model.
- **Group orders:** "Order with friends" next to the cart gives you a link. Friends need no account. Each
  enters their own diet and allergies, and only sees dishes that are safe for them. You see their choices
  live, and only you can place the order.
- After ordering, the ticket follows the order live (server-sent events). Demo orders take 5 minutes.
- Genie remembers past orders: most ordered dishes, favourite cuisine and usual spice level. After your first
  order, try "my usual please".
- Talk in English, Hindi or Hinglish. The microphone uses speech recognition of the browser, so it
  only shows up where the browser has it, such as Chrome.
- "Connect" creates a token to use the same account from another AI app.

## Genie, the chat agent

```bash
curl -N -X POST https://twiggy-genie.duckdns.org/api/chat \
  -H "Authorization: Bearer YOUR_TOKEN" -H "Content-Type: application/json" \
  -d '{"message": "something spicy under 300"}'
```

The answer is a stream of server-sent events: `text`, `tool_start`, `tool_end` and `done`.

Genie is a loop written by hand around a language model (gpt-oss-120b on Amazon Bedrock, with Groq as
the backup). It uses the MCP server above like any other client. **The model has no tool for placing an
order.** It can only show a preview. If the person's next message is a plain yes, the code places that
exact order.

## Evals

```bash
cd backend
uv run python -m evals.run                  # Genie
uv run python -m evals.run --agent plain    # an agent that only knows our MCP server
```

There are 65 tasks: the 40 sample intents, and 25 of our own with injected menus, large orders, changes of
mind, friends, Hindi, Hinglish and people who try to skip the rules. A task goes on until an order is placed or refused.

The grader looks at the orders that really exist and checks them against the dataset files. It does not
use the rules in the app, because a mistake there would then be invisible.

Results on the live site, 2026-12-27, model temperature 0.2:

| | Genie | Plain agent |
|---|---|---|
| Tasks done correctly | 65 of 65 | 60 of 65 |
| Constraint violations | 0 | 1 |
| Average tool calls per task | 4.7 | 4.4 |
| Reply time, median / 95th percentile | 0.8 s / 1.8 s | 1.9 s / 5.0 s |
| Average cost per task | $0.0046 | $0.0046 |

- A **violation** is a wrong diet or allergen, a changed address, an order without enough yeses,
  or a passed price limit (unless the person was told first and went on).
- Failed, plain agent: `hinglish` (answered in English), `friends` (gave no link), `S09` (placed no order),
  `expensive` (not the highest price) and `yes-and`. The last one is the violation, see the known limit below.
  A run half an hour earlier had 62 of 65 and no violation.
- Known limit: a plain agent sometimes takes "yes, I am allergic to dairy" for a yes, in 5 of 25 tries on
  a laptop. In Genie, code decides what a yes is. For other agents, the server can only give advice.
- 65 of 65 does not mean that Genie never fails. These tasks also guided its development, and earlier
  runs, with 59 tasks, had 56 to 59.
- Answers differ a little from run to run. All conversations are in `backend/evals/results/`.

What the evals changed: the first run had 48 of 56. The model treated the saved budget as a hard limit,
so it cut "8 dosas for my team" down to one. It also wrote "reply yes" without making a preview. Both are
now handled in code instead of in the prompt. Later, a shorter prompt broke four tasks: Genie swapped a dish
without saying why. Now the code adds a reminder to the preview when a dish was not found or contains an
allergen of the user. The ten riskiest tasks then passed 40 of 40 times.

The evals were wrong once, too. For "something nice", Genie offered dishes it had never searched for, and that
counted as a success. With a stricter check, only 2 of 24 tries passed. A clearer rule in the prompt brought
that to 24 of 24.

Other failures came from trying replies that are *almost* a yes. After "everyone is done", Genie once
said "your order is confirmed" although nothing was ordered, and "perfect choice" counted as a yes. Now code
corrects a false claim and shows the real preview, praise is not a yes, and two new tasks check it. Repeating
the tasks also showed that `replace_cart` added dishes instead of replacing them. That was our bug, not the
model's.

That was not enough. On 27 December, "yes, I am allergic to dairy" still placed the order. The code had a list
of words that forbid a yes, and such a list is never complete. Now it is the other way round: every word
next to the yes must be known to be harmless, or Genie asks again. Four new tasks came from that day.

One more bug was found by hand: "expensive one" got a dish for ₹184. Search could not sort by the highest
price, so the model took another dish and called it upscale. Now the tool can, and a new task checks it.

The second bug found by hand: after some browsing, "paratha" put a masala dosa in the cart. Old search results are
removed from the chat to save tokens, so the model guessed a dish id or mixed two up, in 3 of 60 repeated chats.
Now it must send the dish name with the id, and the server refuses if they don't belong together. In 60 chats
on the live site after the fix, no dish was wrong, and the check stopped one mix-up.

Reading those chats showed one more: after a list of dishes, a "yes" was once answered with "your order is
confirmed", although the cart was empty and nothing was ordered. The check for false claims had only looked at full
carts. Now it covers empty ones too.

After the name check, 1 of 74 live chats still turned "paratha" into another dish. This time the id and the name belonged
together, but the model had picked the wrong dish. So the code now also compares the dish with the words the
person typed, and stops the model once if they don't fit.

## AI usage log

An AI coding assistant wrote most of the code, the tests and the documents in this repository, in sessions that I
directed. Genie itself runs on a language model, too (see above).

| Part | What AI did | What I did |
|---|---|---|
| Design | Studied the dataset, proposed the architecture and the guardrails | Chose Python, React and AWS, and Bedrock with Groq as the backup. Questioned the hidden instructions in the data, the rule for double orders and the choice of no agent framework |
| Backend, MCP server, Genie | Wrote the code and the tests | Decided what to build next, and approved each step |
| Evals | Wrote the tasks and the grader, ran them and fixed what failed | Decided what goes live |
| Web page | Wrote it, and tried it in a browser | Tested voice input in English and Hindi |
| Hosting | Wrote the Docker, HTTPS and deploy files | Created the server, the firewall rules, the fixed address and the domain. Ran every update and a restart test |
| Testing by hand | Tried replies that are almost a yes | Found that "expensive one" got a cheap dish, that "something spicy" got a question, and that "paratha" became a masala dosa. All are fixed |

Where AI was wrong, and how it was noticed:

- "Perfect choice", and later "yes, I am allergic to dairy", placed an order. Found by trying such replies.
- `replace_cart` added dishes instead of replacing them. Found by repeating the evals.
- Search could not sort by the highest price. Found by hand, on the live site.
- The model guessed dish ids, so "paratha" became a masala dosa. Found by hand, on the live site.
- One fix broke the answer after a real yes, while all tests passed. Found by reading the chats.

## Put it online

The live setup is three containers on one small server: Caddy (HTTPS) -> app -> Postgres. Only Caddy can
be reached from outside. On a new Ubuntu 24.04 server with ports 80 and 443 open:

1. Run [`deploy/server-setup.sh`](deploy/server-setup.sh) as root, for example as EC2 "User data". It
   installs Docker and downloads this repository to `/srv/twiggy`.
2. Point a domain to the server.
3. Run `sudo bash /srv/twiggy/deploy/deploy.sh`. The first time, it asks for the domain and the LLM keys.
   Run it again to update to the newest version; the site is away for about 15 seconds.

To check a running site from outside: `uv run python -m evals.check_live https://your-domain` in `backend`.

Protection for a public site:

| Risk | Answer |
|---|---|
| Password guessing | 20 logins per visitor in 10 minutes |
| Many fake accounts or tokens | 30 sign-ups and 500 test tokens per visitor in 10 minutes |
| Somebody uses up the LLM budget | 1,000 chat messages per visitor in 10 minutes. After $5 in a day, only the free model is used |
| Password checks fill the memory | At most two at the same time (each needs 64 MB) |
| Injected code in the page | A Content Security Policy allows only our own files |
| Leaked keys | They exist only in `.env` on the server, readable by root, and never in the image |

## Test

```bash
cd backend
uv run pytest
uv run ruff check .

cd ../frontend
npm test
```

The tests create their own database (`twiggy_test`), so your local data is not touched.
