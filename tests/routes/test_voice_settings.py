import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from suzent.core.role_router import RoleRouter
from suzent.routes import config_routes


@pytest.fixture
def router():
    value = RoleRouter()
    value.set_role("primary", ["openai/chat"])
    value.set_role("tts", ["openai/tts-1"])
    return value


async def test_voice_page_reads_and_updates_same_tts_role(router):
    with (
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch.object(router, "save_to_db") as persist,
        patch.object(
            config_routes, "_load_local_config_file", return_value={"other": True}
        ),
        patch.object(config_routes, "_save_local_config_file") as save,
        patch.object(config_routes.CONFIG, "voice_settings", {}),
    ):
        read = await config_routes.voice_settings(SimpleNamespace(method="GET"))
        assert json.loads(read.body)["tts_models"] == ["openai/tts-1"]
        payload = {
            "engine": "api",
            "voice": "Zephyr",
            "tts_models": ["gemini/gemini-2.5-flash-preview-tts"],
        }
        result = await config_routes.voice_settings(
            SimpleNamespace(method="POST", json=AsyncMock(return_value=payload))
        )
        assert result.status_code == 200
        assert router.get_model_id("tts") == payload["tts_models"][0]
        assert router.get_model_id("primary") == "openai/chat"
        assert config_routes.CONFIG.voice_settings["voice"] == "Zephyr"
        assert "tts_models" not in config_routes.CONFIG.voice_settings
        assert save.call_args.args[0]["other"] is True
        persist.assert_called_once()


async def test_legacy_settings_update_preserves_model_and_invalid_model_does_not_write(
    router,
):
    with (
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch.object(router, "save_to_db") as persist,
        patch.object(config_routes, "_load_local_config_file", return_value={}),
        patch.object(config_routes, "_save_local_config_file") as save,
        patch.object(config_routes.CONFIG, "voice_settings", {}),
    ):
        request = SimpleNamespace(
            method="POST", json=AsyncMock(return_value={"speed": 1.1})
        )
        assert (await config_routes.voice_settings(request)).status_code == 200
        assert router.get_model_id("tts") == "openai/tts-1"
        persist.assert_not_called()
        save.reset_mock()
        request.json = AsyncMock(return_value={"tts_models": ["invalid"]})
        assert (await config_routes.voice_settings(request)).status_code == 400
        save.assert_not_called()


async def test_voice_settings_returns_default_realtime_model_and_persists_style(router):
    with (
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch(
            "suzent.voice.realtime.resolve_default_realtime_model",
            return_value="gemini/gemini-3.8-live",
        ),
        patch("suzent.voice.realtime.list_realtime_options", return_value=[]),
        patch.object(config_routes, "_load_local_config_file", return_value={}),
        patch.object(config_routes, "_save_local_config_file"),
        patch.object(config_routes.CONFIG, "voice_settings", {}),
    ):
        read = await config_routes.voice_settings(SimpleNamespace(method="GET"))
        assert json.loads(read.body)["default_realtime_model"] == (
            "gemini/gemini-3.8-live"
        )
        post = await config_routes.voice_settings(
            SimpleNamespace(
                method="POST",
                json=AsyncMock(
                    return_value={
                        "realtime_model": "openai/gpt-realtime",
                        "realtime_voice": "  marin  ",
                        "realtime_instructions": "Warm and concise",
                        "realtime_speed": 1.15,
                    }
                ),
            )
        )
        assert post.status_code == 200
        body = json.loads(post.body)
        assert body["realtime_voice"] == "marin"
        assert body["realtime_instructions"] == "Warm and concise"
        assert body["realtime_speed"] == 1.15
        assert body["default_realtime_model"] == "gemini/gemini-3.8-live"


async def test_voice_preview_endpoint_for_tts_and_realtime(router):
    with (
        patch("suzent.core.role_router.get_role_router", return_value=router),
        patch.object(config_routes.CONFIG, "voice_settings", {}),
        patch(
            "suzent.voice.synthesis.synthesize_api_tts",
            new=AsyncMock(return_value=(b"mp3data", "mp3")),
        ) as tts_mock,
        patch(
            "suzent.voice.synthesis.synthesize_realtime_preview",
            new=AsyncMock(return_value=(b"RIFFwavdata", "audio/wav")),
        ) as rt_mock,
    ):
        tts_resp = await config_routes.voice_preview(
            SimpleNamespace(
                json=AsyncMock(
                    return_value={
                        "mode": "tts",
                        "locale": "zh-CN",
                        "voice": "nova",
                        "speed": 1.1,
                    }
                )
            )
        )
        assert tts_resp.status_code == 200
        assert tts_resp.media_type == "audio/mpeg"
        assert tts_resp.body == b"mp3data"
        assert tts_mock.await_args.kwargs["settings"].voice == "nova"

        rt_resp = await config_routes.voice_preview(
            SimpleNamespace(
                json=AsyncMock(
                    return_value={
                        "mode": "realtime",
                        "locale": "en",
                        "realtime_model": "gemini/gemini-3.8-live",
                        "realtime_voice": "Aoede",
                        "realtime_instructions": "Calm",
                    }
                )
            )
        )
        assert rt_resp.status_code == 200
        assert rt_resp.media_type == "audio/wav"
        assert rt_resp.body == b"RIFFwavdata"
        assert rt_mock.await_args.args[0].realtime_voice == "Aoede"
        assert rt_mock.await_args.args[0].realtime_instructions == "Calm"

        bad_resp = await config_routes.voice_preview(
            SimpleNamespace(json=AsyncMock(return_value={"mode": "unknown"}))
        )
        assert bad_resp.status_code == 400
