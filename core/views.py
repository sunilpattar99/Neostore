from django.shortcuts import render

# Create your views here.
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@require_safe
@never_cache
def health(request):
    """
    Probe for Docker, nginx and AWS load balancers.
    The database is required (503 if it is down). The cache is optional, because the app
    falls back to the database when Redis is unavailable: that is "degraded", still 200.
    """
    checks = {}

    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        checks['database'] = 'ok'
    except Exception:
        checks['database'] = 'down'

    try:
        cache.set('health:probe', 'pong', 10)
        checks['cache'] = 'ok' if cache.get('health:probe') == 'pong' else 'down'
    except Exception:
        checks['cache'] = 'down'

    if checks['database'] != 'ok':
        overall, code = 'unhealthy', 503
    elif checks['cache'] != 'ok':
        overall, code = 'degraded', 200
    else:
        overall, code = 'ok', 200
    return JsonResponse({'status': overall, 'checks': checks}, status=code)