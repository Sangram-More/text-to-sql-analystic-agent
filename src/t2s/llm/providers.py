"""Adapters for each LLM provider. Each SDK is imported only when that provider is used."""
from __future__ import annotations

import time

from t2s.llm.base import LLMError, LLMProvider, LLMRefusal, LLMResponse, Message

# Models that accept adaptive thinking + effort and the server-side refusal fallback.
_ANTHROPIC_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
_ANTHROPIC_NO_THINKING_PREFIXES = ("claude-haiku-4", "claude-3", "claude-sonnet-4-5", "claude-opus-4-5")


class AnthropicProvider(LLMProvider):
    """Claude through the official Anthropic SDK.

    Credentials come from ANTHROPIC_API_KEY or an `ant auth login` sign-in.
    """

    name = "anthropic"

    def __init__(self, model: str, max_tokens: int = 16000, effort: str = "medium", fallbacks: str = "default", **kw):
        super().__init__(model, max_tokens, **kw)
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.effort = effort
        self.fallbacks = fallbacks

    def generate(self, system, messages: list[Message], max_tokens=None) -> LLMResponse:
        a = self._anthropic
        params: dict = dict(
            model=self.model,
            max_tokens=max_tokens or self.max_tokens,
            system=system,
            messages=messages,
        )
        if not self.model.startswith(_ANTHROPIC_NO_THINKING_PREFIXES):
            params["thinking"] = {"type": "adaptive"}
            params["output_config"] = {"effort": self.effort}
        use_fallback = bool(self.fallbacks) and self.model in _ANTHROPIC_FALLBACK_MODELS
        start = time.perf_counter()
        try:
            if use_fallback:
                resp = self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks=self.fallbacks, **params
                )
            else:
                resp = self.client.messages.create(**params)
        except (a.AuthenticationError, TypeError) as e:
            # TypeError: the SDK found no credentials at all.
            raise LLMError(
                "Anthropic sign-in missing or invalid. Run `ant auth login` or set ANTHROPIC_API_KEY."
            ) from e
        except a.RateLimitError as e:
            raise LLMError(f"Rate limited by Anthropic: {e}") from e
        except a.APIStatusError as e:
            raise LLMError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except a.APIConnectionError as e:
            raise LLMError(f"Could not reach the Anthropic API: {e}") from e
        latency = (time.perf_counter() - start) * 1000
        if resp.stop_reason == "refusal":
            raise LLMRefusal("The model declined this request.")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        u = resp.usage
        in_tok = (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) + (
            getattr(u, "cache_creation_input_tokens", 0) or 0
        )
        return LLMResponse(text, in_tok, u.output_tokens or 0, self.model, self.name, latency)


class OpenAIProvider(LLMProvider):
    """OpenAI, or any OpenAI-compatible server (vLLM, LM Studio, Together, ...) via LLM_BASE_URL.

    Credentials come from OPENAI_API_KEY.
    """

    name = "openai"

    def __init__(self, model: str, max_tokens: int = 16000, base_url: str | None = None, api_key: str | None = None, **kw):
        super().__init__(model, max_tokens, **kw)
        try:
            import openai
        except ImportError as e:  # pragma: no cover
            raise LLMError("The openai package is needed: pip install -e .[openai]") from e
        self._openai = openai
        self.client = openai.OpenAI(base_url=base_url, api_key=api_key) if (base_url or api_key) else openai.OpenAI()

    def generate(self, system, messages, max_tokens=None) -> LLMResponse:
        start = time.perf_counter()
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                max_completion_tokens=max_tokens or self.max_tokens,
            )
        except self._openai.OpenAIError as e:
            raise LLMError(f"{self.name} error: {e}") from e
        latency = (time.perf_counter() - start) * 1000
        choice = resp.choices[0]
        if getattr(choice.message, "refusal", None):
            raise LLMRefusal(choice.message.refusal)
        u = resp.usage
        return LLMResponse(
            choice.message.content or "",
            getattr(u, "prompt_tokens", 0) or 0,
            getattr(u, "completion_tokens", 0) or 0,
            self.model,
            self.name,
            latency,
        )


