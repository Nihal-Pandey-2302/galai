"""Metered client for Superlinked SIE (the bill reader's OCR and extraction calls).

One place for every SIE call Galai makes. The key and endpoint come from the environment or the
untracked `.env` at the repo root (SIE_API_KEY, SIE_BASE_URL; never printed, never committed).
Every call appends one line to the usage log (SIE_USAGE_PATH, default `.sie/usage.jsonl` at the
repo root, untracked): ts, call, model, input, latency_ms, credits_debited as the gateway returns
it, est_cost_usd at USD_PER_CREDIT, ok, and the error if any. A call is refused once the logged
spend reaches SIE_STOP_USD (default 5 USD), so a loop cannot run up a bill.

`sie_sdk` is an optional dependency (`uv sync --extra sie`): without it, or without a key,
`available()` is False and the bill reader uses its recorded responses only.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]          # repo root (sim/src/galai/sie.py)
DEFAULT_BASE_URL = "https://api.superlinked.com"
USD_PER_CREDIT = 0.00001                            # "One credit is worth $0.00001" (SIE docs, FAQ)
STOP_USD = 5.0
_lock = threading.Lock()


class SieUnavailable(RuntimeError):
    """No key, no sie_sdk, or the spend stop is reached: the caller uses its fixture path."""


def _dotenv() -> dict[str, str]:
    out: dict[str, str] = {}
    for p in (Path.cwd() / ".env", ROOT / ".env"):
        if p.exists():
            for line in p.read_text().splitlines():
                k, sep, v = line.partition("=")
                if sep and k.strip() and v.strip() and not k.lstrip().startswith("#"):
                    out.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return out


def _setting(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name) or _dotenv().get(name) or default


def base_url() -> str:
    return (_setting("SIE_BASE_URL", DEFAULT_BASE_URL) or DEFAULT_BASE_URL).rstrip("/")


def usage_path() -> Path:
    return Path(_setting("SIE_USAGE_PATH") or ROOT / ".sie" / "usage.jsonl")


def stop_usd() -> float:
    return float(_setting("SIE_STOP_USD", str(STOP_USD)) or STOP_USD)


def usd(credits: float | None) -> float | None:
    return None if credits is None else round(credits * USD_PER_CREDIT, 8)


def has_sdk() -> bool:
    try:
        import sie_sdk  # noqa: F401
    except ImportError:
        return False
    return True


def available() -> bool:
    """A live call can be made: a key, the SDK, and spend under the stop."""
    return bool(_setting("SIE_API_KEY")) and has_sdk() and spent_usd() < stop_usd()


def usage() -> list[dict]:
    p = usage_path()
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def spent_usd() -> float:
    return sum(r.get("est_cost_usd") or 0.0 for r in usage())


def _log(rec: dict) -> None:
    p = usage_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with _lock, p.open("a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def credits_of(result: Any) -> float | None:
    """credits_debited from an SDK result (`request.credits_debited`), or None."""
    items = result if isinstance(result, list) else [result]
    req = ((items[0] or {}).get("request") if items and isinstance(items[0], dict) else None) or {}
    c = req.get("credits_debited")
    return None if c is None else float(c)


_client = None


def _sdk():
    global _client
    if _client is None:
        if not _setting("SIE_API_KEY"):
            raise SieUnavailable("SIE_API_KEY is not set")
        if not has_sdk():
            raise SieUnavailable("sie_sdk is not installed (uv sync --extra sie)")
        from sie_sdk import SIEClient
        _client = SIEClient(base_url(), api_key=_setting("SIE_API_KEY"), timeout_s=300)
    return _client


def _as_dict(res: Any) -> Any:
    if isinstance(res, list):
        return [_as_dict(r) for r in res]
    if isinstance(res, dict):
        return res
    for attr in ("model_dump", "to_dict", "dict"):
        if hasattr(res, attr):
            return getattr(res, attr)()
    return dict(res)


def call(op: str, model: str, item: dict, *, tag: str, **kw) -> tuple[dict, dict]:
    """One metered SDK call (`op` is extract, encode or score; `item` the Item fields, e.g.
    {"images": [{"data": b, "format": "jpeg"}]}). Returns (result, usage line)."""
    if spent_usd() >= stop_usd():
        raise SieUnavailable(f"SIE spend stop reached ({stop_usd():g} USD, SIE_STOP_USD)")
    from sie_sdk.types import Item
    sdk = _sdk()
    t0 = time.perf_counter()
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "call": op, "model": model, "input": tag,
           "base_url": base_url()}
    try:
        res = _as_dict(getattr(sdk, op)(model, Item(**item), **{k: v for k, v in kw.items() if v is not None}))
    except Exception as e:
        rec.update(ok=False, latency_ms=round((time.perf_counter() - t0) * 1000), credits_debited=None,
                   est_cost_usd=None, error=f"{type(e).__name__}: {e}"[:300])
        _log(rec)
        raise
    c = credits_of(res)
    rec.update(ok=True, latency_ms=round((time.perf_counter() - t0) * 1000), credits_debited=c,
               est_cost_usd=usd(c))
    _log(rec)
    return res, rec


def chat(model: str, messages: list[dict], *, tag: str, max_tokens: int = 2000, attempts: int = 8, **extra) -> tuple[dict, dict]:
    """One metered OpenAI-compatible chat completion on SIE (credits from usage.credits_charged).
    The latency logged includes any wait for a cold model (429/503 retries)."""
    import httpx
    if spent_usd() >= stop_usd():
        raise SieUnavailable(f"SIE spend stop reached ({stop_usd():g} USD, SIE_STOP_USD)")
    key = _setting("SIE_API_KEY")
    if not key:
        raise SieUnavailable("SIE_API_KEY is not set")
    t0 = time.perf_counter()
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "call": "chat", "model": model, "input": tag,
           "base_url": base_url()}
    try:
        for i in range(attempts):     # 429/503: the model is busy or waking; wait as told (Retry-After)
            r = httpx.post(f"{base_url()}/v1/chat/completions", headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "messages": messages, "max_tokens": max_tokens,
                                 "temperature": 0, **extra}, timeout=300)
            if r.status_code not in (429, 503) or i == attempts - 1:
                break
            time.sleep(min(float(r.headers.get("Retry-After") or 5 * (i + 1)), 30))
        r.raise_for_status()
        out = r.json()
    except Exception as e:
        rec.update(ok=False, latency_ms=round((time.perf_counter() - t0) * 1000), credits_debited=None,
                   est_cost_usd=None, error=f"{type(e).__name__}: {e}"[:300])
        _log(rec)
        raise
    u = out.get("usage") or {}
    c = u.get("credits_charged")
    c = None if c is None else float(c)
    rec.update(ok=True, latency_ms=round((time.perf_counter() - t0) * 1000), credits_debited=c,
               est_cost_usd=usd(c), tokens_in=u.get("prompt_tokens"), tokens_out=u.get("completion_tokens"))
    _log(rec)
    return out, rec
