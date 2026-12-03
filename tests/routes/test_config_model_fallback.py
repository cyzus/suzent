from types import SimpleNamespace

from suzent.routes import config_routes


def _registry(monkeypatch, configured: set[str]) -> None:
    specs = [
        SimpleNamespace(id="anthropic", aliases=[], label="Anthropic"),
        SimpleNamespace(id="deepseek", aliases=[], label="DeepSeek"),
    ]
    monkeypatch.setattr(
        "suzent.core.providers.catalog.PROVIDER_REGISTRY", specs, raising=False
    )
    monkeypatch.setattr(
        "suzent.core.providers.helpers.get_configured_provider_ids", lambda: configured
    )


def test_a_synced_model_without_a_key_here_falls_back(monkeypatch) -> None:
    _registry(monkeypatch, {"deepseek"})

    assert config_routes._model_without_key(
        "anthropic/claude-sonnet", "deepseek/deepseek-chat"
    ) == {
        "wanted": "anthropic/claude-sonnet",
        "provider": "Anthropic",
        "using": "deepseek/deepseek-chat",
    }


def test_a_model_with_a_key_or_unknown_provider_is_kept(monkeypatch) -> None:
    _registry(monkeypatch, {"anthropic", "deepseek"})

    assert config_routes._model_without_key("anthropic/claude", "deepseek/chat") is None
    assert config_routes._model_without_key("custom-model", "deepseek/chat") is None
    assert config_routes._model_without_key("mystery/model", "deepseek/chat") is None
    assert config_routes._model_without_key("anthropic/claude", None) is None
