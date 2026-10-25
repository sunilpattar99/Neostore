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