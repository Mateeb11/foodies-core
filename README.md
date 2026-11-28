# foodies-core

The domain library of **Foodies**, an AI food-ordering assistant whose taste profile follows the user
across restaurants. It owns the models, the rules (recommendation scoring, preference conventions,
order status) and the data access. It has no LLM calls and no web framework: the agent is one consumer,
tests and scripts are others.

```sh
uv pip install "foodies-core @ git+https://github.com/Mateeb11/foodies-core.git@v0.1.5"
```

## Live demo

- App: **https://foodies-taste.vercel.app** (sign in with a demo account below; credentials are provided privately)
- Agent API: https://foodies-agent.onrender.com (`/health`). Free tier: it sleeps when idle, so the first
  request after a while takes up to about a minute; the app shows a "waking up" note and retries.

## Layering

```mermaid
flowchart LR
  A["consumer<br/>(foodies-agent, scripts, tests)"] --> F["Foodies facade<br/>one per request"]
  F --> S["services/*<br/>RestaurantService, RecommendationService, …"]
  S --> P["repositories.py<br/>typing.Protocol interfaces"]
  S --> PURE["pure logic<br/>scoring · status · text · geo"]
  P -. implemented by .-> SB["supabase_repo.py<br/>(the only supabase import)"]
  P -. implemented by .-> FK["tests/fakes.py<br/>(in-memory)"]
  SB --> DB[("Supabase<br/>PostgREST + RLS")]
```

- **Services** depend only on the Protocols in `repositories.py`. They never see a table name.
- **`supabase_repo.py`** is the single module that imports `supabase` and knows table, view and RPC names.
- **Pure modules** (`scoring.py`, `status.py`, `text.py`, `geo.py`) do no I/O and are unit-tested directly.
- **Security lives in the database** (row-level security). Core runs every query with the caller's JWT,
  so a bug here cannot leak another user's data. Only settings and Vault keys use the service role.

```python
from foodies_core import CoreConfig, Foodies

cfg = CoreConfig.from_env()                                  # SUPABASE_URL, SUPABASE_ANON_KEY, [SUPABASE_SERVICE_ROLE_KEY]
f = await Foodies.for_user(cfg, jwt, user_id=claims["sub"])  # RLS as that user (core does not verify the JWT)
rec = await f.recommendations.recommend(restaurant_id, query="something creamy")
svc = await Foodies.for_service(cfg)                         # service role: only .settings.get() / .settings.get_key()
```

### How to swap the database

Write one class per Protocol in `repositories.py` (ten small classes: restaurants, menu, preferences,
taste, orders, ratings, conversations, profiles, summaries, settings), bundle them in an object with
those attribute names, and build the facade with `Foodies(my_repos, user_id)`. Nothing else changes:
services, scoring and the agent stay as they are. `tests/fakes.py` is a complete in-memory example
(about 400 lines). Two things the database must provide that a new backend has to reproduce: the
per-user access rules (RLS today) and the rules currently inside RPCs — preference supersede, order
price snapshots, "rate only when served" — plus the `taste_affinity` aggregation (the fake shows it in Python).

## Public API

`Foodies` exposes these services (all async):

| Service | Key methods |
|---|---|
| `restaurants` | `list()`, `get(id)`, `find(query)` fuzzy EN/AR name match, `nearby(lat, lng)`, `resolve_location(lat, lng)` geofence |
| `menu` | `for_restaurant(id)`, `search(id, query, category, max_price, vegetarian_only, constraints)`, `get(id)`, `cards(ids)` |
| `recommendations` | `recommend(restaurant_id, query, category, max_price, limit)` → candidates with reasons + hidden groups |
| `preferences` | `active()`, `history(user_id?)`, `remember(kind, subject, …)`, `remember_change(…)` (also returns the superseded row), `forget(id)`, `forget_by_subject(kind, subject)`, `constraints()` |
| `taste` | `profile(user_id?)`, `prompt_context(current_restaurant)` (compact text for the system prompt) |
| `orders` | `propose(restaurant_id, lines)`, `confirm(id)`, `cancel(id)`, `get(id)` (status derived), `recent()` |
| `ratings` | `rate(order_id, [RatingIn])` |
| `conversations` | `start`, `get`, `list_mine`, `transcript`, `rename`, `delete`, `set_current_restaurant`, `log_user_message`, `log_assistant_message`, `feedback` |
| `profiles` | `me()`, `update_me(display_name, locale)` |
| `settings` | `get()`, `update(AgentSettingsPatch)`, `key_status()`, `set_key`, `delete_key`, `get_key` (service role) |
| `admin` | `users()`, `user_detail(id)`, `conversations()`, `transcript(id)`, `feedback_stats()`, `save_summary()`, `overview()` (platform-wide numbers for the admin landing page, computed from the admin reads above) |

