import threading
from types import SimpleNamespace

import pytest

from suzent.core.providers import generic


async def test_model_discovery_imports_off_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop_thread = threading.get_ident()
    provider = generic.GenericLiteLLMProvider("example", {})

    def load(name: str) -> SimpleNamespace:
        assert name == "litellm"
        assert threading.get_ident() != loop_thread
        return SimpleNamespace(get_valid_models=lambda **kwargs: ["small"])

    monkeypatch.setattr(generic, "import_module", load)
    monkeypatch.setattr(
        provider, "_resolve_api_key", lambda: ("TEST_MODEL_KEY", "test")
    )
    assert [model.id for model in await provider.list_models()] == ["example/small"]
