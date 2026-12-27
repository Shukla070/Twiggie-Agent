# Architecture

Twiggy lets any AI agent order food for a person. Agents make mistakes and can be tricked by text they read,
so the design follows one rule:

> **The model proposes, the code decides.** Everything that must never happen is prevented by code that no
> prompt can change. Prompts are only used to make the conversation better.

## Overview

```mermaid
flowchart TB
    judge["Any MCP client<br/>(Cursor, a judge's agent)"]
    page["Web page<br/>(React)"]
    caddy["Caddy<br/>HTTPS, security headers"]

    subgraph app["One FastAPI process"]
        mcp["/mcp<br/>10 tools"]
        api["/api<br/>REST"]
        genie["Genie<br/>agent loop"]
        services["Services<br/>search, cart, preview, orders"]
        domain["Domain rules<br/>diet, allergens, delivery time, status"]
    end

    llm["LLM<br/>Bedrock gpt-oss-120b,<br/>Groq as backup"]
    db[("Postgres")]

    judge -- "bearer token" --> caddy
    page -- "login cookie" --> caddy
    caddy --> mcp
    caddy --> api
    api -- "chat message" --> genie
    genie -- "MCP over HTTP" --> mcp
    genie <--> llm
    mcp --> services
    api --> services
    services --> domain
    services --> db
```

- **One service layer.** The REST API and the MCP server are two doors to the same functions, so every rule holds
  for the web page, for Genie and for agents we have never seen.
- **Genie is a normal MCP client.** It uses `/mcp` with a bearer token, like any other agent. It has no private
  way in.

| Folder | What it does | May use |
|---|---|---|
| `backend/app/domain` | Pure rules, without database or network | Nothing else |
| `backend/app/services` | The actions: search, cart, preview, place, cancel | `domain`, the database |
| `backend/app/api`, `mcp_server.py` | Translate HTTP and MCP to services | `services` |
| `backend/app/agent` | Genie: loop, prompt, yes check, model client | The MCP server, over HTTP |
| `backend/evals` | Tasks that test the agents, and a grader | The public API, the dataset files |
| `frontend/src` | The page. It shows things and decides nothing | The REST API |

## How an order happens

```mermaid
sequenceDiagram
    actor P as Person
    participant G as Genie (code)
    participant L as Model
    participant M as MCP server
    participant D as Postgres

    P->>G: "a spicy dish under 300"
    G->>L: message and 9 tools (place_order is not one of them)
    L-->>G: search_restaurants, add_to_cart, preview_order
    G->>M: runs each tool
    M->>D: checks the rules, saves a confirmation
    M-->>G: confirmation_id, valid for 10 minutes
    G-->>P: ticket with dishes, total and address
    P->>G: "yes"
    Note over G: Code decides that this is a plain yes
    G->>M: place_order(confirmation_id)
    M->>D: locks the cart, checks everything again, saves the order
    G->>L: the result, so that it can tell the person
    G-->>P: order id and live status
```

### The confirmation id

`preview_order` stores a row with a random id, the user, an expiry time and a **fingerprint** of what was shown:
dishes, quantities, prices and address. `place_order` refuses if the id is unknown, belongs to someone else, has
expired, or if the fingerprint changed.

It is in code because a prompt is only a request. A model can forget "always confirm first" or be talked out of
it. It can't invent a row in our database.

The id also makes retries safe. It is unique in the `orders` table, so sending the same request twice returns the
same order instead of making a second one.

### Above ₹2,000

A second, separate yes is needed. Orders of the last 30 minutes count too, so a large order can't be split into
small ones.

- If the client supports **MCP elicitation**, the server asks the person directly, and the model can't answer.
- Otherwise `place_order` orders nothing and returns a `second_code` for the next try.
- Genie keeps that code away from the model. Only another typed yes sends it.

### Group orders

Friends open a shared link and add dishes to the host's cart. There is **still one cart, one preview and one
yes, and all three belong to the host**, so every rule above also holds here.

- Each dish is checked against the person who eats it, also at the preview and when ordering.
- The fingerprint includes who chose what. If a friend changes something after the preview, the host's yes no
  longer fits and a new preview is needed.
- Everybody waits for the same row lock, so a friend can't slip in a dish while the order is being placed.
- A friend has no account. Joining gives a token that can only change this friend's own dishes.
- The secret is behind the `#` of the link. Browsers don't send that part when they load a page, so it does not
  end up in the page request or in a referrer.
- Friends don't see the address or the allergies of others. The host doesn't see the friends' allergies.

### What this cannot prove

For an outside agent, the server sees tool calls and not the person. It can prove that this exact cart was
previewed, but not that somebody really said yes. Only elicitation and Genie's own code can check that.

## Guardrails

