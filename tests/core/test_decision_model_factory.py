import threading

import pytest
from pydantic import BaseModel
from pydantic_ai.models.google_decisions import GoogleDecisionsModel
from pydantic_ai.models.openai_decisions import OpenAIDecisionsModel
from pydantic_ai.models.system_one import SystemOneModel

from suzent.core import decisions, model_factory
from suzent.core.providers.catalog import ProviderSpec


async def test_decision_client_setup_runs_off_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    threads: list[int] = []

    def unavailable(model_id: str) -> object:
        threads.append(threading.get_ident())
        raise RuntimeError("offline")

    monkeypatch.setattr(decisions, "configured_decision_model", lambda: "test/model")
    monkeypatch.setattr(model_factory, "create_decision_model", unavailable)
    assert await decisions.decide(BaseModel, "sample", instructions="test") is None
    assert len(threads) == 1
    assert threads[0] != threading.get_ident()


def _provider(monkeypatch, spec: ProviderSpec, key: str | None = "test-key") -> None:
    monkeypatch.setitem(model_factory.PROVIDER_REGISTRY_BY_ID, spec.id, spec)
    monkeypatch.setattr(model_factory, "resolve_api_key", lambda _provider: key)


@pytest.mark.parametrize(
    ("protocol", "base_url", "model_class"),
    [
        ("gemini", None, GoogleDecisionsModel),
        ("openai", "https://proxy.example/v1", OpenAIDecisionsModel),
        ("system_one", "https://api.typesafe.example", SystemOneModel),
    ],
)
def test_decision_models_follow_the_providers_protocol(
    monkeypatch, protocol, base_url, model_class
):
    spec = ProviderSpec(
        id="acme",
        label="Acme",
        api_type="openai",
        base_url=base_url,
        decisions_protocol=protocol,
    )
    _provider(monkeypatch, spec)

    model = model_factory.create_decision_model("acme/decider-1")

    assert isinstance(model, model_class)
    assert model.model_name == "decider-1"


def test_system_one_needs_a_base_url(monkeypatch):
    spec = ProviderSpec(
        id="acme", label="Acme", api_type="openai", decisions_protocol="system_one"
    )
    _provider(monkeypatch, spec)

    with pytest.raises(RuntimeError, match="no base URL"):
        model_factory.create_decision_model("acme/decider-1")


def test_providers_without_a_protocol_have_no_decision_models(monkeypatch):
    _provider(monkeypatch, ProviderSpec(id="acme", label="Acme", api_type="openai"))

    with pytest.raises(RuntimeError, match="doesn't serve decision models"):
        model_factory.create_decision_model("acme/chat-1")


def test_shipped_providers_declare_their_protocols():
    from suzent.core.providers.catalog import PROVIDER_REGISTRY_BY_ID

    assert PROVIDER_REGISTRY_BY_ID["openai"].decisions_protocol == "openai"
    assert PROVIDER_REGISTRY_BY_ID["gemini"].decisions_protocol == "gemini"
    assert PROVIDER_REGISTRY_BY_ID["litellm_proxy"].decisions_protocol == "openai"


@pytest.mark.asyncio
async def test_decision_model_is_cached_per_loop_and_invalidates_on_key_change(
    monkeypatch,
):
    import asyncio

    model_factory.clear_model_caches()
    spec = ProviderSpec(
        id="acme",
        label="Acme",
        api_type="openai",
        base_url="https://proxy.example/v1",
        decisions_protocol="openai",
    )
    current_key = {"value": "key-1"}
    monkeypatch.setitem(model_factory.PROVIDER_REGISTRY_BY_ID, spec.id, spec)
    monkeypatch.setattr(
        model_factory, "resolve_api_key", lambda _provider: current_key["value"]
    )

    m1 = model_factory.create_decision_model("acme/decider-1")
    m2 = model_factory.create_decision_model("acme/decider-1")
    assert m1 is m2

    # Rotating the API key must miss the cache and construct a fresh model.
    current_key["value"] = "key-2"
    m3 = model_factory.create_decision_model("acme/decider-1")
    assert m3 is not m1

    # A different event loop must not reuse an HTTP client bound to the first loop.
    other_loop = asyncio.new_event_loop()
    try:
        with model_factory.bind_model_cache_loop(other_loop):
            m4 = model_factory.create_decision_model("acme/decider-1")
        assert m4 is not m3
    finally:
        other_loop.close()
        model_factory.clear_model_caches()


@pytest.mark.asyncio
async def test_gemini_chat_and_decision_models_share_cached_google_provider(
    monkeypatch,
):
    import asyncio
    import threading
    import time

    model_factory.clear_model_caches()
    created: list[str] = []
    entered = threading.Event()
    release = threading.Event()

    class _FakeGoogleProvider:
        def __init__(self, *, api_key: str):
            created.append(api_key)
            entered.set()
            assert release.wait(5)
            self.api_key = api_key
            self.base_url = "https://generativelanguage.googleapis.com"
            self.client = object()

    import pydantic_ai.providers.google as google_provider_mod

    monkeypatch.setattr(google_provider_mod, "GoogleProvider", _FakeGoogleProvider)
    spec = ProviderSpec(
        id="acme_gem",
        label="Acme Gemini",
        api_type="google",
        decisions_protocol="gemini",
    )
    _provider(monkeypatch, spec, key="gem-secret")

    loop = asyncio.get_running_loop()

    def build_decision():
        with model_factory.bind_model_cache_loop(loop):
            return model_factory.create_decision_model("acme_gem/decider-1")

    t1 = asyncio.create_task(asyncio.to_thread(build_decision))
    t2 = asyncio.create_task(asyncio.to_thread(build_decision))
    await asyncio.to_thread(entered.wait, 3)
    time.sleep(0.02)
    release.set()

    d1, d2 = await asyncio.gather(t1, t2)
    assert d1 is d2
    assert created == ["gem-secret"]

    # Building a Gemini chat model on the same loop + API key reuses the provider.
    chat_model = model_factory.create_pydantic_ai_model("acme_gem/gemini-chat")
    assert chat_model._provider is d1._provider
    assert created == ["gem-secret"]
    model_factory.clear_model_caches()


def test_closed_loop_bucket_is_evicted_even_when_value_references_loop():
    import asyncio
    import gc
    import weakref

    cache = model_factory._LoopScopedCache(max_entries_per_loop=4)
    loop1 = asyncio.new_event_loop()
    loop1_ref = weakref.ref(loop1)

    class _LoopHoldingProvider:
        def __init__(self, owning_loop):
            self._own_client_loop = owning_loop

    with model_factory.bind_model_cache_loop(loop1):
        cache.get_or_build(("k",), lambda lp=loop1: _LoopHoldingProvider(lp))

    loop1.close()
    del loop1

    # Access on a new loop must prune closed-loop buckets so loop1 can be collected.
    loop2 = asyncio.new_event_loop()
    try:
        with model_factory.bind_model_cache_loop(loop2):
            cache.get_or_build(("k",), lambda: _LoopHoldingProvider(loop2))
        gc.collect()
        assert loop1_ref() is None
    finally:
        loop2.close()
        cache.clear()
