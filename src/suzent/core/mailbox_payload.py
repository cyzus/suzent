"""A readable card for an inbox event: status badges, labelled facts, commits, body and link.

Mirrors the desktop's `frontend/src/lib/mailboxPayload.ts` so phones show the same card without
each app parsing webhook payloads itself. Fact labels are either a known key the apps translate
(`branch`, `actor`, ...) or, with `raw`, the payload's own key.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

PAYLOAD_OPEN = "<webhook_payload>"
PAYLOAD_CLOSE = "</webhook_payload>"
HEADER_LINE = re.compile(r"^[a-z0-9][a-z0-9-_]*:\s+.+$", re.IGNORECASE)
MAX_BODY = 4000

DANGER = {
    "failure", "failed", "error", "fatal", "critical", "timed_out", "action_required",
    "changes_requested", "down", "rejected",
}  # fmt: skip
SUCCESS = {
    "success", "succeeded", "passed", "opened", "reopened", "approved", "resolved", "ok", "up",
    "healthy", "published",
}  # fmt: skip
WARNING = {
    "warning", "warn", "degraded", "in_progress", "queued", "requested", "waiting", "pending",
    "prerelease", "forced",
}  # fmt: skip
INFO = {"merged", "commented", "review_ready", "ready_for_review", "info"}

BODY_KEYS = ["body", "message", "description", "text", "detail", "error", "output"]
STATUS_KEYS = ["status", "severity", "level", "state", "conclusion", "action"]
URL_KEYS = ["html_url", "web_url", "permalink", "link", "url"]
SKIP_FACT_KEYS = {*BODY_KEYS, *STATUS_KEYS, *URL_KEYS, "thread_id", "read_with"}


def _str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _rec(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _first_line(text: str) -> str:
    return text.splitlines()[0].strip() if text.strip() else ""


def safe_http_url(value: Any) -> str | None:
    """Human-facing http(s) links only; GitHub's machine API host is skipped."""
    raw = _str(value)
    if not raw:
        return None
    try:
        parsed = urlparse(raw)
        host = parsed.hostname
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    if host == "api.github.com":
        return None
    return raw


def tone_for_status(word: str) -> str:
    lower = word.lower()
    if lower in DANGER:
        return "danger"
    if lower in SUCCESS:
        return "success"
    if lower in WARNING:
        return "warning"
    if lower in INFO:
        return "info"
    return "neutral"


def unwrap_webhook_payload(raw: str) -> tuple[dict[str, str], str]:
    """Strip the `<webhook_payload>` wrapper and split leading header lines from the body."""
    text = (raw or "").strip()
    if text.startswith(PAYLOAD_OPEN):
        text = re.sub(r"^\r?\n", "", text[len(PAYLOAD_OPEN) :])
    if text.endswith(PAYLOAD_CLOSE):
        text = re.sub(r"\r?\n$", "", text[: -len(PAYLOAD_CLOSE)])
    text = text.replace("<\\/webhook_payload", "</webhook_payload")
    headers: dict[str, str] = {}
    if not text.startswith(("{", "[")):
        blank = re.search(r"\r?\n\r?\n", text)
        if blank and blank.start() > 0:
            lines = text[: blank.start()].strip().splitlines()
            if lines and all(HEADER_LINE.match(line) for line in lines):
                for line in lines:
                    key, _, value = line.partition(":")
                    headers[key.strip().lower()] = value.strip()
                text = text[blank.start() :].strip()
    if text == "(empty body)":
        text = ""
    return headers, text


def _badge(label: str, tone: str = "neutral", mono: bool = False) -> dict:
    return {"label": label, "tone": tone, "mono": mono}


def _fact(label: str, value: str, mono: bool = False, raw: bool = False) -> dict:
    return {"label": label, "value": value, "mono": mono, "raw": raw}


def _labels(raw: Any) -> list[str]:
    names: list[str] = []
    for entry in raw if isinstance(raw, list) else []:
        name = _str(entry) if isinstance(entry, str) else _str(_rec(entry).get("name"))
        if name and name not in names:
            names.append(name)
    return names[:8]


