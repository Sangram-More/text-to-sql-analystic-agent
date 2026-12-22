"""Builds the configured LLM provider. Switch models with LLM_PROVIDER and LLM_MODEL in .env."""
from __future__ import annotations

from t2s.config import Settings, get_settings
from t2s.llm.base import LLMError, LLMProvider

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-5",
    "gemini": "gemini-2.5-pro",
    "ollama": "qwen2.5-coder:7b",
    "litellm": "anthropic/claude-opus-5-5",
}

PROVIDERS = tuple(DEFAULT_MODELS)

_cache: dict[tuple[str, str], LLMProvider] = {}


def get_provider(provider: str | None = None, model: str | None = None, settings: Settings | None = None) -> LLMProvider:
    s = settings or get_settings()
    provider = (provider or s.llm_provider).lower()
    if provider not in PROVIDERS:
        raise LLMError(f"Unknown LLM provider '{provider}'. Choose one of: {', '.join(PROVIDERS)}")
    if model is None:
        model = s.llm_model if provider == s.llm_provider.lower() else DEFAULT_MODELS[provider]
    key = (provider, model)
    if key in _cache:
        return _cache[key]

    from t2s.llm import providers as p

    if provider == "anthropic":
        inst: LLMProvider = p.AnthropicProvider(model, s.llm_max_tokens, effort=s.llm_effort, fallbacks=s.anthropic_fallbacks)
    elif provider == "openai":
        inst = p.OpenAIProvider(model, s.llm_max_tokens, base_url=s.llm_base_url)
    elif provider == "ollama":
        inst = p.OllamaProvider(model, s.llm_max_tokens, base_url=s.llm_base_url, num_ctx=s.ollama_num_ctx)
    elif provider == "gemini":
        inst = p.GeminiProvider(model, s.llm_max_tokens)
    else:
        inst = p.LiteLLMProvider(model, s.llm_max_tokens)
    _cache[key] = inst
    return inst
