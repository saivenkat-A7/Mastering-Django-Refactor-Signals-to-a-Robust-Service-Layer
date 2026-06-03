# Mastering Django: Refactor Signals to a Robust Service Layer

A production-grade Django project that demonstrates—and then fixes—the most common misuse of Django's signal system. The project walks through three phases:

1. **Phase 1** – Signal-based implementation (the "magic" approach)
2. **Phase 2** – Uncovering signal pitfalls through failing tests
3. **Phase 3** – Refactoring to an explicit, testable Service Layer

---

## Table of Contents

- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Quick Start (Docker)](#quick-start-docker)
- [Local Development (without Docker)](#local-development-without-docker)
- [Running the Tests](#running-the-tests)
- [Running the Benchmark](#running-the-benchmark)
- [Architecture Overview](#architecture-overview)
- [Core Requirements Checklist](#core-requirements-checklist)
- [Key Concepts](#key-concepts)

---

## Project Structure

```
signal_project/
├── docker-compose.yml          # Orchestrates db + app services
├── Dockerfile                  # Multi-stage Python 3.11 image
├── entrypoint.sh               # Runs migrations, then starts gunicorn
├── requirements.txt
├── .env.example                # Template — copy to .env before running
├── .env                        # Local dev values (not committed in real projects)
├── manage.py
│
├── signal_project/             # Django project package
│   ├── settings.py
│   ├── urls.py                 # Includes /health/ endpoint for Docker healthcheck
│   └── wsgi.py
│
└── orders/                     # Main application
    ├── models.py               # Order + UserStats models
    ├── signals.py              # Phase 1 receiver (kept for test demos; NOT auto-registered)
    ├── apps.py                 # OrdersConfig — signal import REMOVED in Phase 3
    ├── services.py             # Phase 3 service layer (create_order, bulk_create_orders_optimized)
    ├── migrations/
    │   └── 0001_initial.py
    ├── management/
    │   └── commands/
    │       └── benchmark_updates.py   # Phase 4 benchmark command
    └── tests/
        ├── test_signals.py     # Phase 1 & 2 tests (signal behaviour + traps)
        └── test_services.py    # Phase 3 tests (service layer verification)
```

---

## Prerequisites

| Tool | Version |
|------|---------|
| Docker | 20.x+ |
| Docker Compose | v2.x (`docker compose`) or v1.x (`docker-compose`) |
| Python *(for local dev only)* | 3.11+ |
| PostgreSQL *(for local dev only)* | 15+ |

---

## Quick Start (Docker)

### 1. Clone & configure

```bash
git clone <your-repo-url>
cd signal_project

# Copy the example env file and adjust if needed
cp .env.example .env
```

The provided `.env` already contains sensible development defaults — no changes needed to get started.

### 2. Build and start

```bash
docker-compose up --build
```

Docker Compose will:
- Start the **`db`** PostgreSQL service and wait until it passes its `pg_isready` healthcheck.
- Build the **`app`** image and run `entrypoint.sh`, which:
  - Waits for the DB to be reachable.
  - Runs `python manage.py migrate --noinput`.
  - Starts `gunicorn` on port **8000**.

### 3. Verify

```bash
# Both containers should reach "healthy" within ~2 minutes
docker-compose ps

# Health endpoint
curl http://localhost:8000/health/
# → {"status": "ok"}

# Confirm migrations ran
docker-compose exec db psql -U signal_user -d signal_db -c "\dt"
```

### 4. Stop

```bash
docker-compose down          # keep volume
docker-compose down -v       # also delete DB data
```

---

## Local Development (without Docker)

```bash
# 1. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set environment variables (or export them manually)
export SECRET_KEY="local-dev-secret"
export DEBUG=True
export POSTGRES_DB=signal_db
export POSTGRES_USER=signal_user
export POSTGRES_PASSWORD=signal_password
export DB_HOST=localhost
export DB_PORT=5432

# 4. Create the database (assuming PostgreSQL is running locally)
createdb signal_db

# 5. Run migrations
python manage.py migrate

# 6. Start the dev server
python manage.py runserver
```

---

## Running the Tests

```bash
# Inside Docker
docker-compose exec app python manage.py test orders --verbosity=2

# Local
python manage.py test orders --verbosity=2
```

### What the tests cover

| Test File | Class | What it proves |
|-----------|-------|----------------|
| `test_signals.py` | `SignalBasicFunctionalityTest` | Signal receiver correctly updates `UserStats` on `Order.objects.create()` |
| `test_signals.py` | `SignalBulkOperationBypassTest` | **Trap 1** — `QuerySet.update()` bypasses `post_save`, leaving stats stale |
| `test_signals.py` | `SignalIsolationDemonstrationTest` | **Trap 2** — `tearDown` calls `post_save.disconnect()` to prevent cross-test contamination |
| `test_services.py` | `CreateOrderServiceTest` | Service layer creates `Order` + updates `UserStats` atomically; raw `Order.objects.create()` does NOT update stats (signal removed) |
| `test_services.py` | `BulkCreateOrdersOptimizedTest` | `bulk_create_orders_optimized()` produces correct counts and totals |

---

## Running the Benchmark

```bash
# Inside Docker
docker-compose exec app python manage.py benchmark_updates

# Local
python manage.py benchmark_updates
```

### Expected output format

```
Signal approach time: 3.8241s
Optimized service time: 0.0412s
Speedup factor: 92.82x
```

*(Actual numbers vary by hardware and DB latency.)*

The **Signal Simulation** approach loops 1 000 times calling `Order.objects.create()` + an individual `UserStats` update — exactly 2 000 extra DB round-trips.

The **Optimised Service** approach issues a single `bulk_create()` and one `UPDATE` with `F()` expressions — only 2 DB hits total.

---

## Architecture Overview

### Phase 1 — Signal-based (implicit)

```
View / API
   │
   └─► Order.objects.create()
            │
            ▼
       [post_save fires]
            │
            ▼
       update_user_stats_on_order_save()
            │
            ▼
       UserStats.save()
```

**Problems:**
- Hidden side-effects ("spooky action at a distance").
- Bypassed by `QuerySet.update()`, `bulk_create()`, `QuerySet.delete()`.
- Requires careful `disconnect()` in every test that touches `Order`.
- No transactional guarantee between `Order` and `UserStats` writes.

### Phase 3 — Service Layer (explicit)

```
View / API
   │
   └─► services.create_order(user, total)
            │
            ├─► Order.objects.create()       ─┐
            │                                 │  transaction.atomic()
            └─► UserStats update              ─┘
```

**Advantages:**
- Explicit — callers know exactly what `create_order` does.
- Testable — no global signal state; standard Django `TestCase` is sufficient.
- Transactionally safe — `atomic()` guarantees all-or-nothing.
- Bulk-friendly — `bulk_create_orders_optimized()` shows how to do N inserts + 1 update.

---

## Core Requirements Checklist

| # | Requirement | Status |
|---|-------------|--------|
| 1 | Docker Compose with `db` (PostgreSQL) + `app` services | ✅ |
| 1a | `app` waits for `db` via `depends_on: condition: service_healthy` | ✅ |
| 1b | Both services have `healthcheck` | ✅ |
| 1c | Migrations run automatically on startup | ✅ |
| 2 | `.env.example` with all required variables | ✅ |
| 3 | `Order` + `UserStats` models match schema specification | ✅ |
| 4 | `post_save` signal receiver in `orders/signals.py` | ✅ |
| 4a | `OrdersConfig.ready()` imports signals (Phase 1) | ✅ (shown, then removed) |
| 5 | `test_bulk_update_bypasses_signal` test | ✅ |
| 6 | `tearDown` calls `post_save.disconnect()` for test isolation | ✅ |
| 7 | Service layer in `orders/services.py`; signal import removed from `apps.py` | ✅ |
| 8 | `test_services.py` verifies service layer | ✅ |
| 9 | `benchmark_updates` management command | ✅ |
| 10 | Benchmark output matches `Signal approach time: Xs / Optimized service time: Xs / Speedup factor: Xx` | ✅ |

---

## Key Concepts

### Why `QuerySet.update()` bypasses signals

`QuerySet.update()` translates directly to a SQL `UPDATE` statement. It never instantiates individual model objects and never calls `.save()`, so Django's `pre_save` / `post_save` machinery is never invoked.

```python
# This DOES trigger post_save:
Order.objects.create(user=user, total=100)

# This does NOT trigger post_save:
Order.objects.filter(user=user).update(status='shipped')

# This does NOT trigger post_save:
Order.objects.bulk_create([Order(user=user, total=50), ...])
```

### Why `transaction.atomic()` matters

Without `atomic()`, if `UserStats.save()` raises an exception after `Order.objects.create()` has already committed, you end up with an `Order` row but no updated `UserStats` — silent data corruption. `atomic()` rolls back both writes together.

### When signals ARE appropriate

Signals are fine for **non-critical, decoupled side-effects** where failure is tolerable:

- Invalidating a cache.
- Sending a notification to an external webhook.
- Updating a search index (Elasticsearch, Meilisearch).

Signals are **not** appropriate for core business logic that must stay consistent with the triggering operation.
