"""COPILOT_LLM_BASE_URL: the OpenAI-compatible backend seam.

Empty/unset → OpenRouter (unchanged default); set → any OpenAI-compatible
backend (e.g. scripts/claude_llm_shim.py for local dev on headless Claude).
"""

from copilot.llm import _get_client


def test_default_base_url_is_openrouter(monkeypatch):
    monkeypatch.delenv("COPILOT_LLM_BASE_URL", raising=False)
    client = _get_client()
    assert "openrouter.ai" in str(client.base_url)


def test_empty_env_falls_back_to_openrouter(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "")
    client = _get_client()
    assert "openrouter.ai" in str(client.base_url)


def test_env_overrides_base_url(monkeypatch):
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://host.docker.internal:8096/v1")
    client = _get_client()
    assert "host.docker.internal:8096" in str(client.base_url)


def test_missing_key_gets_placeholder_not_crash(monkeypatch):
    """Shim backends don't check auth; a real provider would 401 loudly."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("COPILOT_LLM_BASE_URL", "http://localhost:8096/v1")
    client = _get_client()
    assert client.api_key == "local-dev-unused"
