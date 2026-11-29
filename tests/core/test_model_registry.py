"""Tests for the model capabilities registry (model_registry.py)."""

import json
import pytest
from unittest.mock import patch

from suzent.core.model_registry import (
    ModelCapabilities,
    ModelRegistry,
    get_model_registry,
    prune_stale_models,
    save_discovered_models,
)


class TestModelCapabilities:
    """Tests for the ModelCapabilities dataclass."""

    def test_defaults(self):
        caps = ModelCapabilities()
        assert caps.mode == "chat"
        assert caps.max_input_tokens == 0
        assert caps.supports_vision is False
        assert caps.supports_video is False
        assert caps.context_window == 0

    def test_context_window(self):
        caps = ModelCapabilities(max_input_tokens=100000, max_output_tokens=8000)
        assert caps.context_window == 108000

    def test_estimate_cost(self):
        caps = ModelCapabilities(
            input_cost_per_token=3e-06,
            output_cost_per_token=1.5e-05,
        )
        cost = caps.estimate_cost(100000, 5000)
        expected = 100000 * 3e-06 + 5000 * 1.5e-05
        assert abs(cost - expected) < 1e-10

    def test_frozen(self):
        caps = ModelCapabilities()
        with pytest.raises(AttributeError):
            caps.mode = "embedding"


class TestModelRegistryFromFile:
    """Tests for ModelRegistry loading from a real JSON file."""

    def test_loads_from_project_config(self):
        registry = get_model_registry()
        # Should have loaded at least some models
        assert len(registry.list_models()) > 0

    def test_known_model_lookup(self):
        registry = get_model_registry()
        caps = registry.get_capabilities("openai/gpt-4.1")
        assert caps is not None
        assert caps.mode == "chat"
        assert caps.max_input_tokens > 0
        assert caps.supports_vision is True
        assert caps.supports_function_calling is True

    def test_unknown_model_returns_none(self):
        registry = get_model_registry()
        assert registry.get_capabilities("nonexistent/model") is None

    def test_context_window_shortcut(self):
        registry = get_model_registry()
        window = registry.get_context_window("gemini/gemini-2.5-pro")
        assert window > 0

    def test_context_window_unknown(self):
        registry = get_model_registry()
        assert registry.get_context_window("nonexistent/model") == 0

    def test_supports_vision_shortcut(self):
        registry = get_model_registry()
        assert registry.supports_vision("anthropic/claude-sonnet-4-6") is True
        assert registry.supports_vision("deepseek/deepseek-chat") is False

    def test_supports_video_uses_curated_capabilities(self):
        registry = get_model_registry()
        assert registry.supports_video("gemini/gemini-2.5-flash") is True
        assert registry.supports_video("dashscope/qwen3-vl-plus") is True
        assert registry.supports_video("openrouter/google/gemini-3.8-flash") is True
        assert registry.supports_video("openai/gpt-4.1") is False
        assert registry.supports_video("nonexistent/model") is False

    def test_supports_reasoning_shortcut(self):
        registry = get_model_registry()
        assert registry.supports_reasoning("openai/o3") is True
        assert registry.supports_reasoning("openai/gpt-4.1") is False

    def test_list_models_by_mode(self):
        registry = get_model_registry()
        chat_models = registry.list_models(mode="chat")
        assert len(chat_models) > 0
        assert all(registry.get_capabilities(m).mode == "chat" for m in chat_models)


