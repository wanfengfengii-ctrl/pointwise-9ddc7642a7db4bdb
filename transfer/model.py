"""载膜转印：横带解析、两台联络与公共术语。"""
import json
import os
import threading
from http.client import HTTPConnection, HTTPException
from urllib.parse import quote

from workshop_protocol import Problem, integer_pair


PENDING_STATE = 'pending'
FINAL_STATES = ('used', 'returned')


class PeerUnavailable(Exception):
    """乙台未给出可核实的结果（联络失败或尚未裁决）。"""


_context = threading.local()


def set_context(station=None, peer=None):
    _context.station = station
    _context.peer = peer


def station_id():
    configured = getattr(_context, 'station', None)
    if configured is not None:
        return configured
    value = os.environ.get('WORKSHOP_STATION_ID')
    return value if value else None


def peer_url():
    configured = getattr(_context, 'peer', None)
    if configured is not None:
        return configured
    value = os.environ.get('WORKSHOP_PEER_URL')
    return value if value else None


def quote_segment(value):
    return quote(value, safe='')


def _origin(url):
    for prefix in ('http://', 'https://'):
        if url.startswith(prefix):
            host_port = url[len(prefix):].split('/', 1)[0]
            break
    else:
        raise PeerUnavailable('peer url is not an http origin')
    host, separator, port_text = host_port.rpartition(':')
    if not separator:
        host, port_text = host_port, ''
    try:
        port = int(port_text) if port_text else 80
    except ValueError as error:
        raise PeerUnavailable('peer url has a bad port') from error
    return host, port


def call_peer(base_url, method, path, body=None):
    """Return (status, decoded_body) for any HTTP answer; raise PeerUnavailable."""
    host, port = _origin(base_url)
    from workshop_protocol import json_text
    data = None if body is None else json_text(body).encode('utf-8')
    headers = {'Content-Type': 'application/json'}
    try:
        from contextlib import closing
        with closing(HTTPConnection(host, port, timeout=5)) as connection:
            connection.request(method, path, body=data, headers=headers)
            with connection.getresponse() as response:
                raw = response.read()
                status = response.status
    except (OSError, HTTPException) as error:
        raise PeerUnavailable(str(error)) from error
    if not raw:
        decoded = None
    else:
        try:
            decoded = json.loads(raw.decode('utf-8'))
        except (UnicodeError, ValueError) as error:
            raise PeerUnavailable('peer returned a malformed body') from error
    return status, decoded


def parse_band(value, error='invalid_band'):
    if not isinstance(value, list) or len(value) != 3:
        raise Problem(error)
    row, start, end = value
    if any(type(item) is not int for item in (row, start, end)):
        raise Problem(error)
    if row < 0 or start < 0 or end <= start:
        raise Problem(error)
    return row, start, end


def parse_point(value, error='invalid_point'):
    return integer_pair(value, error)


def band_colors(surface, row, start, end):
    """原膜某一横带的逐格实际颜色；越界整笔拒绝。"""
    if not (0 <= row < len(surface)):
        raise Problem('outside_band', 422)
    width = len(surface[row])
    if end > width:
        raise Problem('outside_band', 422)
    return list(surface[row][start:end])
