"""Classify the outcome of a headless ``claude -p`` run.

A headless run can exit 0 and report ``subtype: "success"`` while it did
nothing: every tool call was denied, or the CLI was not logged in. This module
reads the result object and says what actually happened. Standard library only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable

# Statuses, each with a stable process exit code for use in cron and launchd.
OK = "ok"
DENIED = "denied"
AUTH = "auth"
MAX_TURNS = "max_turns"
BUDGET = "budget"
API_ERROR = "api_error"
EMPTY = "empty"
ERROR = "error"
TIMEOUT = "timeout"
MALFORMED = "malformed"
SKIPPED = "skipped"

EXIT_CODES = {
    OK: 0,
    DENIED: 10,
    AUTH: 11,
    MAX_TURNS: 12,
    BUDGET: 13,
    API_ERROR: 14,
    EMPTY: 15,
    ERROR: 16,
    TIMEOUT: 17,
    MALFORMED: 18,
    SKIPPED: 20,
}

_AUTH_MARKERS = ("not logged in", "/login", "invalid api key", "no_credential")


@dataclass
class Verdict:
    status: str
    reason: str
    cost_usd: float | None = None
    num_turns: int | None = None
    denied_tools: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == OK

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.status]

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "ok": self.ok,
            "exit_code": self.exit_code,
            "cost_usd": self.cost_usd,
            "num_turns": self.num_turns,
            "denied_tools": self.denied_tools,
        }


def extract_result(text: str) -> dict[str, Any] | None:
    """Find the final result object in ``json``, ``stream-json`` or array output.

    Returns None when no result object is present.
    """
    text = text.strip()
    if not text:
        return None
    candidates: list[Any] = []
    try:
        candidates.append(json.loads(text))
    except ValueError:
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                candidates.append(json.loads(line))
            except ValueError:
                continue
    found: dict[str, Any] | None = None
    for item in _flatten(candidates):
        if isinstance(item, dict) and item.get("type") == "result":
            found = item
        elif isinstance(item, dict) and found is None and "is_error" in item and "subtype" in item:
            found = item
    return found


def _flatten(items: Iterable[Any]) -> Iterable[Any]:
    for item in items:
        if isinstance(item, list):
            yield from _flatten(item)
        else:
            yield item


def classify(result: dict[str, Any] | None, exit_code: int | None = None) -> Verdict:
    """Turn a result object (and the process exit code, if known) into a verdict."""
    if result is None:
        if exit_code not in (None, 0):
            return Verdict(ERROR, f"process exited {exit_code} without a result object")
        return Verdict(MALFORMED, "no result object in the output")

    cost = _num(result.get("total_cost_usd"))
    turns = result.get("num_turns") if isinstance(result.get("num_turns"), int) else None
    denied = _denied_tools(result)
    subtype = str(result.get("subtype") or "")
    terminal = str(result.get("terminal_reason") or "")
    text = str(result.get("result") or "")

    def verdict(status: str, reason: str) -> Verdict:
        return Verdict(status, reason, cost, turns, denied)

    haystack = " ".join([text, str(result.get("api_error") or "")]).lower()
    if result.get("is_error") and any(m in haystack for m in _AUTH_MARKERS):
        return verdict(AUTH, "the CLI is not logged in (subtype still says success)")
    if subtype == "error_max_turns" or terminal == "max_turns":
        return verdict(MAX_TURNS, "stopped at the turn limit before finishing")
    if subtype == "error_max_budget_usd" or terminal == "budget_exhausted":
        return verdict(BUDGET, "stopped at the spend limit before finishing")
    if result.get("api_error") or terminal == "api_error":
        return verdict(API_ERROR, f"API error: {result.get('api_error') or text[:120]}")
    if result.get("is_error") or subtype.startswith("error"):
        return verdict(ERROR, f"run reported an error ({subtype or 'is_error'})")
    if denied:
        names = ", ".join(sorted(set(denied)))
        return verdict(DENIED, f"{len(denied)} tool call(s) were denied ({names}); the run looks successful but did not do the work")
    if exit_code not in (None, 0):
        return verdict(ERROR, f"process exited {exit_code}")
    if not text.strip():
        return verdict(EMPTY, "the run finished with an empty result")
    return verdict(OK, "finished, nothing denied")


def _denied_tools(result: dict[str, Any]) -> list[str]:
    denials = result.get("permission_denials")
    if not isinstance(denials, list):
        return []
    return [str(d.get("tool_name", "?")) for d in denials if isinstance(d, dict)]


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None
