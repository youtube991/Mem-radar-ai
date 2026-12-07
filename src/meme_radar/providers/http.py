"""Small stdlib-only JSON transport with explicit timeout and bounded response size."""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def get_json(
    url: str,
    params: dict[str, str] | None = None,
    timeout: float = 8.0,
    headers: dict[str, str] | None = None,
) -> object:
    if timeout <= 0 or timeout > 30:
        raise ValueError("timeout must be in (0, 30]")
    target = f"{url}?{urlencode(params)}" if params else url
    request_headers = {"Accept": "application/json", "User-Agent": "MemeRadarAI/0.1"}
    if headers:
        request_headers.update(headers)
    request = Request(target, headers=request_headers)
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"provider returned HTTP {response.status}")
            raw = response.read(2_000_001)
    except HTTPError as exc:
        raise RuntimeError(f"provider returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError("provider connection failed") from exc
    if len(raw) > 2_000_000:
        raise RuntimeError("provider response exceeded 2 MB")
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("provider returned invalid JSON") from exc


def post_json(url: str, body: dict[str, object], timeout: float = 8.0) -> object:
    if timeout <= 0 or timeout > 30:
        raise ValueError("timeout must be in (0, 30]")
    raw_body = json.dumps(body).encode("utf-8")
    request = Request(
        url,
        data=raw_body,
        headers={"Accept": "application/json", "Content-Type": "application/json", "User-Agent": "MemeRadarAI/0.1"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                raise RuntimeError(f"provider returned HTTP {response.status}")
            raw = response.read(2_000_001)
    except HTTPError as exc:
        raise RuntimeError(f"provider returned HTTP {exc.code}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError("provider connection failed") from exc
    if len(raw) > 2_000_000:
        raise RuntimeError("provider response exceeded 2 MB")
    try:
        return json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("provider returned invalid JSON") from exc