def _github(event_type: str, data: dict, headers: dict[str, str]) -> dict:
    badges: list[dict] = []
    facts: list[dict] = []
    commits: list[dict] = []
    more = 0
    body: str | None = None
    link: str | None = None
    event = (headers.get("x-github-event") or event_type.split(".", 1)[0]).lower()
    action = (_str(data.get("action")) or "").lower() or None
    sender = _str(_rec(data.get("sender")).get("login")) or _str(
        _rec(data.get("actor")).get("login")
    )
    repo = _rec(data.get("repository"))
    repo_name = _str(repo.get("full_name"))
    pr, issue = _rec(data.get("pull_request")), _rec(data.get("issue"))
    comment, review = _rec(data.get("comment")), _rec(data.get("review"))
    run = (
        _rec(data.get("workflow_run"))
        or _rec(data.get("check_run"))
        or _rec(data.get("check_suite"))
    )
    release = _rec(data.get("release"))

    if pr:
        if pr.get("merged") is True:
            badges.append(_badge("merged", "info"))
        elif pr.get("draft") is True:
            badges.append(_badge("draft"))
        elif action:
            badges.append(_badge(action.replace("_", " "), tone_for_status(action)))
        if state := _str(review.get("state")):
            badges.append(
                _badge(state.lower().replace("_", " "), tone_for_status(state))
            )
        added, removed = pr.get("additions"), pr.get("deletions")
        if isinstance(added, int) and isinstance(removed, int) and (added or removed):
            files = pr.get("changed_files")
            suffix = f" · {files}f" if isinstance(files, int) and files > 0 else ""
            badges.append(_badge(f"+{added} −{removed}{suffix}", mono=True))
        badges += [_badge(label) for label in _labels(pr.get("labels"))]
        head = _str(_rec(pr.get("head")).get("ref"))
        base = _str(_rec(pr.get("base")).get("ref"))
        if head and base:
            facts.append(_fact("branch", f"{head} → {base}", mono=True))
        if sender:
            facts.append(_fact("actor", f"@{sender}", mono=True))
        body = (
            _str(comment.get("body"))
            or _str(review.get("body"))
            or _str(pr.get("body"))
        )
        link = (
            safe_http_url(comment.get("html_url"))
            or safe_http_url(review.get("html_url"))
            or safe_http_url(pr.get("html_url"))
        )
    elif issue:
        if state := action or _str(issue.get("state")):
            badges.append(_badge(state.replace("_", " "), tone_for_status(state)))
        if comment:
            badges.append(_badge("comment", "info"))
        badges += [_badge(label) for label in _labels(issue.get("labels"))]
        if sender:
            facts.append(_fact("actor", f"@{sender}", mono=True))
        assignees = [
            f"@{login}"
            for entry in issue.get("assignees") or []
            if (login := _str(_rec(entry).get("login")))
        ]
        if assignees:
            facts.append(_fact("assignees", ", ".join(assignees), mono=True))
        body = _str(comment.get("body")) or _str(issue.get("body"))
        link = safe_http_url(comment.get("html_url")) or safe_http_url(
            issue.get("html_url")
        )
    elif run:
        if outcome := _str(run.get("conclusion")) or _str(run.get("status")) or action:
            badges.append(_badge(outcome.replace("_", " "), tone_for_status(outcome)))
        if name := _str(run.get("name")):
            facts.append(_fact("workflow", name))
        if branch := _str(run.get("head_branch")):
            facts.append(_fact("branch", branch, mono=True))
        if sha := (_str(run.get("head_sha")) or "")[:7]:
            message = _str(_rec(run.get("head_commit")).get("message"))
            facts.append(
                _fact(
                    "commit",
                    f"{sha} · {_first_line(message)}" if message else sha,
                    mono=True,
                )
            )
        if sender:
            facts.append(_fact("actor", f"@{sender}", mono=True))
        output = _rec(run.get("output"))
        body = _str(output.get("summary")) or _str(output.get("title"))
        link = safe_http_url(run.get("html_url"))
    elif event == "push" or isinstance(data.get("commits"), list):
        if ref := _str(data.get("ref")):
            facts.append(
                _fact("branch", re.sub(r"^refs/(heads|tags)/", "", ref), mono=True)
            )
        if data.get("forced") is True:
            badges.append(_badge("force push", "warning"))
        pusher = _str(_rec(data.get("pusher")).get("name")) or (
            f"@{sender}" if sender else None
        )
        if pusher:
            facts.append(_fact("actor", pusher, mono=True))
        raw_commits = (
            data.get("commits") if isinstance(data.get("commits"), list) else []
        )
        for entry in raw_commits[:6]:
            entry = _rec(entry)
            sha = (_str(entry.get("id")) or "")[:7]
            message = _first_line(_str(entry.get("message")) or "")
            author = _rec(entry.get("author"))
            if sha or message:
                commits.append(
                    {
                        "sha": sha,
                        "message": message,
                        "author": _str(author.get("username"))
                        or _str(author.get("name")),
                    }
                )
        more = max(0, len(raw_commits) - len(commits))
        link = safe_http_url(data.get("compare")) or safe_http_url(
            _rec(data.get("head_commit")).get("url")
        )
    elif release:
        if tag := _str(release.get("tag_name")):
            badges.append(_badge(tag, "info", mono=True))
        if release.get("prerelease") is True:
            badges.append(_badge("pre-release", "warning"))
        if release.get("draft") is True:
            badges.append(_badge("draft"))
        if author := _str(_rec(release.get("author")).get("login")) or sender:
            facts.append(_fact("actor", f"@{author}", mono=True))
        body = _str(release.get("body"))
        link = safe_http_url(release.get("html_url"))
    elif event == "ping" or data.get("zen"):
        badges.append(_badge("ping", "success"))
        if repo_name:
            facts.append(_fact("repo", repo_name, mono=True))
        events = _rec(data.get("hook")).get("events")
        if isinstance(events, list) and events:
            facts.append(_fact("events", ", ".join(map(str, events)), mono=True))
        body = _str(data.get("zen"))
        link = safe_http_url(repo.get("html_url"))
    else:
        if action:
            badges.append(_badge(action.replace("_", " "), tone_for_status(action)))
        if repo_name:
            facts.append(_fact("repo", repo_name, mono=True))
        if sender:
            facts.append(_fact("actor", f"@{sender}", mono=True))
        link = safe_http_url(data.get("html_url")) or safe_http_url(
            repo.get("html_url")
        )
    return {
        "github": True,
        "badges": badges,
        "facts": facts,
        "commits": commits,
        "moreCommits": more,
        "body": body,
        "link": link,
    }