class TestModelRegistryCustomJSON:
    """Tests with a custom JSON file."""

    def test_load_custom_file(self, tmp_path):
        caps_file = tmp_path / "model_capabilities.json"
        caps_file.write_text(
            json.dumps(
                {
                    "_schema_version": "1.0",
                    "models": {
                        "custom/my-model": {
                            "mode": "embedding",
                            "max_input_tokens": 512,
                            "output_vector_size": 768,
                        }
                    },
                }
            )
        )

        with patch("suzent.core.model_registry._CAPABILITIES_PATH", caps_file):
            registry = ModelRegistry()

        caps = registry.get_capabilities("custom/my-model")
        assert caps is not None
        assert caps.mode == "embedding"
        assert caps.output_vector_size == 768

    def test_missing_file_returns_empty(self, tmp_path):
        missing = tmp_path / "does_not_exist.json"
        empty_dir = tmp_path / "capabilities"  # doesn't exist → no per-provider files

        with (
            patch("suzent.core.model_registry._CAPABILITIES_PATH", missing),
            patch("suzent.core.model_registry._CAPABILITIES_DIR", empty_dir),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=empty_dir,
            ),
        ):
            registry = ModelRegistry()

        assert len(registry.list_models()) == 0

    def test_malformed_json_returns_empty(self, tmp_path):
        bad_file = tmp_path / "bad.json"
        bad_file.write_text("{not valid json")
        empty_dir = tmp_path / "capabilities"

        with (
            patch("suzent.core.model_registry._CAPABILITIES_PATH", bad_file),
            patch("suzent.core.model_registry._CAPABILITIES_DIR", empty_dir),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=empty_dir,
            ),
        ):
            registry = ModelRegistry()

        assert len(registry.list_models()) == 0

    def test_reload(self, tmp_path):
        caps_file = tmp_path / "model_capabilities.json"
        caps_file.write_text(
            json.dumps(
                {"_schema_version": "1.0", "models": {"test/m1": {"mode": "chat"}}}
            )
        )
        empty_dir = tmp_path / "capabilities"

        with (
            patch("suzent.core.model_registry._CAPABILITIES_PATH", caps_file),
            patch("suzent.core.model_registry._CAPABILITIES_DIR", empty_dir),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=empty_dir,
            ),
        ):
            registry = ModelRegistry()
            assert len(registry.list_models()) == 1

            # Update file
            caps_file.write_text(
                json.dumps(
                    {
                        "_schema_version": "1.0",
                        "models": {
                            "test/m1": {"mode": "chat"},
                            "test/m2": {"mode": "embedding"},
                        },
                    }
                )
            )
            registry.reload()
            assert len(registry.list_models()) == 2


class TestLocalOverlay:
    """The local overlay supplies discovered models without dirtying the
    shipped repo files; shipped curated entries always win."""

    def test_overlay_adds_models_not_shipped(self, tmp_path):
        shipped = tmp_path / "shipped"
        shipped.mkdir()
        (shipped / "acme.json").write_text(
            json.dumps({"models": {"acme/curated": {"mode": "chat"}}}),
            encoding="utf-8",
        )
        overlay = tmp_path / "overlay"
        overlay.mkdir()
        (overlay / "acme.json").write_text(
            json.dumps({"models": {"acme/discovered": {"mode": "chat"}}}),
            encoding="utf-8",
        )
        missing = tmp_path / "no_global.json"

        with (
            patch("suzent.core.model_registry._CAPABILITIES_DIR", shipped),
            patch("suzent.core.model_registry._CAPABILITIES_PATH", missing),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=overlay,
            ),
        ):
            registry = ModelRegistry()

        assert registry.get_capabilities("acme/curated") is not None
        assert registry.get_capabilities("acme/discovered") is not None

    def test_shipped_wins_over_overlay_for_shared_id(self, tmp_path):
        shipped = tmp_path / "shipped"
        shipped.mkdir()
        (shipped / "acme.json").write_text(
            json.dumps(
                {"models": {"acme/m": {"mode": "chat", "max_input_tokens": 128000}}}
            ),
            encoding="utf-8",
        )
        overlay = tmp_path / "overlay"
        overlay.mkdir()
        # Stale bare stub for the same model — must not clobber curated data.
        (overlay / "acme.json").write_text(
            json.dumps({"models": {"acme/m": {"mode": "chat"}}}), encoding="utf-8"
        )
        missing = tmp_path / "no_global.json"

        with (
            patch("suzent.core.model_registry._CAPABILITIES_DIR", shipped),
            patch("suzent.core.model_registry._CAPABILITIES_PATH", missing),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=overlay,
            ),
        ):
            registry = ModelRegistry()

        assert registry.get_context_window("acme/m") == 128000


