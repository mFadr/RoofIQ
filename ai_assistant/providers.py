"""LLM providers (configured via environment variables). Kept separate from the analytics."""
import logging
import os

from django.conf import settings

log = logging.getLogger("roofiq.ai")


class ProviderError(Exception):
    pass


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model):
        import anthropic

        self.anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=2, timeout=90)
        self.model = model

    def complete(self, system, messages):
        a = self.anthropic
        try:
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=messages,
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except a.RateLimitError as exc:
            raise ProviderError("Překročen limit požadavků AI služby, zkuste to za chvíli.") from exc
        except a.AuthenticationError as exc:
            raise ProviderError("Neplatný API klíč AI služby.") from exc
        except a.APIStatusError as exc:
            raise ProviderError(f"AI služba vrátila chybu {exc.status_code}.") from exc
        except a.APIConnectionError as exc:
            raise ProviderError("AI služba není dostupná.") from exc
        if resp.stop_reason == "refusal":
            raise ProviderError("AI služba odmítla odpovědět na tento dotaz.")
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        if not text:
            raise ProviderError("AI služba nevrátila žádný text.")
        return text


class OpenAIProvider:
    name = "openai"

    def __init__(self, model):
        import openai

        self.openai = openai
        self.client = openai.OpenAI(max_retries=2, timeout=90)
        self.model = model

    def complete(self, system, messages):
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system}] + messages,
            )
        except self.openai.OpenAIError as exc:
            raise ProviderError("AI služba není dostupná nebo vrátila chybu.") from exc
        return (resp.choices[0].message.content or "").strip()


def get_provider():
    """Return a configured provider or None (then rule-based answers are used)."""
    name = settings.AI_PROVIDER
    try:
        if name == "anthropic" and (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
            return AnthropicProvider(settings.AI_MODEL)
        if name == "openai" and os.environ.get("OPENAI_API_KEY"):
            return OpenAIProvider(settings.AI_MODEL)
    except ImportError:
        log.warning("AI provider %s requested but its SDK is not installed", name)
    return None
