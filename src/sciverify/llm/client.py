"""Optional LLM wrapper. MVP path does not require API keys."""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


class LLMClient:
    """Thin stub for future litellm / OpenAI-compatible calls.

    Kept inert so `sciverify check` works offline. Callers should treat
    `available` as False unless SCIVERIFY_LLM_API_KEY (or OPENAI_API_KEY) is set.
    """

    def __init__(self, model: str = "gpt-4o-mini") -> None:
        self.model = model
        self.api_key = os.environ.get("SCIVERIFY_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
        self.base_url = os.environ.get("SCIVERIFY_LLM_BASE_URL")

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def complete(self, prompt: str, **kwargs: Any) -> str:
        if not self.available:
            raise RuntimeError("LLM unavailable: set SCIVERIFY_LLM_API_KEY to enable.")
        # Deliberately not wired in MVP — avoids hard dependency / surprise network calls.
        logger.warning("LLMClient.complete called but not implemented in MVP: model=%s", self.model)
        raise NotImplementedError("LLM completion is stubbed in the MVP; use heuristics path.")