class TestWriteTarget:
    """save_discovered_models routes writes to the overlay by default, or to
    the tracked repo dir with an explicit maintainer opt-in."""

    def _models(self, path):
        return json.loads(path.read_text(encoding="utf-8"))["models"]

    def test_default_writes_to_overlay_not_repo(self, tmp_path, monkeypatch):
        monkeypatch.delenv("SUZENT_CAPABILITIES_TO_REPO", raising=False)
        shipped = tmp_path / "shipped"
        shipped.mkdir()
        overlay = tmp_path / "overlay"

        with (
            patch("suzent.core.model_registry._CAPABILITIES_DIR", shipped),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=overlay,
            ),
        ):
            save_discovered_models("acme", ["acme/found"])

        assert not (shipped / "acme.json").exists()
        assert "acme/found" in self._models(overlay / "acme.json")

    def test_explicit_maintainer_mode_writes_to_repo(self, tmp_path, monkeypatch):
        monkeypatch.setenv("SUZENT_CAPABILITIES_TO_REPO", "1")
        shipped = tmp_path / "shipped"
        shipped.mkdir()
        overlay = tmp_path / "overlay"

        with (
            patch("suzent.core.model_registry._CAPABILITIES_DIR", shipped),
            patch(
                "suzent.core.model_registry._local_capabilities_dir",
                return_value=overlay,
            ),
        ):
            save_discovered_models("acme", ["acme/found"])

        assert "acme/found" in self._models(shipped / "acme.json")
        assert not overlay.exists()


class TestPruneStaleModels:
    """Tests for prune_stale_models — automatic deprecation cleanup."""

    def _write(self, tmp_path, provider_id, models):
        """Write a provider file into the *local overlay* dir (where prune now
        operates). No shipped repo file exists for these providers, so prune
        sees only the overlay."""
        cap_dir = tmp_path / "capabilities"
        cap_dir.mkdir(exist_ok=True)
        (cap_dir / f"{provider_id}.json").write_text(
            json.dumps({"models": models}), encoding="utf-8"
        )
        return cap_dir

    def _read(self, cap_dir, provider_id):
        return json.loads(
            (cap_dir / f"{provider_id}.json").read_text(encoding="utf-8")
        )["models"]

    def test_removes_stale_stub(self, tmp_path):
        cap_dir = self._write(
            tmp_path,
            "acme",
            {"acme/new": {"mode": "chat"}, "acme/old": {"mode": "chat"}},
        )
        with patch(
            "suzent.core.model_registry._local_capabilities_dir", return_value=cap_dir
        ):
            removed = prune_stale_models("acme", ["acme/new"])

        assert removed == ["acme/old"]
        assert set(self._read(cap_dir, "acme")) == {"acme/new"}

    def test_keeps_curated_entry_even_if_absent(self, tmp_path):
        cap_dir = self._write(
            tmp_path,
            "acme",
            {
                "acme/curated": {"mode": "chat", "max_input_tokens": 128000},
                "acme/stub": {"mode": "chat"},
            },
        )
        with patch(
            "suzent.core.model_registry._local_capabilities_dir", return_value=cap_dir
        ):
            removed = prune_stale_models("acme", ["acme/something-else"])

        assert removed == ["acme/stub"]
        assert "acme/curated" in self._read(cap_dir, "acme")

    def test_empty_live_list_is_noop(self, tmp_path):
        cap_dir = self._write(tmp_path, "acme", {"acme/old": {"mode": "chat"}})
        with patch(
            "suzent.core.model_registry._local_capabilities_dir", return_value=cap_dir
        ):
            removed = prune_stale_models("acme", [])

        assert removed == []
        assert "acme/old" in self._read(cap_dir, "acme")

    def test_missing_file_returns_empty(self, tmp_path):
        cap_dir = tmp_path / "capabilities"
        cap_dir.mkdir()
        with patch(
            "suzent.core.model_registry._local_capabilities_dir", return_value=cap_dir
        ):
            assert prune_stale_models("nope", ["nope/x"]) == []


