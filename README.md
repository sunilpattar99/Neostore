# NeoStore

A full-stack e-commerce backend built with Django REST Framework, developed as a capstone project.

## Setup
1. `python -m venv venv && source venv/bin/activate`
2. `pip install -r requirements.txt`
3. `python manage.py migrate`
4. `python manage.py runserver`

## Auth Module
- POST /api/users/register/
- POST /api/users/login/
- POST /api/users/login/refresh/
- GET/PATCH /api/users/profile/
- POST /api/users/reset-password/
- POST /api/users/reset-password-confirm/

## Product Catalog
- `GET  /api/catalog/products/` list (supports `?search=`, `?category=`, `?min_price=`, `?max_price=`, `?in_stock=`, `?ordering=price`, `?page=`)
- `GET  /api/catalog/products/<slug>/` product details
- `POST/PUT/PATCH/DELETE /api/catalog/products/` admin only
- `GET  /api/catalog/categories/` and `/api/catalog/categories/<slug>/products/`
- Seed sample data: `python manage.py seed_catalog` (use `--clear` to reset)

## Cart & Checkout
All endpoints require a JWT (`Authorization: Bearer <access>`).

| Method | Endpoint | Description |
|---|---|---|
| GET | /api/cart/ | View cart (served from cache when warm) |
| DELETE | /api/cart/ | Clear cart |
| POST | /api/cart/items/ | Add item `{product_id, quantity}` |
| PATCH | /api/cart/items/<product_id>/ | Change quantity |
| DELETE | /api/cart/items/<product_id>/ | Remove item |
| POST | /api/cart/checkout/ | Create checkout draft with shipping address |
| GET | /api/cart/checkout/<id>/ | View own draft |

Caching: set `REDIS_URL` in `.env` to use Redis; otherwise local memory is used.
Benchmark: `python manage.py bench_cart`

## Orders & Payments
| Method | Endpoint | Description |
|---|---|---|
| POST | /api/orders/ | Create order from `{checkout_id}` (reserves stock, idempotent) |
| GET | /api/orders/ | My orders (`?status=PAID`, paginated) |
| GET | /api/orders/<order_number>/ | Order details |
| GET | /api/orders/<order_number>/tracking/ | Status timeline |
| POST | /api/orders/<order_number>/cancel/ | Cancel an unpaid order |
| POST | /api/orders/<order_number>/status/ | Admin: PROCESSING / SHIPPED / DELIVERED |
| POST | /api/payments/ | Start payment `{order_number, method}` |
| GET | /api/payments/<id>/ and `/receipt/` | Payment status and receipt |
| POST | /api/payments/webhook/ | Gateway callback (HMAC-signed, no JWT) |

Unpaid orders expire after `ORDER_PAYMENT_WINDOW_MINUTES` (default 30): `python manage.py expire_orders`.
Dev payment simulation: `python manage.py simulate_payment <reference> [--outcome failure]`.
Set `PAYMENT_WEBHOOK_SECRET` in `.env`.

## Async processing & notifications
Run alongside `runserver` (add `-P solo` to the worker on Windows):
```
celery -A neostore worker -l info
celery -A neostore beat -l info
```
No Redis handy? Set `CELERY_TASK_ALWAYS_EAGER=True` in `.env` and tasks run inline.

| Event | Email |
|---|---|
| user.registered | Welcome |
| order.placed / paid / shipped / delivered / cancelled | One email each |
| order.processing | Published, no email |

- `GET /api/notifications/` - my notification history (`?status=`, `?event_type=`)
- `EVENT_BACKEND=kafka` + `python manage.py consume_events` switches the transport to Kafka.
- Unpaid orders expire automatically via Celery beat (`orders.expire_unpaid_orders`, every 60s).

### Search
On PostgreSQL, `?search=` uses ranked full-text search (stemming, name weighted above description,
`"phrase"` and `-exclude` syntax) backed by a GIN index. On SQLite it falls back to `icontains`.
```
python manage.py seed_bulk --count 100000
python manage.py bench_search --explain
python manage.py rebuild_search      # after any bulk import
```

## Production hardening
- `GET /api/health/` returns 200 `ok`/`degraded`, or 503 if the database is down
- Auth endpoints are limited to 10 requests/min per client; other endpoints 60/min anonymous, 300/min per user
- All configuration comes from the environment (see `.env.docker.example`); the app refuses to start without `SECRET_KEY` when `DEBUG=False`
- `python manage.py check --deploy` documents the security posture

## Running with Docker
```
cp .env.docker.example .env.docker            # then edit the secrets
docker compose --profile local up --build -d  # app + postgres + redis + mailpit + nginx
```
App: http://localhost:8080  |  Email inbox: http://localhost:8025

On AWS (database = RDS), run without `--profile local`; see `deploy/`.
CI runs the test suite on PostgreSQL for every push (`.github/workflows/ci.yml`).