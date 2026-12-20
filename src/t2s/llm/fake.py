"""A scripted provider for tests and offline demos. Costs nothing, needs no key.

Give it a list of replies, or a function that maps the last user message to a reply.
"""
from __future__ import annotations

from typing import Callable

from t2s.llm.base import LLMProvider, LLMResponse


class FakeProvider(LLMProvider):
    name = "fake"

    def __init__(self, replies: list[str] | Callable[[str, list[dict]], str] | None = None, model: str = "fake-model", **kw):
        super().__init__(model, **kw)
        self.replies = replies if replies is not None else []
        self.calls: list[tuple[str, list[dict]]] = []

    def generate(self, system, messages, max_tokens=None) -> LLMResponse:
        self.calls.append((system, list(messages)))
        if callable(self.replies):
            text = self.replies(system, messages)
        elif self.replies:
            text = self.replies.pop(0)
        else:
            text = "SELECT 1"
        prompt_len = len(system) + sum(len(m["content"]) for m in messages)
        return LLMResponse(text, prompt_len // 4, len(text) // 4, self.model, self.name, 1.0)