class TestProviderTwinFallback:
    """`chatgpt/x` and `openai/x` are the same model reached two ways.

    Runtime discovery registers every slug a provider lists, so a model can be
    present as a name with nothing behind it while its twin carries the curated
    numbers — in both directions: `chatgpt/gpt-5.5` ships real values where
    `openai/gpt-5.5` is a bare stub.
    """

    def _registry(self, models):
        registry = ModelRegistry.__new__(ModelRegistry)
        registry._capabilities = models
        return registry

    def test_stub_borrows_its_twin_s_data(self):
        registry = self._registry(
            {
                "openai/gpt-5.5": ModelCapabilities(mode="chat"),
                "chatgpt/gpt-5.5": ModelCapabilities(
                    max_input_tokens=1_050_000, max_output_tokens=128_000
                ),
            }
        )

        assert registry.get_context_window("openai/gpt-5.5") == 1_178_000

    def test_fallback_runs_the_other_way_too(self):
        registry = self._registry(
            {
                "chatgpt/gpt-4.1": ModelCapabilities(mode="chat"),
                "openai/gpt-4.1": ModelCapabilities(
                    max_input_tokens=1_047_576, supports_vision=True
                ),
            }
        )

        assert registry.get_context_window("chatgpt/gpt-4.1") == 1_047_576
        assert registry.supports_vision("chatgpt/gpt-4.1") is True

    def test_real_data_is_never_replaced_by_a_twin(self):
        registry = self._registry(
            {
                "openai/gpt-4.1": ModelCapabilities(max_input_tokens=1_047_576),
                "chatgpt/gpt-4.1": ModelCapabilities(max_input_tokens=128_000),
            }
        )

        assert registry.get_context_window("openai/gpt-4.1") == 1_047_576

    def test_two_stubs_stay_a_stub(self):
        # Borrowing one blank to explain another would only move the blank.
        registry = self._registry(
            {
                "chatgpt/gpt-5.6-sol": ModelCapabilities(mode="chat"),
                "openai/gpt-5.6-sol": ModelCapabilities(mode="chat"),
            }
        )

        assert registry.get_context_window("chatgpt/gpt-5.6-sol") == 0

    def test_other_providers_are_not_twinned(self):
        registry = self._registry(
            {
                "gemini/gemini-3.1-pro-preview": ModelCapabilities(mode="chat"),
                "openai/gemini-3.1-pro-preview": ModelCapabilities(
                    max_input_tokens=999
                ),
            }
        )

        assert registry.get_context_window("gemini/gemini-3.1-pro-preview") == 0

    def test_unprefixed_id_has_no_twin(self):
        registry = self._registry({"gpt-4.1": ModelCapabilities(mode="chat")})

        assert registry.get_capabilities("gpt-4.1").is_stub is True


