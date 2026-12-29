# Cursor account usage for custom sensors.
# Uses the Cursor session already signed in on this machine. Credentials are
# read at runtime and are never written to the config or the logs.

import base64
import datetime
import json
import logging
import os
import platform
import re
import sqlite3
import threading
import time
from pathlib import Path

import requests

logger = logging.getLogger('turing')

API_BASE = "https://api2.cursor.sh/aiserver.v1.DashboardService/"
REFRESH_SECONDS = 60
REQUEST_TIMEOUT = 10

_lock = threading.Lock()
_usage = None
_error = None
_last_attempt = 0.0


def _jwt_expiry(token):
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        return float(json.loads(base64.urlsafe_b64decode(payload)).get('exp', 0))
    except Exception:
        return 0.0


def _read_json(path):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _config_dirs():
    home = Path.home()
    system = platform.system()
    if system == 'Windows':
        return [Path(os.environ.get('APPDATA', home / 'AppData' / 'Roaming'))]
    if system == 'Darwin':
        return [home / 'Library' / 'Application Support', home / '.config']
    return [Path(os.environ.get('XDG_CONFIG_HOME', home / '.config'))]


def _ide_token(config_dir):
    db = config_dir / 'Cursor' / 'User' / 'globalStorage' / 'state.vscdb'
    if not db.exists():
        return None
    try:
        conn = sqlite3.connect(f'{db.as_uri()}?mode=ro', uri=True, timeout=2)
        try:
            row = conn.execute("SELECT value FROM ItemTable WHERE key = 'cursorAuth/accessToken'").fetchone()
        finally:
            conn.close()
        if row and row[0]:
            value = row[0].decode('utf-8') if isinstance(row[0], bytes) else str(row[0])
            return value
    except Exception:
        pass
    return None


def _candidate_tokens():
    override = os.environ.get('CURSOR_ACCESS_TOKEN', '').strip()
    if override:
        return [override]

    home = Path.home()
    tokens = []

    grok_home = Path(os.environ.get('GROK_HOME', home / '.grok'))
    session = _read_json(grok_home / 'auth.json').get('cursor::session')
    if isinstance(session, dict):
        tokens.append(session.get('key'))

    for config_dir in _config_dirs():
        tokens.append(_read_json(config_dir / 'cursor' / 'auth.json').get('accessToken'))
        tokens.append(_ide_token(config_dir))
    tokens.append(_read_json(home / '.cursor' / 'auth.json').get('accessToken'))

    now = time.time()
    valid = []
    for token in tokens:
        if isinstance(token, str) and token not in valid and _jwt_expiry(token) > now + 30:
            valid.append(token)
    valid.sort(key=_jwt_expiry, reverse=True)
    return valid


def _call(session, method, body=None):
    response = session.post(API_BASE + method, json=body or {}, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()


def _int(data, key):
    try:
        return int(data.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _tokens(data, prefix='total'):
    input_tokens = _int(data, f'{prefix}InputTokens' if prefix else 'inputTokens')
    output_tokens = _int(data, f'{prefix}OutputTokens' if prefix else 'outputTokens')
    cache_read = _int(data, f'{prefix}CacheReadTokens' if prefix else 'cacheReadTokens')
    cache_write = _int(data, f'{prefix}CacheWriteTokens' if prefix else 'cacheWriteTokens')
    cache = cache_read + cache_write
    return {
        'input': input_tokens,
        'output': output_tokens,
        'cache': cache,
        'total': input_tokens + output_tokens + cache,
    }


def _model_family(name):
    name = str(name or 'unknown')
    if name == 'default':
        return 'auto'
    name = re.sub(r'^cursor-', '', name)
    while True:
        stripped = re.sub(r'-(fast|low|medium|high|xhigh|max|thinking)$', '', name)
        if stripped == name:
            return name
        name = stripped


def _fetch(token):
    session = requests.Session()
    session.headers.update({
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json',
        'Connect-Protocol-Version': '1',
    })
    try:
        period = _call(session, 'GetCurrentPeriodUsage')
        now = datetime.datetime.now().astimezone()
        now_ms = int(now.timestamp() * 1000)
        start_ms = _int(period, 'billingCycleStart') or now_ms - 30 * 86400 * 1000
        end_ms = _int(period, 'billingCycleEnd')

        cycle = _call(session, 'GetAggregatedUsageEvents', {
            'teamId': -1, 'startDate': str(start_ms), 'endDate': str(now_ms),
        })
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today = _call(session, 'GetAggregatedUsageEvents', {
            'teamId': -1, 'startDate': str(int(midnight.timestamp() * 1000)), 'endDate': str(now_ms),
        })
        try:
            plan_info = _call(session, 'GetPlanInfo').get('planInfo') or {}
        except Exception:
            plan_info = {}
    finally:
        session.close()

    models = {}
    model_list = []
    for entry in cycle.get('aggregations') or []:
        total = _tokens(entry, prefix='')['total']
        if total:
            name = str(entry.get('modelIntent') or 'unknown')
            family = _model_family(name)
            models[family] = models.get(family, 0) + total
            model_list.append(('auto' if name == 'default' else name, total))
    model_list.sort(key=lambda item: item[1], reverse=True)

    plan = period.get('planUsage') or {}
    today_tokens = _tokens(today)
    usage = _tokens(cycle)
    usage.update({
        'today': today_tokens['total'],
        'today_tokens': today_tokens,
        'percent': float(plan.get('totalPercentUsed') or 0),
        'auto_percent': float(plan.get('autoPercentUsed') or 0),
        'api_percent': float(plan.get('apiPercentUsed') or 0),
        'plan_name': str(plan_info.get('planName') or 'Plan'),
        'models': model_list,
        'top_model': max(models, key=models.get) if models else 'none',
        'starts_at': datetime.datetime.fromtimestamp(start_ms / 1000).astimezone(),
        'resets_at': datetime.datetime.fromtimestamp(end_ms / 1000).astimezone() if end_ms else None,
        'updated_at': now,
    })
    return usage


def get_usage():
    """Return (usage, error). usage is the last successful snapshot or None.

    The first fetch blocks; later refreshes run in the background.
    """
    global _last_attempt
    with _lock:
        if not _last_attempt:
            _last_attempt = time.monotonic()
            _refresh()
        elif time.monotonic() - _last_attempt >= REFRESH_SECONDS:
            _last_attempt = time.monotonic()
            threading.Thread(target=_refresh, name='CursorUsage', daemon=True).start()
        return _usage, _error


def _refresh():
    global _usage, _error
    tokens = _candidate_tokens()
    if not tokens:
        _error = 'no login'
        logger.warning('Cursor usage: no valid Cursor session found. Sign in with the Cursor CLI.')
        return _usage, _error

    for token in tokens:
        try:
            _usage = _fetch(token)
            _error = None
            return _usage, _error
        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else 0
            _error = 'auth err' if status in (401, 403) else 'api err'
            logger.warning(f'Cursor usage: request failed with HTTP {status}')
            if status not in (401, 403):
                break
        except Exception as e:
            _error = 'offline'
            logger.warning(f'Cursor usage: {type(e).__name__}')
            break
    return _usage, _error


def format_tokens(count):
    """Compact token count of at most 5 characters, e.g. 7.6M or 519M."""
    count = float(count)
    for unit, size in (('T', 1e12), ('B', 1e9), ('M', 1e6), ('K', 1e3)):
        if count >= size * 0.9995:
            value = count / size
            if value >= 99.95:
                return f'{value:.0f}{unit}'
            return f'{value:.1f}{unit}'
    return f'{count:.0f}'
