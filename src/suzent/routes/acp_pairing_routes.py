"""Local operator approval and credential verification for inbound ACP clients."""

import html
import secrets
from urllib.parse import parse_qs

from pydantic import BaseModel, Field, StrictBool, ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from suzent.acp.pairing import ACPPairingStore
from suzent.auth_boundary import extract_token, host_header_is_local, is_loopback
from suzent.config import USER_CONFIG_DIR


class PairRequest(BaseModel):
    client_name: str = Field(
        min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$"
    )


class DecisionRequest(BaseModel):
    approved: StrictBool


def require_local_operator(request: Request) -> None:
    # These routes are local-only even when a remote caller holds a host token.
    if (
        not request.client
        or not is_loopback(request.client.host)
        or not host_header_is_local(request.headers.get("host", ""))
    ):
        raise HTTPException(403, "ACP pairing requires the local Suzent backend")
    origin = request.headers.get("origin")
    if origin:
        from urllib.parse import urlsplit

        parsed = urlsplit(origin)
        trusted = (
            parsed.scheme in {"http", "https"}
            and bool(parsed.hostname)
            and host_header_is_local(parsed.netloc)
        )
        if (
            origin
            not in {
                "tauri://localhost",
                "http://tauri.localhost",
                "https://tauri.localhost",
            }
            and not trusted
        ):
            raise HTTPException(403, "Untrusted pairing origin")


def store(request: Request) -> ACPPairingStore:
    require_local_operator(request)
    if not hasattr(request.app.state, "acp_pairing"):
        request.app.state.acp_pairing = ACPPairingStore(
            USER_CONFIG_DIR / "acp_grants.json"
        )
    return request.app.state.acp_pairing


def token(request: Request) -> str:
    value = extract_token(request.headers.raw)
    if len(value) < 40 or len(value) > 256:
        raise HTTPException(401, "ACP credential required")
    return value


def reply(value: object, status: int = 200) -> JSONResponse:
    return JSONResponse(
        value, status_code=status, headers={"Cache-Control": "no-store"}
    )


async def begin(request: Request) -> JSONResponse:
    try:
        body = PairRequest.model_validate(await request.json())
        return reply(store(request).begin(body.client_name, token(request)), 201)
    except (ValueError, ValidationError):
        return reply({"error": "Invalid or unavailable ACP pairing request"}, 400)


async def collect(request: Request) -> JSONResponse:
    try:
        return reply(
            store(request).collect(request.path_params["request_id"], token(request))
        )
    except ValueError:
        return reply({"error": "ACP request unavailable, expired, or revoked"}, 400)


async def cancel(request: Request) -> JSONResponse:
    try:
        store(request).cancel(request.path_params["request_id"], token(request))
        return reply({"ok": True})
    except ValueError:
        return reply({"error": "ACP request unavailable"}, 400)


async def status(request: Request) -> JSONResponse:
    pairing = store(request)
    return reply({"pending": pairing.pending(), "grants": pairing.grants()})


async def decide(request: Request) -> JSONResponse:
    try:
        body = DecisionRequest.model_validate(await request.json())
        store(request).decide(request.path_params["request_id"], body.approved)
        return reply({"ok": True})
    except (ValueError, ValidationError):
        return reply({"error": "ACP request unavailable or invalid decision"}, 400)


async def revoke(request: Request) -> JSONResponse:
    store(request).revoke(request.path_params["grant_id"])
    return reply({"ok": True})


async def verify(request: Request) -> JSONResponse:
    grant = store(request).verify(token(request))
    if grant is None:
        return reply({"error": "ACP authorization required"}, 401)
    return reply({"authenticated": True, "grant_id": grant.grant_id})


_PAGE_STYLE = """
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#f4f4f0;color:#000;font:16px/1.5 ui-sans-serif,system-ui,-apple-system,sans-serif}
main{width:min(440px,calc(100vw - 32px));background:#fff;border:3px solid #000;
box-shadow:6px 6px 0 #000;padding:28px}
h1{margin:0 0 4px;font-size:22px;font-weight:900;text-transform:uppercase;letter-spacing:.02em}
.client{margin:0 0 20px;font-weight:700;word-break:break-word}
.label{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.08em}
.code{margin:6px 0 20px;padding:12px;border:2px solid #000;text-align:center;
font:900 32px/1 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:.3em}
p{margin:0 0 16px}
.muted{color:#444;font-size:14px}
.confirm{display:flex;gap:10px;align-items:center;font-weight:700}
.confirm input{width:20px;height:20px;accent-color:#000}
.actions{display:flex;gap:12px;margin-top:24px}
button{flex:1;padding:12px;border:2px solid #000;font:800 15px/1 inherit;
text-transform:uppercase;cursor:pointer;background:#fff;color:#000}
button[value=approve]{background:#000;color:#fff}
button:focus-visible{outline:3px solid #000;outline-offset:3px}
"""


