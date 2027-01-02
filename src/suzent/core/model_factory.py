"""
Model factory for pydantic-ai — registry-driven dispatch.

Maps LiteLLM-style model IDs (``provider/model-name``) to pydantic-ai model
objects.  Routing is determined by the provider's ``api_type`` from the
provider registry (``config/providers.json``), eliminating hardcoded
``elif`` chains.

Dispatch strategy (in priority order):
    1. **Dedicated handlers** — providers with unique pydantic-ai integration
       (``google``, ``xai``, ``openrouter``, ``ollama``, ``litellm_proxy``).
    2. **Native pydantic-ai provider class** — ``native_provider`` field in
       the registry (e.g. DeepSeekProvider, MoonshotAIProvider).
    3. **Compat routing** — ``api_type`` + ``base_url`` from the registry
       (OpenAI-compat or Anthropic-compat third parties).
    4. **Direct api_type match** — providers that share a protocol with a
       first-party provider (e.g. ``api_type: "openai"`` without base_url
       uses the standard OpenAI endpoint).
"""

from __future__ import annotations

import asyncio
import contextvars
import importlib
import json
import os
import re
import threading
import weakref
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlparse

import httpx

from suzent.core.prompt_cache import CacheRouting, register_cache_routing
from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID, ProviderSpec
from suzent.core.providers.helpers import resolve_api_key
from suzent.logger import get_logger

if TYPE_CHECKING:
    from pydantic_ai.models import Model

logger = get_logger(__name__)

_model_cache_loop: contextvars.ContextVar[asyncio.AbstractEventLoop | None] = (
    contextvars.ContextVar("suzent_model_cache_loop", default=None)
)


@contextmanager
def bind_model_cache_loop(loop: asyncio.AbstractEventLoop | None) -> Iterator[None]:
    """Bind the owning event loop across an ``asyncio.to_thread`` model build."""
    token = _model_cache_loop.set(loop)
    try:
        yield
    finally:
        _model_cache_loop.reset(token)


def _current_cache_loop() -> asyncio.AbstractEventLoop | None:
    loop = _model_cache_loop.get()
    if loop is None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return None
    if loop.is_closed():
        return None
    return loop


class _LoopScopedCache:
    """Thread-safe, per-event-loop bounded cache with in-flight deduplication.

    HTTP/TLS clients (such as ``GoogleProvider``'s ``google.genai.Client``) bind
    connection pools to the event loop they run on and cost seconds to construct
    on Windows due to ``ssl.create_default_context()``. Scoping the cache by
    event loop reuses warm clients for the server's lifetime while preventing
    cross-loop reuse in tests and freeing entries when a loop is collected.
    """

    def __init__(self, max_entries_per_loop: int) -> None:
        self._max_entries = max_entries_per_loop
        self._lock = threading.Lock()
        self._by_loop: weakref.WeakKeyDictionary[
            asyncio.AbstractEventLoop, dict[tuple[Any, ...], Any]
        ] = weakref.WeakKeyDictionary()
        self._in_flight: dict[tuple[int, tuple[Any, ...]], threading.Event] = {}

    def _prune_closed_loops_locked(self) -> None:
        """Drop buckets for closed loops even when a cached client references its loop."""
        closed = [lp for lp in list(self._by_loop) if lp.is_closed()]
        for lp in closed:
            self._by_loop.pop(lp, None)

    def get_or_build(self, key: tuple[Any, ...], builder: Callable[[], Any]) -> Any:
        loop = _current_cache_loop()
        if loop is None:
            return builder()

        loop_key = (id(loop), key)
        while True:
            with self._lock:
                self._prune_closed_loops_locked()
                if loop.is_closed():
                    return builder()
                bucket = self._by_loop.get(loop)
                if bucket is not None and key in bucket:
                    return bucket[key]
                inflight = self._in_flight.get(loop_key)
                if inflight is None:
                    inflight = threading.Event()
                    self._in_flight[loop_key] = inflight
                    break
            inflight.wait()

        try:
            value = builder()
            with self._lock:
                self._prune_closed_loops_locked()
                if not loop.is_closed():
                    bucket = self._by_loop.setdefault(loop, {})
                    if key not in bucket and len(bucket) >= self._max_entries:
                        bucket.pop(next(iter(bucket)))
                    bucket[key] = value
            return value
        finally:
            with self._lock:
                self._in_flight.pop(loop_key, None)
            inflight.set()

    def clear(self) -> None:
        with self._lock:
            self._by_loop.clear()


