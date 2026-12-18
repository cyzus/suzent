from starlette.testclient import TestClient

from suzent.server import app
from suzent.routes import config_routes


client = TestClient(app)


def test_save_global_sandbox_config_persists_and_updates_runtime(monkeypatch):
    captured: dict = {}

    monkeypatch.setattr(
        config_routes,
        "_load_local_config_file",
        lambda: {"title": "SUZENT", "sandbox_volumes": ["C:/old:/mnt/old"]},
    )
    monkeypatch.setattr(
        config_routes,
        "_save_local_config_file",
        lambda cfg: captured.update(cfg),
    )

    response = client.post(
        "/config/sandbox-global",
        json={"sandbox_volumes": ["C:/data:/mnt/data", "C:/data:/mnt/data", " "]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["globalSandboxVolumes"] == ["C:/data:/mnt/data"]
    assert captured["sandbox_volumes"] == ["C:/data:/mnt/data"]
    assert config_routes.CONFIG.sandbox_volumes == ["C:/data:/mnt/data"]


def test_save_global_sandbox_config_rejects_invalid_payload():
    response = client.post(
        "/config/sandbox-global",
        json={"sandbox_volumes": "not-a-list"},
    )

    assert response.status_code == 400
    assert "sandbox_volumes" in response.json()["error"]


def test_save_resume_after_restart_persists_and_updates_runtime(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(config_routes, "_load_local_config_file", lambda: {})
    monkeypatch.setattr(
        config_routes, "_save_local_config_file", lambda cfg: captured.update(cfg)
    )
    monkeypatch.setattr(config_routes.CONFIG, "resume_after_restart", True)

    response = client.post("/config/resume-after-restart", json={"enabled": False})

    assert response.status_code == 200
    assert captured == {"resume_after_restart": False}
    assert config_routes.CONFIG.resume_after_restart is False


def test_save_resume_after_restart_rejects_non_boolean():
    response = client.post("/config/resume-after-restart", json={"enabled": "no"})

    assert response.status_code == 400


def test_save_vector_memory_persists_and_applies(monkeypatch):
    from suzent.memory import lifecycle

    captured: dict = {}
    applied: list[bool] = []
    monkeypatch.setattr(config_routes, "_load_local_config_file", lambda: {})
    monkeypatch.setattr(
        config_routes, "_save_local_config_file", lambda cfg: captured.update(cfg)
    )
    monkeypatch.setattr(config_routes.CONFIG, "vector_memory_enabled", False)
    monkeypatch.setattr(
        lifecycle,
        "apply_embedding_settings",
        lambda: applied.append(config_routes.CONFIG.vector_memory_enabled),
    )

    response = client.post("/config/vector-memory", json={"enabled": True})

    assert response.status_code == 200
    assert captured == {"vector_memory_enabled": True}
    assert config_routes.CONFIG.vector_memory_enabled is True
    assert applied == [True]


def test_save_vector_memory_rejects_non_boolean():
    response = client.post("/config/vector-memory", json={"enabled": "yes"})

    assert response.status_code == 400
