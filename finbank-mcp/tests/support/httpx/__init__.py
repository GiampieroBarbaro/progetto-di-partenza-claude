"""Solo per i test: il minimo di httpx che serve al server (get, post, eccezioni, Response.json),
sopra urllib. Fa vere chiamate HTTP, così il server è provato su un backend che gira davvero.
In uso reale si installa httpx."""
import json as _json
import socket
import urllib.error
import urllib.parse
import urllib.request


class HTTPError(Exception):
    pass


class TransportError(HTTPError):
    pass


class ConnectError(TransportError):
    pass


class TimeoutException(TransportError):
    pass


class Response:
    def __init__(self, status_code: int, content: bytes, headers: dict):
        self.status_code, self.content, self.headers = status_code, content, headers

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self, **kwargs):
        return _json.loads(self.text, **kwargs)


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # mai il proxy, il backend è locale


def request(method, url, params=None, json=None, headers=None, timeout=5.0):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = _json.dumps(json).encode() if json is not None else None
    h = dict(headers or {})
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return Response(r.status, r.read(), dict(r.headers))
    except urllib.error.HTTPError as e:
        return Response(e.code, e.read(), dict(e.headers))
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise TimeoutException(str(e.reason)) from None
        raise ConnectError(str(e.reason)) from None
    except (socket.timeout, TimeoutError) as e:
        raise TimeoutException(str(e)) from None


def get(url, **kw):
    return request("GET", url, **kw)


def post(url, **kw):
    return request("POST", url, **kw)