_google_provider_cache = _LoopScopedCache(max_entries_per_loop=16)
_decision_model_cache = _LoopScopedCache(max_entries_per_loop=32)


def clear_model_caches() -> None:
    """Clear cached providers and decision models (primarily for tests)."""
    _decision_model_cache.clear()
    _google_provider_cache.clear()


def _get_google_provider(api_key: str) -> Any:
    from pydantic_ai.providers.google import GoogleProvider

    return _google_provider_cache.get_or_build(
        (GoogleProvider, api_key),
        lambda: GoogleProvider(api_key=api_key),
    )


_CHATGPT_UNSUPPORTED_PARAMS = {
    "max_output_tokens",
    "top_logprobs",
    "prompt_cache_key",
    "prompt_cache_retention",
}

# pydantic-ai and the OpenAI SDK give a connection 5s, which a slow proxy or an
# unsteady network (common in mainland China) misses three tries in a row and
# the user sees "Request timed out." before the provider was ever reached.
# Phases that differ are left alone by pydantic-ai's connect cap, so this
# lengthens the connect budget while keeping the SDK's 600s read budget.
_OPENAI_COMPAT_TIMEOUT = httpx.Timeout(600.0, connect=15.0)


def _openai_compat_settings() -> Any:
    from pydantic_ai.settings import ModelSettings

    return ModelSettings(timeout=_OPENAI_COMPAT_TIMEOUT)


def _chatgpt_model_profile(default: dict[str, Any]) -> dict[str, Any]:
    """Disable hosted tool search for the ChatGPT subscription endpoint.

    The Codex Responses endpoint can emit tool-search output items whose ``tso_``
    identity cannot be correlated by the standard Responses stream adapter.  By
    marking only that native tool as unsupported, Pydantic AI automatically uses
    its local ``search_tools`` fallback while preserving every other capability
    from the resolved OpenAI model profile.
    """
    from pydantic_ai.native_tools._tool_search import ToolSearchTool

    supported_native_tools = default.get("supported_native_tools", frozenset())
    return {
        **default,
        "supported_native_tools": supported_native_tools - {ToolSearchTool},
    }


def drop_foreign_reasoning_ids(messages: list[Any]) -> list[Any]:
    """Unbind thinking parts that are not Responses reasoning items.

    The Responses API replays a thinking part as a ``reasoning`` item keyed by
    its id, and rejects any id that does not start with ``rs_``. Chat-completions
    models label their thinking with the field it came from (``reasoning_content``)
    and report the same ``openai`` provider, so after a model switch pydantic-ai
    takes those parts for its own and every later request in the chat fails
    with a 400. Without an id the part is sent as tagged assistant text, which
    keeps the reasoning in context.
    """
    from pydantic_ai.messages import ModelResponse, ThinkingPart

    def foreign(part: Any) -> bool:
        return (
            isinstance(part, ThinkingPart)
            and part.id is not None
            and not part.id.startswith("rs_")
        )

    cleaned: list[Any] = []
    for message in messages:
        if isinstance(message, ModelResponse) and any(
            foreign(p) for p in message.parts
        ):
            message = replace(
                message,
                parts=[replace(p, id=None) if foreign(p) else p for p in message.parts],
            )
        cleaned.append(message)
    return cleaned


