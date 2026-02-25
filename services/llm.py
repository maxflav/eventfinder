"""LLM client abstraction supporting multiple providers."""

import logging
from typing import Optional

from config import Config

logger = logging.getLogger(__name__)


class LLMClient:
    """Unified interface for LLM providers (Anthropic, OpenAI)."""

    def __init__(self):
        self.provider = Config.LLM_PROVIDER
        self._client = None
        self._init_client()

    def _init_client(self):
        """Initialize the appropriate LLM client."""
        if self.provider == "anthropic":
            if Config.ANTHROPIC_API_KEY:
                from anthropic import Anthropic
                self._client = Anthropic(api_key=Config.ANTHROPIC_API_KEY)
                self.model = Config.ANTHROPIC_MODEL
                logger.info(f"Using Anthropic with model {self.model}")
            else:
                logger.warning("Anthropic API key not configured")
        else:  # openai
            if Config.OPENAI_API_KEY:
                from openai import OpenAI
                self._client = OpenAI(api_key=Config.OPENAI_API_KEY)
                self.model = Config.OPENAI_MODEL
                logger.info(f"Using OpenAI with model {self.model}")
            else:
                logger.warning("OpenAI API key not configured")

    @property
    def is_configured(self) -> bool:
        """Check if the LLM client is properly configured."""
        return self._client is not None

    def complete(
        self,
        prompt: str,
        system: str = None,
        temperature: float = 0.1,
        max_tokens: int = 2000
    ) -> Optional[str]:
        """
        Generate a completion from the LLM.

        Args:
            prompt: The user prompt
            system: Optional system message
            temperature: Sampling temperature (0-1)
            max_tokens: Maximum tokens in response

        Returns:
            The completion text, or None on error
        """
        if not self._client:
            logger.error("LLM client not configured")
            return None

        try:
            if self.provider == "anthropic":
                return self._complete_anthropic(prompt, system, temperature, max_tokens)
            else:
                return self._complete_openai(prompt, system, temperature, max_tokens)
        except Exception as e:
            logger.error(f"LLM completion error: {e}")
            return None

    def _complete_anthropic(
        self,
        prompt: str,
        system: str,
        temperature: float,
        max_tokens: int
    ) -> str:
        """Complete using Anthropic Claude."""
        message = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system or "You are a helpful assistant.",
            messages=[
                {"role": "user", "content": prompt}
            ],
            temperature=temperature,
        )
        return message.content[0].text

    def _complete_openai(
        self,
        prompt: str,
        system: str,
        temperature: float,
        max_tokens: int
    ) -> str:
        """Complete using OpenAI."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content


# Global client instance
_llm_client: Optional[LLMClient] = None


def get_llm_client() -> LLMClient:
    """Get the global LLM client instance."""
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client
