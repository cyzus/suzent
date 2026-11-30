"""The phone's inbox card matches the desktop's (`frontend/src/lib/mailboxPayload.test.ts`)."""

import json

from suzent.core.mailbox_payload import (
    inspect_mailbox_payload,
    safe_http_url,
    unwrap_webhook_payload,
)


def card(payload: str, **overrides) -> dict:
    item = {
        "source_name": "github",
        "source_kind": "webhook",
        "event_type": "pull_request.opened",
        "summary": "cyzus/suzent — #42 Improve inbox (opened)",
        "payload": payload,
        **overrides,
    }
    return inspect_mailbox_payload(**item)


def wrapped(body: dict, header: str | None = None) -> str:
    head = f"{header}\n\n" if header else ""
    return f"<webhook_payload>\n{head}{json.dumps(body)}\n</webhook_payload>"


def test_unwraps_the_wrapper_headers_and_escaped_closing_tag():
    raw = "\n".join(
        [
            "<webhook_payload>",
            "content-type: application/json",
            "x-github-event: pull_request",
            "",
            '{"hello": "<\\/webhook_payload>"}',
            "</webhook_payload>",
        ]
    )
    headers, body = unwrap_webhook_payload(raw)
    assert headers == {
        "content-type": "application/json",
        "x-github-event": "pull_request",
    }
    assert json.loads(body) == {"hello": "</webhook_payload>"}
    headers, body = unwrap_webhook_payload(
        '<webhook_payload>\nx-github-event: push\n\n{"partial": "trun'
    )
    assert headers == {"x-github-event": "push"}
    assert body == '{"partial": "trun'


def test_only_human_facing_links():
    assert safe_http_url("https://github.com/cyzus/suzent/pull/42")
    assert safe_http_url("https://api.github.com/repos/cyzus/suzent/pulls/42") is None
    assert safe_http_url("javascript:alert(1)") is None


def test_a_pull_request_gets_badges_branch_actor_body_and_link():
    body = {
        "action": "opened",
        "sender": {"login": "octocat"},
        "pull_request": {
            "html_url": "https://github.com/cyzus/suzent/pull/42",
            "body": "Refactors the inbox webhook detail view.",
            "additions": 48,
            "deletions": 12,
            "changed_files": 3,
            "head": {"ref": "feat/inbox-cards"},
            "base": {"ref": "main"},
            "labels": [{"name": "ui"}, {"name": "enhancement"}],
        },
    }
    result = card(wrapped(body, "x-github-event: pull_request"))
    assert result["github"] is True
    assert result["link"] == "https://github.com/cyzus/suzent/pull/42"
    assert [(b["label"], b["tone"]) for b in result["badges"]] == [
        ("opened", "success"),
        ("+48 −12 · 3f", "neutral"),
        ("ui", "neutral"),
        ("enhancement", "neutral"),
    ]
    assert [(f["label"], f["value"]) for f in result["facts"]] == [
        ("branch", "feat/inbox-cards → main"),
        ("actor", "@octocat"),
    ]
    assert result["body"] == "Refactors the inbox webhook detail view."
    assert result["raw"].startswith("{") and "<webhook_payload>" not in result["raw"]


def test_a_failed_run_and_a_push_with_more_commits_than_shown():
    run = {
        "action": "completed",
        "sender": {"login": "suzy"},
        "workflow_run": {
            "name": "CI",
            "conclusion": "failure",
            "head_branch": "main",
            "head_sha": "9f8e7d6c5b4a",
            "head_commit": {"message": "Break build\n\nMore details"},
            "html_url": "https://github.com/cyzus/suzent/actions/runs/999",
        },
    }
    result = card(wrapped(run), event_type="workflow_run.failure")
    assert [(b["label"], b["tone"]) for b in result["badges"]] == [
        ("failure", "danger")
    ]
    assert {"label": "commit", "value": "9f8e7d6 · Break build", "mono": True,
            "raw": False} in result["facts"]  # fmt: skip
    assert result["link"] == "https://github.com/cyzus/suzent/actions/runs/999"

    push = {
        "ref": "refs/heads/main",
        "forced": True,
        "pusher": {"name": "suzy"},
        "compare": "https://github.com/cyzus/suzent/compare/a...b",
        "commits": [
            {
                "id": f"abcdef{i}12345",
                "message": f"Commit {i}\nextra",
                "author": {"username": "suzy"},
            }
            for i in range(8)
        ],
    }
    result = card(wrapped(push, "x-github-event: push"), event_type="push")
    assert [(b["label"], b["tone"]) for b in result["badges"]] == [
        ("force push", "warning")
    ]
    assert len(result["commits"]) == 6
    assert result["commits"][0] == {
        "sha": "abcdef0",
        "message": "Commit 0",
        "author": "suzy",
    }
    assert result["moreCommits"] == 2


def test_an_email_shows_sender_account_date_and_preview_but_not_agent_hints():
    email = {
        "account": "acc-1",
        "folder": "INBOX",
        "id": "882",
        "from": "Alice <alice@example.com>",
        "subject": "Invoice due",
        "date": "2026-11-30 09:30",
        "preview": "Hi team, attached is the November invoice.",
        "read_with": "mail_read, using this account, folder and id",
    }
    result = card(
        wrapped(email),
        source_kind="email",
        source_name="me@example.com",
        event_type="message",
        summary="Alice <alice@example.com> — Invoice due",
    )
    assert [(f["label"], f["value"]) for f in result["facts"]] == [
        ("from", "Alice <alice@example.com>"),
        ("account", "me@example.com"),
        ("date", "2026-11-30 09:30"),
    ]
    assert result["body"] == "Hi team, attached is the November invoice."


def test_a_custom_webhook_gets_its_status_link_body_and_own_keys_as_facts():
    alert = {
        "severity": "critical",
        "service": "checkout-api",
        "environment": "production",
        "message": "5xx error rate exceeded 5% over 5m",
        "url": "https://status.example.com/incidents/123",
    }
    result = card(
        wrapped(alert),
        source_name="sentry",
        event_type="alert",
        summary="High 5xx rate",
    )
    assert [(b["label"], b["tone"]) for b in result["badges"]] == [
        ("critical", "danger")
    ]
    assert result["link"] == "https://status.example.com/incidents/123"
    assert result["body"] == "5xx error rate exceeded 5% over 5m"
    assert result["facts"] == [
        {"label": "service", "value": "checkout-api", "mono": True, "raw": True},
        {"label": "environment", "value": "production", "mono": True, "raw": True},
    ]


def test_plain_text_is_its_own_body_unless_it_repeats_the_summary():
    assert card("Server rebooted", source_name="ops", summary="Reboot")["body"] == (
        "Server rebooted"
    )
    assert card("Reboot", source_name="ops", summary="Reboot")["body"] is None


def test_a_malformed_link_is_dropped_instead_of_failing():
    assert safe_http_url("https://[invalid") is None
    result = card(
        wrapped({"message": "Alert", "url": "https://[invalid"}),
        source_name="ops",
        summary="Alert raised",
    )
    assert result["link"] is None
    assert result["body"] == "Alert"