class OllamaProvider(LLMProvider):
    """Free local models through Ollama's native chat API (default http://localhost:11434).

    Uses the native API rather than the OpenAI-compatible one so we can set the
    context window: Ollama's small default would silently cut off the schema.
    """

    name = "ollama"

    def __init__(self, model: str, max_tokens: int = 16000, base_url: str | None = None,
                 num_ctx: int = 16384, temperature: float = 0.0, **kw):
        super().__init__(model, max_tokens, **kw)
        import httpx

        url = (base_url or "http://localhost:11434").rstrip("/")
        self.base_url = url[:-3] if url.endswith("/v1") else url
        self.num_ctx, self.temperature = num_ctx, temperature
        self._http = httpx.Client(timeout=httpx.Timeout(600.0, connect=5.0))

    def generate(self, system, messages, max_tokens=None) -> LLMResponse:
        import httpx

        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": False,
            "options": {
                "num_ctx": self.num_ctx,
                "temperature": self.temperature,
                "num_predict": min(max_tokens or self.max_tokens, 4096),
            },
        }
        start = time.perf_counter()
        try:
            r = self._http.post(f"{self.base_url}/api/chat", json=body)
        except httpx.HTTPError as e:
            raise LLMError(f"Could not reach Ollama at {self.base_url}. Is it running? ({e})") from e
        if r.status_code == 404:
            raise LLMError(f"Ollama has no model '{self.model}'. Run: ollama pull {self.model}")
        if r.status_code >= 400:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()
        latency = (time.perf_counter() - start) * 1000
        return LLMResponse(
            (data.get("message") or {}).get("content", ""),
            data.get("prompt_eval_count", 0) or 0,
            data.get("eval_count", 0) or 0,
            f"ollama/{self.model}",
            self.name,
            latency,
        )


class GeminiProvider(LLMProvider):
    """Google Gemini through the google-genai SDK. Credentials come from GEMINI_API_KEY or GOOGLE_API_KEY."""

    name = "gemini"

    def __init__(self, model: str, max_tokens: int = 16000, **kw):
        super().__init__(model, max_tokens, **kw)
        try:
            from google import genai
            from google.genai import types
        except ImportError as e:  # pragma: no cover
            raise LLMError("The google-genai package is needed: pip install -e .[gemini]") from e
        self._types = types
        self.client = genai.Client()

    def generate(self, system, messages, max_tokens=None) -> LLMResponse:
        t = self._types
        contents = [
            t.Content(role="model" if m["role"] == "assistant" else "user", parts=[t.Part(text=m["content"])])
            for m in messages
        ]
        start = time.perf_counter()
        try:
            resp = self.client.models.generate_content(
                model=self.model,
                contents=contents,
                config=t.GenerateContentConfig(system_instruction=system, max_output_tokens=max_tokens or self.max_tokens),
            )
        except Exception as e:
            raise LLMError(f"Gemini error: {e}") from e
        latency = (time.perf_counter() - start) * 1000
        um = resp.usage_metadata
        return LLMResponse(
            resp.text or "",
            getattr(um, "prompt_token_count", 0) or 0,
            (getattr(um, "candidates_token_count", 0) or 0) + (getattr(um, "thoughts_token_count", 0) or 0),
            self.model,
            self.name,
            latency,
        )


class LiteLLMProvider(LLMProvider):
    """One adapter for 100+ models via LiteLLM. Model names look like 'openai/gpt-5' or 'groq/llama-3.3-70b'."""

    name = "litellm"

    def __init__(self, model: str, max_tokens: int = 16000, **kw):
        super().__init__(model, max_tokens, **kw)
        try:
            import litellm
        except ImportError as e:  # pragma: no cover
            raise LLMError("The litellm package is needed: pip install -e .[litellm]") from e
        self._litellm = litellm

    def generate(self, system, messages, max_tokens=None) -> LLMResponse:
        start = time.perf_counter()
        try:
            resp = self._litellm.completion(
                model=self.model,
                messages=[{"role": "system", "content": system}, *messages],
                max_tokens=max_tokens or self.max_tokens,
            )
        except Exception as e:
            raise LLMError(f"LiteLLM error: {e}") from e
        latency = (time.perf_counter() - start) * 1000
        u = resp.usage
        return LLMResponse(
            resp.choices[0].message.content or "", u.prompt_tokens, u.completion_tokens, self.model, self.name, latency
        )
