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