class TestRelayCapabilityInheritance:
    """Unregistered or stubbed third-party relay/aggregator models inherit
    intrinsic capabilities from the matching canonical first-party entry,
    while resetting pricing and gateway-dependent flags."""

    def _registry(self, models):
        registry = ModelRegistry.__new__(ModelRegistry)
        registry._capabilities = models
        return registry

    def test_nested_relay_id_inherits_intrinsic_caps_and_resets_pricing_and_gateway_flags(
        self,
    ):
        registry = self._registry(
            {
                "anthropic/claude-opus-4-6": ModelCapabilities(
                    mode="chat",
                    supported_endpoints=("/v1/messages",),
                    max_input_tokens=200_000,
                    max_output_tokens=32_000,
                    supports_vision=True,
                    supports_video=True,
                    supports_function_calling=True,
                    supports_reasoning=True,
                    supports_prompt_caching=True,
                    supports_response_schema=True,
                    input_cost_per_token=1.5e-5,
                    output_cost_per_token=7.5e-5,
                ),
            }
        )

        caps = registry.get_capabilities("litellm_proxy/anthropic/claude-opus-4-6")
        assert caps is not None
        assert not caps.is_stub
        assert caps.max_input_tokens == 200_000
        assert caps.max_output_tokens == 32_000
        assert caps.supports_vision is True
        assert caps.supports_function_calling is True
        assert caps.supports_reasoning is True
        assert caps.supports_response_schema is True
        # Pricing and gateway-specific flags must not be copied blindly.
        assert caps.input_cost_per_token == 0.0
        assert caps.output_cost_per_token == 0.0
        assert caps.supports_video is False
        assert caps.supports_prompt_caching is False
        assert caps.supported_endpoints == ()

    def test_nested_vendor_alias_and_case_normalization(self):
        registry = self._registry(
            {
                "gemini/gemini-2.5-pro": ModelCapabilities(
                    max_input_tokens=1_048_576,
                    supports_vision=True,
                    supports_video=True,
                ),
                "zhipuai/glm-5.3": ModelCapabilities(
                    max_input_tokens=128_000,
                    supports_vision=True,
                ),
            }
        )

        gemini_caps = registry.get_capabilities("litellm_proxy/google/gemini-2.5-pro")
        assert gemini_caps is not None
        assert gemini_caps.supports_vision is True
        assert gemini_caps.max_input_tokens == 1_048_576
        assert gemini_caps.supports_video is False

        zhipu_caps = registry.get_capabilities("dashscope/ZHIPU/GLM-5.3")
        assert zhipu_caps is not None
        assert zhipu_caps.supports_vision is True
        assert zhipu_caps.max_input_tokens == 128_000

    def test_single_segment_relay_matches_canonical_leaf_slug_case_insensitively(self):
        registry = self._registry(
            {
                "openai/gpt-4.1": ModelCapabilities(
                    max_input_tokens=1_047_576,
                    supports_vision=True,
                    supports_function_calling=True,
                    input_cost_per_token=2e-6,
                ),
                "chatgpt/gpt-4.1": ModelCapabilities(
                    max_input_tokens=1_047_576,
                    supports_vision=True,
                ),
                "dashscope/qwen3.7-max": ModelCapabilities(
                    max_input_tokens=128_000,
                    supports_vision=True,
                ),
            }
        )

        # Both openai/gpt-4.1 and chatgpt/gpt-4.1 belong to the same canonical group.
        relay_caps = registry.get_capabilities("my_relay/GPT-4.1")
        assert relay_caps is not None
        assert relay_caps.supports_vision is True
        assert relay_caps.max_input_tokens == 1_047_576
        assert relay_caps.input_cost_per_token == 0.0

        plan_caps = registry.get_capabilities("bailian_plan/qwen3.7-max")
        assert plan_caps is not None
        assert plan_caps.supports_vision is True
        assert plan_caps.max_input_tokens == 128_000

    def test_discovered_stub_defers_to_inherited_capabilities(self):
        registry = self._registry(
            {
                "my_relay/gpt-4.1": ModelCapabilities(mode="chat"),
                "openai/gpt-4.1": ModelCapabilities(
                    max_input_tokens=1_047_576,
                    supports_vision=True,
                ),
            }
        )

        assert registry.supports_vision("my_relay/gpt-4.1") is True
        assert registry.get_context_window("my_relay/gpt-4.1") == 1_047_576

    def test_explicit_non_stub_relay_entry_is_not_overridden(self):
        registry = self._registry(
            {
                "my_relay/gpt-4.1": ModelCapabilities(
                    max_input_tokens=64_000,
                    supports_vision=False,
                ),
                "openai/gpt-4.1": ModelCapabilities(
                    max_input_tokens=1_047_576,
                    supports_vision=True,
                ),
            }
        )

        caps = registry.get_capabilities("my_relay/gpt-4.1")
        assert caps is not None
        assert caps.max_input_tokens == 64_000
        assert caps.supports_vision is False

    def test_ambiguous_leaf_slug_across_distinct_vendors_is_not_guessed(self):
        registry = self._registry(
            {
                "openai/shared-name": ModelCapabilities(
                    max_input_tokens=128_000, supports_vision=True
                ),
                "anthropic/shared-name": ModelCapabilities(
                    max_input_tokens=200_000, supports_vision=False
                ),
            }
        )

        assert registry.get_capabilities("my_relay/shared-name") is None

    def test_stub_does_not_falsely_disable_function_calling(self):
        registry = self._registry({"custom/unverified": ModelCapabilities(mode="chat")})

        assert registry.supports_function_calling("custom/unverified") is True