def _rewrite_chatgpt_request(
    request: httpx.Request, default_instructions: str
) -> httpx.Request:
    """Apply ChatGPT Responses API quirks without replacing HTTPX's transport."""
    try:
        body = json.loads(request.content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return request
    if not isinstance(body, dict):
        return request

    for key in _CHATGPT_UNSUPPORTED_PARAMS:
        body.pop(key, None)
    if not body.get("instructions"):
        body["instructions"] = default_instructions
    body["store"] = False
    body["stream"] = True

    content = json.dumps(body).encode()
    headers = dict(request.headers)
    headers["accept"] = "text/event-stream"
    headers["content-type"] = "application/json"
    headers["content-length"] = str(len(content))
    return httpx.Request(
        request.method,
        request.url,
        headers=headers,
        content=content,
        extensions=request.extensions,
    )


_SSE_EVENT_BOUNDARY = re.compile(rb"\r?\n\r?\n")


def _sse_event_data(block: bytes) -> dict[str, Any] | None:
    for line in block.splitlines():
        if line.startswith(b"data:"):
            try:
                data = json.loads(line[5:].strip())
            except (json.JSONDecodeError, UnicodeDecodeError):
                return None
            return data if isinstance(data, dict) else None
    return None


def _sse_args_delta(item_id: str, output_index: Any, arguments: str) -> bytes:
    event = {
        "type": "response.function_call_arguments.delta",
        "item_id": item_id,
        "output_index": output_index,
        "delta": arguments,
        "sequence_number": 0,
    }
    return (
        b"event: response.function_call_arguments.delta\ndata: "
        + json.dumps(event).encode()
        + b"\n\n"
    )


class _ChatGPTFunctionArgsStream(httpx.AsyncByteStream):
    """Re-emit function-call arguments the ChatGPT backend only puts in done events.

    When a response holds several parallel function calls, the ChatGPT backend
    streams no ``function_call_arguments.delta`` for them: each call's
    arguments appear only in ``function_call_arguments.done`` and
    ``output_item.done``. pydantic-ai assembles arguments from the added item
    and the deltas alone, so every parallel call reached its tool with ``{}``
    and failed validation. A call whose arguments never arrived gets a single
    delta carrying them, inserted just before its done event; calls that did
    stream are passed through untouched.
    """

    def __init__(self, inner: httpx.AsyncByteStream) -> None:
        self._inner = inner
        self._streamed: dict[str, bool] = {}

    def _rewrite(self, block: bytes) -> bytes:
        data = _sse_event_data(block)
        if data is None:
            return block
        event_type = data.get("type")
        item = data.get("item") if isinstance(data.get("item"), dict) else {}
        if event_type == "response.output_item.added":
            if item.get("type") == "function_call" and item.get("id"):
                self._streamed[item["id"]] = bool(item.get("arguments"))
            return block
        if event_type == "response.function_call_arguments.delta":
            if data.get("delta"):
                self._streamed[str(data.get("item_id"))] = True
            return block

        if event_type == "response.function_call_arguments.done":
            item_id, arguments = str(data.get("item_id")), data.get("arguments")
        elif (
            event_type == "response.output_item.done"
            and item.get("type") == "function_call"
        ):
            item_id, arguments = str(item.get("id")), item.get("arguments")
        else:
            return block
        if self._streamed.get(item_id, True) or not isinstance(arguments, str):
            return block
        self._streamed[item_id] = True
        if not arguments:
            return block
        return _sse_args_delta(item_id, data.get("output_index"), arguments) + block

    async def __aiter__(self) -> AsyncIterator[bytes]:
        buffer = b""
        async for chunk in self._inner:
            buffer += chunk
            while match := _SSE_EVENT_BOUNDARY.search(buffer):
                block = buffer[: match.end()]
                buffer = buffer[match.end() :]
                yield self._rewrite(block)
        if buffer:
            yield self._rewrite(buffer)

    async def aclose(self) -> None:
        await self._inner.aclose()


class _ChatGPTHTTPClient(httpx.AsyncClient):
    """HTTPX client that preserves default system-proxy transport selection."""

    def __init__(self, default_instructions: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._default_instructions = default_instructions

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        request = _rewrite_chatgpt_request(request, self._default_instructions)
        response = await super().send(request, **kwargs)
        if request.url.path.endswith("/responses"):
            response.stream = _ChatGPTFunctionArgsStream(response.stream)
        return response


def _merge_system_content(messages: list[dict[str, Any]]) -> str | list[Any]:
    contents = [message.get("content") for message in messages]
    if all(content is None or isinstance(content, str) for content in contents):
        return "\n\n".join(content for content in contents if content)

    parts: list[Any] = []
    for content in contents:
        if isinstance(content, list):
            parts.extend(content)
        elif isinstance(content, str) and content:
            parts.append({"type": "text", "text": content})
    return parts


def _rewrite_local_openai_request(request: httpx.Request) -> httpx.Request:
    """Normalize system-message ordering for strict local chat templates."""
    if not request.url.path.endswith("/chat/completions"):
        return request

    try:
        body = json.loads(request.content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return request
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        return request

    messages = [message for message in body["messages"] if isinstance(message, dict)]
    system_messages = [
        message for message in messages if message.get("role") == "system"
    ]
    if not system_messages:
        return request

    non_system_messages = [
        message for message in messages if message.get("role") != "system"
    ]
    merged_system = dict(system_messages[0])
    merged_system["content"] = _merge_system_content(system_messages)
    body["messages"] = [merged_system, *non_system_messages]

    content = json.dumps(body).encode()
    headers = dict(request.headers)
    headers["content-type"] = "application/json"
    headers["content-length"] = str(len(content))
    return httpx.Request(
        request.method,
        request.url,
        headers=headers,
        content=content,
        extensions=request.extensions,
    )


class _LocalOpenAIHTTPClient(httpx.AsyncClient):
    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        request = _rewrite_local_openai_request(request)
        return await super().send(request, **kwargs)


# ---------------------------------------------------------------------------
# API-type handler registry
# ---------------------------------------------------------------------------
# Maps api_type → callable(model_name, api_key, spec) → pydantic-ai Model.
# Each handler lazily imports the pydantic-ai classes it needs.


def _resolve_base_url(spec: ProviderSpec) -> str | None:
    """The provider's ``*_BASE_URL`` override if the user set one, else its default."""
    for field in spec.fields:
        if field.get("key", "").endswith("BASE_URL"):
            env_key = field["key"]
            resolved_base_url = None
            try:
                from suzent.core.secrets import get_secret_manager

                resolved_base_url = get_secret_manager().get(env_key)
            except Exception:
                pass
            if not resolved_base_url:
                resolved_base_url = os.environ.get(env_key)
            if resolved_base_url:
                return resolved_base_url
            break
    return spec.base_url


# OpenAI-compatible providers that accept inline `video_url` content parts on
# `/chat/completions`, which pydantic-ai's stock OpenAIChatModel rejects.
_OPENAI_COMPAT_VIDEO_PROVIDERS: frozenset[str] = frozenset({"dashscope"})


def _create_openai_model(model_name: str, api_key: str, spec: ProviderSpec) -> object:
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    base_url = _resolve_base_url(spec) or os.environ.get("OPENAI_BASE_URL")
    if spec.id in {"vllm", "sglang"}:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=api_key or "local",
            base_url=base_url,
            http_client=_LocalOpenAIHTTPClient(),
        )
        local_model = OpenAIChatModel(
            model_name,
            provider=OpenAIProvider(openai_client=client),
            settings=_openai_compat_settings(),
        )
        _register_openai_compat_routing(local_model, spec, base_url)
        return local_model

    model_cls: type[OpenAIChatModel] = OpenAIChatModel
    if spec.id in _OPENAI_COMPAT_VIDEO_PROVIDERS:

        class _VideoOpenAIChatModel(OpenAIChatModel):
            async def _map_binary_content_item(self, item: Any) -> Any:
                if item.is_video:
                    return {"type": "video_url", "video_url": {"url": item.data_uri}}
                return await super()._map_binary_content_item(item)

        model_cls = _VideoOpenAIChatModel

    model = model_cls(
        model_name,
        provider=OpenAIProvider(api_key=api_key or "local", base_url=base_url),
        settings=_openai_compat_settings(),
    )
    _register_openai_compat_routing(model, spec, base_url)
    return model


def _register_openai_compat_routing(
    model: Model, spec: ProviderSpec, base_url: str | None
) -> None:
    # pydantic-ai sends `prompt_cache_key` to whatever endpoint it is given, and
    # only OpenAI documents it; everyone else on this protocol gets the header.
    if spec.id == "openai" and (
        not base_url or urlparse(base_url).hostname == "api.openai.com"
    ):
        register_cache_routing(model, CacheRouting.PROMPT_CACHE_KEY)
    else:
        register_cache_routing(model, CacheRouting.SESSION_AFFINITY_HEADER)


def anthropic_cache_settings(base_url: str | None) -> dict[str, Any]:
    """Prompt-caching settings for an Anthropic-protocol endpoint.

    Anthropic caches nothing unless the request marks breakpoints. Tools and
    instructions get their own breakpoints so a rewritten history still reuses
    them. Compatible third-party endpoints may not implement the top-level
    automatic breakpoint, so they get an explicit one on the last message instead.
    Every breakpoint gets the configured TTL, since a longer-lived breakpoint may
    not follow a shorter one.
    """
    from suzent.config import CONFIG

    ttl: bool | str = True
    if CONFIG.anthropic_prompt_cache_ttl == "1h":
        ttl = "1h"
    settings: dict[str, Any] = {
        "anthropic_cache_tool_definitions": ttl,
        "anthropic_cache_instructions": ttl,
    }
    if base_url:
        settings["anthropic_cache_messages"] = ttl
    else:
        settings["anthropic_cache"] = ttl
    return settings


def _create_anthropic_model(
    model_name: str, api_key: str, spec: ProviderSpec
) -> object:
    from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
    from pydantic_ai.providers.anthropic import AnthropicProvider

    base_url = _resolve_base_url(spec)
    # A keyless endpoint still needs a key here, or the SDK falls back to
    # ANTHROPIC_API_KEY and sends the first-party secret to that endpoint.
    kwargs: dict[str, Any] = {
        "api_key": api_key or ("local" if spec.api_key_optional else "")
    }
    if base_url:
        kwargs["base_url"] = base_url
    settings = anthropic_cache_settings(base_url)
    if not base_url:
        # Without it the API buffers each tool argument until it is complete, so
        # writing a large file goes silent for minutes and trips the idle
        # timeout. Compatible proxies may reject the field, so only first party.
        settings["anthropic_eager_input_streaming"] = True
    return AnthropicModel(
        model_name,
        provider=AnthropicProvider(**kwargs),
        settings=AnthropicModelSettings(**settings),
    )


def _create_google_model(model_name: str, api_key: str, spec: ProviderSpec) -> object:
    from suzent.core.providers.google_stream import ObservedGoogleModel
    from pydantic_ai.settings import ModelSettings

    settings_kwargs = spec.model_settings or {
        "google_thinking_config": {"include_thoughts": True}
    }
    settings = ModelSettings(**settings_kwargs)
    return ObservedGoogleModel(
        model_name, provider=_get_google_provider(api_key), settings=settings
    )


def _create_xai_model(model_name: str, api_key: str, spec: ProviderSpec) -> object:
    from pydantic_ai.models.xai import XaiModel
    from pydantic_ai.providers.xai import XaiProvider

    return XaiModel(model_name, provider=XaiProvider(api_key=api_key))


def _create_openrouter_model(
    model_name: str, api_key: str, spec: ProviderSpec
) -> object:
    from pydantic_ai.models.openrouter import OpenRouterModel
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    return OpenRouterModel(model_name, provider=OpenRouterProvider(api_key=api_key))


def _create_ollama_model(model_name: str, _api_key: str, spec: ProviderSpec) -> object:
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.ollama import OllamaProvider

    base_url = os.environ.get("OLLAMA_BASE_URL") or "http://localhost:11434"
    return OpenAIChatModel(model_name, provider=OllamaProvider(base_url=base_url))


def _create_chatgpt_model(model_name: str, _api_key: str, spec: ProviderSpec) -> object:
    from suzent.core.providers.chatgpt_auth import (
        chatgpt_api_base,
        chatgpt_default_headers,
        chatgpt_default_instructions,
        create_authenticator,
        get_account_id,
        get_valid_access_token,
    )
    from pydantic_ai.models.openai import OpenAIResponsesModel
    from pydantic_ai.providers.openai import OpenAIProvider
    from openai import AsyncOpenAI

    auth = create_authenticator()
    token = get_valid_access_token(auth)
    if not token:
        raise RuntimeError(
            "ChatGPT Subscription is not authenticated. "
            "Open Settings → ChatGPT Subscription and sign in first."
        )

    _chatgpt_instructions = chatgpt_default_instructions()

    # The ChatGPT Responses API has several quirks vs standard OpenAI Responses API:
    # - Requires exactly `accept: text/event-stream` (SDK merges application/json in)
    # - Requires non-empty `instructions` and `store: false`
    # - Only accepts `stream: true` (must always stream)
    # - Does not accept max_output_tokens and other standard params
    http_client = _ChatGPTHTTPClient(_chatgpt_instructions)
    client = AsyncOpenAI(
        api_key=token,
        base_url=chatgpt_api_base(),
        default_headers=chatgpt_default_headers(token, get_account_id(auth)),
        http_client=http_client,
    )

    # Subclass to always use the streaming path — the ChatGPT API only accepts stream=true,
    # so we collect the stream even for non-streaming agent calls.
    from pydantic_ai.models import ModelMessage, ModelRequestParameters, ModelResponse
    from pydantic_ai.settings import ModelSettings

    class _ChatGPTResponsesModel(OpenAIResponsesModel):
        @asynccontextmanager
        async def request_stream(
            self,
            messages: list[ModelMessage],
            model_settings: ModelSettings | None,
            model_request_parameters: ModelRequestParameters,
            run_context: Any = None,
        ) -> AsyncIterator[Any]:
            async with super().request_stream(
                drop_foreign_reasoning_ids(messages),
                model_settings,
                model_request_parameters,
                run_context=run_context,
            ) as streamed:
                yield streamed

        async def request(
            self,
            messages: list[ModelMessage],
            model_settings: ModelSettings | None,
            model_request_parameters: ModelRequestParameters,
        ) -> ModelResponse:
            # Always use the stream path since ChatGPT API only accepts stream=true.
            async with self.request_stream(
                messages, model_settings, model_request_parameters
            ) as streamed:
                async for _ in streamed:
                    pass
                return streamed.get()

    model = _ChatGPTResponsesModel(
        model_name,
        provider=OpenAIProvider(openai_client=client),
        profile=_chatgpt_model_profile,
    )
    register_cache_routing(model, CacheRouting.SESSION_HEADER)
    return model


def _create_litellm_proxy_model(
    model_name: str, _api_key: str, spec: ProviderSpec
) -> object:
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.litellm import LiteLLMProvider

    base_url = os.environ.get("LITELLM_BASE_URL") or os.environ.get(
        "LITELLM_PROXY_API_BASE"
    )
    if not base_url:
        raise RuntimeError(
            "LITELLM_BASE_URL not set; cannot load litellm_proxy models. "
            "Configure it in Settings → Providers."
        )
    api_key = (
        os.environ.get("LITELLM_MASTER_KEY")
        or os.environ.get("LITELLM_PROXY_API_KEY")
        or "sk-1234"
    )
    return OpenAIChatModel(
        model_name, provider=LiteLLMProvider(api_key=api_key, api_base=base_url)
    )


# Maps api_type → handler function
_API_TYPE_HANDLERS: dict[str, Any] = {
    "openai": _create_openai_model,
    "anthropic": _create_anthropic_model,
    "google": _create_google_model,
    "xai": _create_xai_model,
    "openrouter": _create_openrouter_model,
    "ollama": _create_ollama_model,
    "litellm_proxy": _create_litellm_proxy_model,
    "chatgpt_subscription": _create_chatgpt_model,
}


# ---------------------------------------------------------------------------
# Native provider helper
# ---------------------------------------------------------------------------


def _create_via_native_provider(
    model_name: str, api_key: str, spec: ProviderSpec
) -> object:
    """Create a model using the provider's native pydantic-ai provider class."""
    from pydantic_ai.models.openai import OpenAIChatModel

    native = spec.native_provider
    assert native is not None
    module = importlib.import_module(native["module"])
    provider_cls = getattr(module, native["class"])
    base_url = _resolve_base_url(spec)
    if not base_url:
        model = OpenAIChatModel(
            model_name,
            provider=provider_cls(api_key=api_key),
            settings=_openai_compat_settings(),
        )
        _register_openai_compat_routing(model, spec, base_url)
        return model

    # The native classes hard-code one endpoint (MoonshotAIProvider points at
    # the international api.moonshot.ai, which rejects a mainland key), so a
    # registry base_url goes in through the client while the class still
    # supplies the model profile.
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=api_key, base_url=base_url)
    model = OpenAIChatModel(
        model_name,
        provider=provider_cls(openai_client=client),
        settings=_openai_compat_settings(),
    )
    _register_openai_compat_routing(model, spec, base_url)
    return model


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def create_pydantic_ai_model(model_id: str) -> object:
    """Create a pydantic-ai model reference from a LiteLLM-style model ID.

    Args:
        model_id: LiteLLM-style model identifier, e.g.
            ``"openai/gpt-4.1"``, ``"gemini/gemini-2.5-pro"``,
            ``"deepseek/deepseek-chat"``, ``"litellm_proxy/my-model"``.
    """
    prefix, _, model_name = model_id.partition("/")
    if not model_name:
        model_name = model_id

    spec = PROVIDER_REGISTRY_BY_ID.get(prefix)
    if spec is None:
        raise RuntimeError(
            f"Unknown model provider '{prefix}' in model ID '{model_id}'. "
            f"Register it in config/providers.json (or config/providers.user.json "
            f"for custom providers)."
        )

    # Resolve API key (ollama / litellm_proxy / chatgpt_subscription manage their own auth)
    api_key = resolve_api_key(prefix)
    requires_key = (
        spec.api_type not in ("ollama", "chatgpt_subscription")
        and not spec.api_key_optional
    )

    if requires_key and not api_key:
        raise RuntimeError(
            f"No API key configured for model '{model_id}'. "
            f"Add your credentials in Settings → Providers."
        )

    # Dispatch: native provider class takes priority over base_url compat
    if spec.has_native_provider:
        logger.debug(
            "Mapped {} -> OpenAIChatModel via {}",
            model_id,
            spec.native_provider["class"],
        )
        return _create_via_native_provider(model_name, api_key or "", spec)

    handler = _API_TYPE_HANDLERS.get(spec.api_type)
    if handler is None:
        raise RuntimeError(
            f"Unsupported api_type '{spec.api_type}' for provider '{prefix}'. "
            f"Supported types: {', '.join(sorted(_API_TYPE_HANDLERS))}."
        )

    logger.debug(
        "Mapped {} -> {} (api_type={}, base_url={})",
        model_id,
        handler.__name__,
        spec.api_type,
        spec.base_url,
    )
    return handler(model_name, api_key or "", spec)


def create_decision_model(model_id: str) -> object:
    """Create a pydantic-ai decision model from a model ID.

    Decision models answer typed questions instead of writing text. Which
    request format a provider speaks is its ``decisions_protocol``: OpenAI's
    ``/v1/decisions`` (OpenAI, or a LiteLLM proxy in front of other vendors),
    the ``/v1/systemone`` protocol (TypeSafe's Jev, self-hosted servers), or
    Gemini's own API. Keys and base URLs come from Settings → Providers.
    """
    prefix, _, model_name = model_id.partition("/")
    spec = PROVIDER_REGISTRY_BY_ID.get(prefix)
    if spec is None or not model_name:
        raise RuntimeError(f"Unknown decision model '{model_id}'.")
    api_key = resolve_api_key(prefix)
    if not api_key and not spec.api_key_optional:
        raise RuntimeError(
            f"No API key configured for model '{model_id}'. "
            f"Add your credentials in Settings → Providers."
        )
    base_url = _resolve_base_url(spec)
    match spec.decisions_protocol:
        case "gemini":
            from pydantic_ai.models.google_decisions import GoogleDecisionsModel
            from pydantic_ai.providers.google import GoogleProvider

            return _decision_model_cache.get_or_build(
                (
                    model_id,
                    "gemini",
                    api_key,
                    None,
                    GoogleDecisionsModel,
                    GoogleProvider,
                ),
                lambda: GoogleDecisionsModel(
                    model_name, provider=_get_google_provider(api_key)
                ),
            )
        case "openai":
            from pydantic_ai.models.openai_decisions import OpenAIDecisionsModel
            from pydantic_ai.providers.openai import OpenAIProvider

            if spec.id == "openai":
                base_url = base_url or os.environ.get("OPENAI_BASE_URL")
            resolved_key = api_key or "none"
            return _decision_model_cache.get_or_build(
                (
                    model_id,
                    "openai",
                    resolved_key,
                    base_url,
                    OpenAIDecisionsModel,
                    OpenAIProvider,
                ),
                lambda: OpenAIDecisionsModel(
                    model_name,
                    provider=OpenAIProvider(api_key=resolved_key, base_url=base_url),
                ),
            )
        case "system_one":
            from pydantic_ai.models.system_one import SystemOneModel
            from pydantic_ai.providers.system_one import SystemOneProvider

            if not base_url:
                raise RuntimeError(f"Provider '{prefix}' has no base URL set.")
            return _decision_model_cache.get_or_build(
                (
                    model_id,
                    "system_one",
                    api_key,
                    base_url,
                    SystemOneModel,
                    SystemOneProvider,
                ),
                lambda: SystemOneModel(
                    model_name,
                    provider=SystemOneProvider(base_url=base_url, api_key=api_key),
                ),
            )
    raise RuntimeError(
        f"Provider '{prefix}' doesn't serve decision models. Use OpenAI, Gemini, "
        "a LiteLLM proxy, or a provider with a decisions_protocol."
    )


def create_fallback_model(model_ids: list[str]) -> object:
    """Create a FallbackModel from multiple model IDs.

    If only one model ID is provided, returns a single model (no wrapping).

    Args:
        model_ids: List of LiteLLM-style model identifiers.
    """
    if not model_ids:
        raise ValueError("At least one model ID is required for fallback.")

    models = [create_pydantic_ai_model(mid) for mid in model_ids]
    if len(models) == 1:
        return models[0]

    from pydantic_ai.models.fallback import FallbackModel

    return FallbackModel(*models)


# ---------------------------------------------------------------------------
# Thinking / reasoning effort
# ---------------------------------------------------------------------------

THINKING_EFFORTS: tuple[str, ...] = ("minimal", "low", "medium", "high", "xhigh")
"""Effort levels accepted by pydantic-ai's unified ``thinking`` model setting."""


def normalize_thinking(value: Any) -> str | bool | None:
    """Normalize a stored thinking preference into a pydantic-ai thinking level.

    Returns ``None`` when the model's own default should be left untouched,
    ``False`` to switch thinking off, or one of :data:`THINKING_EFFORTS`.
    """
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if not text or text in {"auto", "default", "inherit"}:
        return None
    if text in {"off", "none", "false", "disabled", "0"}:
        return False
    if text in {"on", "true", "enabled", "1"}:
        return True
    if text in THINKING_EFFORTS:
        return text
    logger.warning(
        "Unknown thinking preference {!r}; falling back to the model default", value
    )
    return None


LOCAL_OPENAI_SERVER_PROVIDERS: frozenset[str] = frozenset({"vllm", "sglang"})
"""Self-hosted OpenAI-compatible servers, which need the chat template switch."""

ThinkingSupport = Literal["effort", "toggle", "none"]


def resolve_thinking_support(model_id: str | None) -> ThinkingSupport:
    """Describe what thinking control makes sense for ``model_id``.

    - ``"toggle"``: self-hosted vLLM/SGLang servers, where ``build_thinking_settings``
      maps the setting onto ``chat_template_kwargs.enable_thinking``.
    - ``"none"``: models with verified, non-stub registry metadata whose
      ``supports_reasoning`` flag is ``False``.
    - ``"effort"``: verified reasoning models, plus newly discovered / uncataloged
      models (stubs or missing entries) so fresh releases are never locked out.
    """
    if not model_id or not isinstance(model_id, str):
        return "effort"
    provider_id = model_id.partition("/")[0].strip().lower()
    if provider_id in LOCAL_OPENAI_SERVER_PROVIDERS:
        return "toggle"

    from suzent.core.model_registry import get_model_registry

    caps = get_model_registry().get_capabilities(model_id)
    if caps is not None and not caps.is_stub and not caps.supports_reasoning:
        return "none"
    return "effort"


def build_thinking_settings(
    value: Any, provider_id: str | None = None
) -> dict[str, Any]:
    """Build ``ModelSettings`` kwargs that apply the requested thinking level.

    pydantic-ai silently drops the unified ``thinking`` setting for models whose
    profile does not support reasoning, so the result is safe to pass to any
    provider.
    """
    level = normalize_thinking(value)
    if level is None:
        return {}
    settings: dict[str, Any] = {
        "thinking": level,
        # A provider-native thinking config outranks the unified setting, and
        # config/providers.json ships one for Gemini (``include_thoughts``).
        # Blanking it lets the chosen effort reach the model; pydantic-ai
        # re-enables thought summaries itself for every level above "off".
        "google_thinking_config": {},
    }
    if provider_id in LOCAL_OPENAI_SERVER_PROVIDERS:
        # A locally served model resolves to the plain OpenAI profile, which
        # reports no thinking support, so the unified setting never leaves the
        # process — the server keeps whatever its chat template defaults to
        # (Qwen3 and friends: thinking on). vLLM and SGLang expose the real
        # switch through the chat template instead. Templates that do not read
        # `enable_thinking` simply ignore the extra kwarg.
        settings["extra_body"] = {
            "chat_template_kwargs": {"enable_thinking": level is not False}
        }
    return settings
