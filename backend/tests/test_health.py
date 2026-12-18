from app.api.v1 import health


def test_health_ok_when_dependencies_up(client):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["checks"] == {"database": "ok", "redis": "ok"}
    assert res.headers["X-Request-ID"]


def test_health_degraded_when_redis_down(client, monkeypatch):
    monkeypatch.setattr(health, "_check_redis", lambda: "error")
    res = client.get("/api/v1/health")
    assert res.status_code == 503
    assert res.json()["status"] == "degraded"


def test_unknown_route_uses_error_shape(client):
    res = client.get("/api/v1/nope")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "not_found"


def test_request_id_is_echoed(client):
    res = client.get("/api/v1/health", headers={"X-Request-ID": "abc123"})
    assert res.headers["X-Request-ID"] == "abc123"


def test_blank_env_values_fall_back_to_defaults(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("SECRET_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    settings = Settings()
    assert settings.secret_key.get_secret_value() == "dev-only-insecure-secret-change-me-before-deploying"
    assert settings.groq_api_key is None