def _email(source_name: str, data: dict) -> dict:
    facts = []
    if sender := _str(data.get("from")):
        facts.append(_fact("from", sender))
    if source_name:
        facts.append(_fact("account", source_name, mono=True))
    if date := _str(data.get("date")):
        facts.append(_fact("date", date, mono=True))
    body = _str(data.get("preview")) or _str(data.get("body")) or _str(data.get("text"))
    return {"github": False, "badges": [], "facts": facts, "commits": [],
            "moreCommits": 0, "body": body, "link": None}  # fmt: skip


def _scalar(value: Any) -> str | None:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        clean = value.strip()
        return clean if clean and len(clean) <= 160 else None
    if isinstance(value, int | float):
        return str(value)
    if (
        isinstance(value, list)
        and 0 < len(value) <= 6
        and all(isinstance(v, str | int | float) for v in value)
    ):
        joined = ", ".join(map(str, value))
        return joined if len(joined) <= 160 else None
    return None


def _generic(summary: str, data: dict) -> dict:
    badges: list[dict] = []
    for key in STATUS_KEYS:
        if (value := _str(data.get(key))) and len(value) <= 32:
            badges.append(_badge(value, tone_for_status(value)))
            break
    link = next(
        (url for key in URL_KEYS if (url := safe_http_url(data.get(key)))), None
    )
    body = None
    for key in BODY_KEYS:
        if candidate := _str(data.get(key)):
            body = candidate if candidate != summary.strip() else None
            break
    facts: list[dict] = []
    for key, value in data.items():
        if key in SKIP_FACT_KEYS:
            continue
        if key in ("title", "subject", "summary") and _str(value) == summary:
            continue
        if (formatted := _scalar(value)) is not None:
            mono = not isinstance(value, str) or bool(
                re.fullmatch(r"[\w./:@-]+", formatted)
            )
            facts.append(_fact(key, formatted, mono=mono, raw=True))
            if len(facts) >= 8:
                break
    return {"github": False, "badges": badges, "facts": facts, "commits": [],
            "moreCommits": 0, "body": body, "link": link}  # fmt: skip


def parse_mailbox_payload(
    payload: str, headers_json: str = "{}"
) -> tuple[dict[str, str], str, Any]:
    """Unwrap, merge headers, and parse JSON payload once for shared consumers."""
    try:
        raw_headers = json.loads(headers_json or "{}")
    except ValueError:
        raw_headers = {}
    headers = raw_headers if isinstance(raw_headers, dict) else {}
    inline_headers, body_text = unwrap_webhook_payload(payload)
    merged = {
        **{k.lower(): str(v) for k, v in headers.items() if v},
        **inline_headers,
    }
    parsed: Any = None
    if body_text.startswith(("{", "[")):
        try:
            parsed = json.loads(body_text)
        except ValueError:
            parsed = None
    return merged, body_text, parsed


def inspect_mailbox_payload(
    *,
    source_name: str,
    source_kind: str,
    event_type: str,
    summary: str,
    payload: str,
    headers: dict[str, str] | None = None,
    pre_parsed: tuple[dict[str, str], str, Any] | None = None,
) -> dict:
    """The card for one inbox event, plus `raw`: the payload without its wrapper and headers."""
    if pre_parsed is not None:
        merged, body_text, parsed = pre_parsed
    else:
        inline_headers, body_text = unwrap_webhook_payload(payload)
        merged = {
            **{k.lower(): str(v) for k, v in (headers or {}).items() if v},
            **inline_headers,
        }
        parsed = None
        if body_text.startswith(("{", "[")):
            try:
                parsed = json.loads(body_text)
            except ValueError:
                parsed = None
    if isinstance(parsed, dict):
        if source_name.lower() == "github" or "x-github-event" in merged:
            card = _github(event_type, parsed, merged)
        elif source_kind == "email":
            card = _email(source_name, parsed)
        else:
            card = _generic(summary, parsed)
    else:
        plain = (
            body_text
            if parsed is None and body_text and body_text != summary.strip()
            else None
        )
        card = {"github": False, "badges": [], "facts": [], "commits": [],
                "moreCommits": 0, "body": plain, "link": None}  # fmt: skip
    if card["body"]:
        card["body"] = card["body"][:MAX_BODY]
    return {**card, "raw": body_text}