| Risk | What prevents it | Test |
|---|---|---|
| Dish with an allergen, or against the diet | Checked when adding, at the preview and when ordering. A request can make the profile stricter, never looser | `test_rules.py`, `test_orders.py` |
| Unknown allergen, such as "sesame" | An error. Ignoring it would give false safety | `test_rules.py` |
| Order without a preview or a yes | Confirmation id. Genie's model does not have the tool | `test_orders.py`, `test_genie.py` |
| Instructions hidden in restaurant texts | The free text is never sent to an agent. We describe a restaurant from its other fields | `test_catalogue.py` |
| A tricked agent changes the address or allergies | No tool can. An agent's token can't change the profile | `test_mcp.py`, `test_accounts.py` |
| Instructions hidden in the name of a friend | Agents only see "friend 1". The names go to the web page only | `test_groups.py` |
| A friend's dish that is not safe for them | Checked with the friend's diet and allergies, not the host's | `test_groups.py` |
| Acting for another user | The user comes from the token. No tool accepts a user id | `test_mcp.py`, `test_orders.py` |
| The same request twice, even at the same moment | A row lock and a unique column | `test_orders.py` |
| Guessed passwords, high costs, too much memory | Limits per visitor, a daily LLM budget, two password checks at a time | `test_limits.py` |

Tokens and passwords are stored only as hashes. The page never shows text as HTML, and its security header allows
only our own files.

## How Genie decides

| Situation | Behaviour | Decided by |
|---|---|---|
| There is something to search with | Search, choose, preview | Prompt |
| Nothing to search with ("something nice") | One short question | Prompt |
| The dish does not exist or is not safe | Say why, offer the closest safe dish | Prompt, with a reminder added by code |
| The model asks for a yes without a preview | The preview is made | Code |
| The model uses the saved budget as a hard limit | The limit is removed | Code |
| Is this message a yes? | A strict word check. "Yes, but make it two" and "perfect choice" are not | Code |
| The model says "it is ordered", but it is not | A correction and the real preview are added | Code |
| Too many steps | It must answer after 10 model calls | Code |

We started with more rules in the prompt. When the evals showed that a rule was not followed reliably, it moved
into code. Reminders are added to the tool result, right before the model writes, because they work better there
than at the start of a long prompt.

**Memory:** the chat is stored in Postgres. The model gets the last 12 turns, and full tool results only for the
last 2. One sentence about past orders (favourite dishes, cuisine and spice level) is calculated for each message.

## Data

```mermaid
erDiagram
    users ||--o{ auth_tokens : has
    users ||--o| carts : has
    users ||--o{ confirmations : previews
    users ||--o{ orders : places
    users ||--o| conversations : has
    users ||--o{ groups : hosts
    restaurants ||--o{ dishes : offers
    restaurants ||--o{ orders : receives
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : "is in"
    groups ||--o{ friends : "is joined by"
    friends |o--o{ cart_items : chooses
    confirmations ||--o| orders : "allows at most one"
```

| Table | Worth knowing |
|---|---|
| `users`, `auth_tokens` | Login sessions and agent tokens are different kinds with different rights |
| `restaurants`, `dishes` | The dataset, unchanged. The free-text description stays inside |
| `carts`, `cart_items` | One cart per user. Its row is the lock for everything that user changes |
| `groups`, `friends` | An open link, and who joined. Afterwards they keep the names for the order |
| `confirmations` | What was previewed, and until when it is valid |
| `orders` | Keeps its own copy of names and prices, so later price changes don't change old orders |
| `conversations` | The chat, and the preview that a yes would confirm |

**The order status is not stored.** It is calculated from the time of the order. No background job is needed, and a
restart can't leave an order stuck. The page gets every change pushed as a server-sent event.

## Evals

Tests check code, and evals check behaviour. 64 tasks run against two agents:

- **Genie**, through its chat API.
- **A plain agent** that knows only what our MCP server tells it. It stands for the agents of other people.

The grader looks at the orders that really exist, and compares them with the dataset files. It does not use our own
rules, because a mistake there would then stay hidden. Results are in the [README](README.md#evals).

## Decisions and their price

| Decision | Why | What it costs |
|---|---|---|
| Our own agent loop, no framework | One agent, nine tools, a short loop. Every step can be read and tested | No ready-made tools for long workflows |
| One agent, not several | Ordering is one short sequence. Handovers can lose "no peanuts" | One prompt has to cover everything |
| One server and one process | Easy to run and understand, and enough for this load | If it fails, the site is down. An update takes about 15 seconds |
| Stateless MCP | A restart breaks no client | Older clients can't be asked a question during a call, so there is the `second_code` |
| Random tokens instead of JWT | They can be switched off at once | One database lookup for each request |
| Food rules in Python instead of SQL | They exist in one place only | Fine for 500 dishes in a city, not for millions |
| The page asks every 4 seconds for news of a group order | Simple, and only while a group is open | Up to 4 seconds late, and more requests than a pushed update |
| Free delivery, 25 km limit, road distance = 1.3 × straight line at 25 km/h | The brief leaves these open | Less realistic |

## Known limits, and what comes next

- **Three things live in the memory of the process:** the request limits, the daily LLM budget, and which users are
  waiting for an answer. They must move to Redis or Postgres before a second copy of the app can run.
- **A group link works until the host orders or stops it.** It has no end time.
- **No automatic database backups yet.** A managed Postgres would be the first step for real users.
- **No password reset and no email check**, because this is a demo.
- **The evals guided the development**, so a full score does not promise the same for new tasks.
- **Voice input** uses the speech recognition of the browser, which not every browser has.
