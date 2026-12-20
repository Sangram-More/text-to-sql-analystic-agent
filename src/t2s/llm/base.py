"""The one interface the agent uses to talk to any language model.

To add a provider, subclass `LLMProvider`, implement `generate`, and register it
in `t2s.llm.factory`. The orchestrator never imports a provider SDK directly.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class LLMError(Exception):
    """The provider failed (network, auth, rate limit after retries, ...)."""


class LLMRefusal(LLMError):
    """The model declined to answer."""


@dataclass
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str
    provider: str
    latency_ms: float = 0.0


Message = dict  # {"role": "user" | "assistant", "content": str}


class LLMProvider(ABC):
    name: str = "base"

    def __init__(self, model: str, max_tokens: int = 16000, **options):
        self.model = model
        self.max_tokens = max_tokens
        self.options = options

    @abstractmethod
    def generate(self, system: str, messages: list[Message], max_tokens: int | None = None) -> LLMResponse:
        """Send a system prompt plus user/assistant turns; return the reply text and token usage."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(model={self.model!r})"