def _page(
    title: str,
    body: str,
    *,
    nonce: str | None = None,
    script: str = "",
    status: int = 200,
) -> HTMLResponse:
    script_src = f"'nonce-{nonce}'" if nonce else "'none'"
    return HTMLResponse(
        "<!DOCTYPE html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{_PAGE_STYLE}</style></head>"
        f"<body><main>{body}</main>"
        + (f"<script nonce={nonce}>{script}</script>" if nonce and script else "")
        + "</body></html>",
        status_code=status,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; "
                f"script-src {script_src}; form-action 'self'; "
                "frame-ancestors 'none'; base-uri 'none'"
            ),
            "X-Frame-Options": "DENY",
            # Not "no-referrer": under it browsers send `Origin: null` on the
            # form POST, which require_local_operator rightly rejects.
            "Referrer-Policy": "same-origin",
        },
    )


def _outcome(title: str, message: str, status: int = 200) -> HTMLResponse:
    return _page(
        title,
        f"<h1>{html.escape(title)}</h1><p>{html.escape(message)}</p>",
        status=status,
    )


_UNAVAILABLE = (
    "Request unavailable",
    (
        "This pairing request was already answered, cancelled, or has expired. "
        "Start sign-in again from your editor."
    ),
)

_COUNTDOWN = """
const node=document.getElementById("remaining"),end=Number(node.dataset.end)*1000;
const tick=()=>{const s=Math.max(0,Math.round((end-Date.now())/1000));
node.textContent=s?`${Math.floor(s/60)}:${String(s%60).padStart(2,"0")}`:"expired";
if(!s){document.querySelectorAll("button").forEach(b=>b.disabled=true);return}
setTimeout(tick,1000)};tick();
"""


async def approval_page(request: Request) -> HTMLResponse:
    """Standalone page `suzent acp` opens so the operator can answer in a browser."""
    try:
        entry = store(request).approval(request.path_params["request_id"])
    except ValueError:
        return _outcome(*_UNAVAILABLE, status=404)
    name = html.escape(entry["client_name"])
    nonce = secrets.token_urlsafe(16)
    body = (
        "<h1>Connect an editor</h1>"
        f"<p class=client>{name} wants to use Suzent.</p>"
        "<div class=label>Pairing code</div>"
        f"<div class=code>{html.escape(entry['code'])}</div>"
        # Some editors (Enoxian among them) never show the agent's output, so
        # the code is a cross-check, not something the operator must find.
        f"<p>Approve only if you just started signing in from {name}. If your "
        "editor or terminal shows a pairing code, it should match this one.</p>"
        "<p class=muted>The editor gets access to conversations it creates with "
        "this authorization and to their workspace tools. You can revoke it any "
        "time in Settings → External Agents → Editor connections.</p>"
        f'<p class=muted>Expires in <span id=remaining data-end="{float(entry["expires_at"])}">'
        "5:00</span></p>"
        f'<form method=post action="/acp/approve/{html.escape(entry["request_id"])}">'
        f'<input type=hidden name=csrf value="{html.escape(entry["csrf"])}">'
        "<label class=confirm><input type=checkbox name=confirm value=yes required> "
        f"I just started this sign-in from {name}</label>"
        "<div class=actions>"
        "<button type=submit name=decision value=deny formnovalidate>Deny</button>"
        "<button type=submit name=decision value=approve>Approve</button>"
        "</div></form>"
    )
    return _page(
        f"Approve {entry['client_name']}", body, nonce=nonce, script=_COUNTDOWN
    )


async def approval_submit(request: Request) -> HTMLResponse:
    pairing = store(request)
    fields = parse_qs((await request.body()).decode("utf-8", "replace"))
    decision = (fields.get("decision") or [""])[0]
    csrf = (fields.get("csrf") or [""])[0]
    if decision not in {"approve", "deny"} or not csrf:
        return _outcome("Invalid request", "Missing or malformed decision.", 400)
    if decision == "approve" and fields.get("confirm") != ["yes"]:
        return _outcome(
            "Not approved",
            "Confirm that you started this sign-in before approving.",
            400,
        )
    try:
        pairing.decide(
            request.path_params["request_id"], decision == "approve", csrf=csrf
        )
    except ValueError:
        return _outcome(*_UNAVAILABLE, status=400)
    if decision == "approve":
        return _outcome(
            "Editor approved",
            "Return to your editor; it will finish signing in automatically.",
        )
    return _outcome("Request denied", "The editor was not given access.")


acp_pairing_routes = [
    Route("/acp/approve/{request_id}", approval_page, methods=["GET"]),
    Route("/acp/approve/{request_id}", approval_submit, methods=["POST"]),
    Route("/acp/auth/pair", begin, methods=["POST"]),
    Route("/acp/auth/requests/{request_id}/collect", collect, methods=["POST"]),
    Route("/acp/auth/requests/{request_id}/cancel", cancel, methods=["POST"]),
    Route("/acp/auth/requests/{request_id}/decide", decide, methods=["POST"]),
    Route("/acp/auth/status", status, methods=["GET"]),
    Route("/acp/auth/grants/{grant_id}", revoke, methods=["DELETE"]),
    Route("/acp/auth/verify", verify, methods=["POST"]),
]