@pytest.mark.parametrize(
    "entry, expected",
    [
        (
            {"mode": "image_generation", "supported_endpoints": ["/v1/images/edits"]},
            True,
        ),
        ({"mode": "image_edit"}, True),
        ({"mode": "image_generation", "supports_vision": True}, None),
        ({"mode": "chat"}, None),
    ],
)
def test_image_edit_capability(entry: dict, expected: bool | None) -> None:
    from suzent.core.model_registry import _parse_model_entry

    caps = _parse_model_entry(entry)
    assert caps.supports_image_edit is expected
    assert caps.supported_endpoints == tuple(entry.get("supported_endpoints", []))


async def test_sync_image_endpoints_video_input_and_bare_provider_ids(
    tmp_path, monkeypatch
) -> None:
    from unittest.mock import AsyncMock, MagicMock
    from suzent.core import model_registry as module

    raw = {
        "gpt-image-test": {
            "litellm_provider": "openai",
            "mode": "image_generation",
            "supported_endpoints": ["/v1/images/generations", "/v1/images/edits"],
        },
        "openai/edit-test": {
            "mode": "image_edit",
            "supported_endpoints": ["/v1/images/edits"],
        },
        "gemini/video-test": {
            "mode": "chat",
            "supports_video_input": True,
        },
        "gemini/text-test": {
            "mode": "chat",
            "supports_video_input": False,
        },
        "claude-sonnet-5-5": {
            "litellm_provider": "anthropic",
            "mode": "chat",
            "max_input_tokens": 1000000,
            "supports_function_calling": True,
        },
    }
    response = MagicMock()
    response.json.return_value = raw
    client = AsyncMock()
    client.get.return_value = response
    monkeypatch.setattr(module, "_CAPABILITIES_DIR", tmp_path / "shipped")
    monkeypatch.setattr(module, "_local_capabilities_dir", lambda: tmp_path / "local")
    monkeypatch.setattr(module, "_writes_to_repo", lambda: False)
    with patch("httpx.AsyncClient") as factory:
        factory.return_value.__aenter__.return_value = client
        await module.sync_from_litellm()
    saved = json.loads((tmp_path / "local/openai.json").read_text())["models"]
    assert (
        saved["openai/gpt-image-test"]["supported_endpoints"]
        == raw["gpt-image-test"]["supported_endpoints"]
    )
    assert saved["openai/edit-test"]["mode"] == "image_edit"
    gemini = json.loads((tmp_path / "local/gemini.json").read_text())["models"]
    assert gemini["gemini/video-test"]["supports_video"] is True
    assert gemini["gemini/text-test"]["supports_video"] is False
    anthropic = json.loads((tmp_path / "local/anthropic.json").read_text())["models"]
    assert anthropic["anthropic/claude-sonnet-5-5"]["max_input_tokens"] == 1000000