Errors are `NotFound`, `NotAllowed`, `InvalidInput`, `Conflict`, `UpstreamError` (each has a `code`).
Models are pydantic v2 (`foodies_core.models`).

## How recommendations are scored

`scoring.recommend(...)` is pure and deterministic. For one restaurant's menu:

1. **Hard filter** — never shown, reported in `hidden` grouped by reason: unavailable items, any allergen
   the user has, items outside their diet (vegetarian / vegan / pescatarian), items containing a strong
   (−2) dislike. An allergen is hidden even if everything else about the dish is a perfect match.
2. **Score** the rest, using affinities `A` that the database aggregates from every rating, order and
   liked term across all restaurants (recency-weighted, half-life ≈ 31 days):

   ```
   score = 3.0·A[dish_family] + 1.0·A[cuisine] + 0.5·Σ A[tag] (4 strongest) + 0.5·A[spice level]
         + 1.5·Σ strength/2 for liked/disliked subjects in the item's ingredients/tags/family/category
         + 2.0 if the request text matches the item
         − 1.0 per spice level above the user's max − 2.0 if a main is over the user's budget
   ```

   The `dish_family` term is what makes taste portable: Butter Chicken at one restaurant and Murgh
   Makhani at another share the family `butter_chicken`. Ties: mains first, then cheaper, then by name.
3. **Reason** — one line, the first rule that applies: same dish rated before; same `dish_family` as an
   item rated ≥ 4★ (preferring another restaurant): *"You rated the Butter Chicken at Spice Route 5★ — this
   is the closest match here."*; shares a protein/flavour tag with a loved item; a stated like; the request
   text; a cuisine they enjoy; otherwise *"A popular main that fits your preferences."*
   **Warnings** flag spice over the user's limit, over budget, or a dish family they rated ≤ 2★.

Preferences are never overwritten: remembering a new value for the same (kind, subject) supersedes the
old row (kept as history). Order status is derived, not stored: confirmed → preparing after 10 s → served
after 30 s (`status.py`, mirrored by the database's "rate only when served" rule).

## Tests

```sh
uv sync
uv run pytest                     # unit tests (fakes) — integration tests are skipped
set -a; . ../.env; set +a         # SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, DEMO_PASSWORD
uv run pytest tests/integration   # signs in as the seeded demo users against the hosted project
```

Unit tests reproduce every persona demo with fixture data (cross-restaurant reasons, allergen and diet
filtering, budget and spice penalties, supersede, status derivation, geofence, Arabic/English matching).
Integration tests check the same demos on the real seed, user isolation under RLS, admin views, and a
full write flow (memory → order → wait until served → rate → new recommendation) as the empty user
Yousef, cleaned up afterwards with the service role.

### Run the tests with Docker

foodies-core is a library, not a service, so its Docker image only runs the test suite in a clean environment.

```sh
docker build -t foodies-core-tests .
docker run --rm foodies-core-tests                      # unit tests; integration tests are skipped
docker run --rm --env-file ../.env foodies-core-tests   # also runs the integration tests against the hosted project
```

## Known limitations

- `Foodies.for_user` builds a Supabase client per call. A long-running consumer should share one HTTP client
  (the agent passes one pooled HTTP/2 client; see its README, "Performance").
- Filtering, search and geo maths run in Python over a whole menu — fine for ~15 items per restaurant,
  not for a large catalogue.
- Subject normalisation is a small synonym table, and the free-text search is token matching, not
  semantic search. Arabic search relies on the Arabic item name only.
- Reasons are English; the agent's LLM translates them when replying in Arabic.
- Admin access is enforced by RLS; the admin service itself trusts the JWT it is given.

## Part of Foodies

[foodies-db](https://github.com/Mateeb11/foodies-db) → [foodies-core](https://github.com/Mateeb11/foodies-core) → [foodies-agent](https://github.com/Mateeb11/foodies-agent) → [foodies-web](https://github.com/Mateeb11/foodies-web). Each layer only talks to the next one.

**Start here:** the [foodies-agent README](https://github.com/Mateeb11/foodies-agent#start-here) has the overview, the Part 2 challenge, key decisions and eval results.
