"""AI providers behind one small interface. Keys come from the server environment only and are never logged
or returned. Calls are server-side with a hard timeout."""

import base64
import json
from dataclasses import dataclass

import httpx

from app.core.config import Settings


class AIError(Exception):
    """A provider failed. `transient` errors (timeouts, 429, 5xx) are worth one retry; others are not."""

    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


@dataclass(frozen=True)
class AIResult:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class Provider:
    name = "base"

    def complete(self, system: str, user: str, *, timeout: float, max_output_tokens: int) -> AIResult:
        raise NotImplementedError

    def complete_vision(self, system: str, user: str, image: bytes, content_type: str, *, timeout: float, max_output_tokens: int) -> AIResult:
        raise AIError("This AI provider cannot read pictures.", transient=False)


class OpenAICompatible(Provider):
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._key = api_key
        self._model = model

    def complete(self, system: str, user: str, *, timeout: float, max_output_tokens: int) -> AIResult:
        return self._call([{"role": "system", "content": system}, {"role": "user", "content": user}], timeout, max_output_tokens)

    def complete_vision(self, system: str, user: str, image: bytes, content_type: str, *, timeout: float, max_output_tokens: int) -> AIResult:
        url = f"data:{content_type};base64,{base64.b64encode(image).decode()}"
        parts = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": url}}]
        return self._call([{"role": "system", "content": system}, {"role": "user", "content": parts}], timeout, max_output_tokens)

    def _call(self, messages: list, timeout: float, max_output_tokens: int) -> AIResult:
        body = {"model": self._model, "temperature": 0.4, "max_tokens": max_output_tokens, "response_format": {"type": "json_object"}, "messages": messages}
        try:
            with httpx.Client(timeout=timeout) as http:
                res = http.post(self._url, json=body, headers={"Authorization": f"Bearer {self._key}"})
        except httpx.TimeoutException:
            raise AIError("The AI provider timed out.", transient=True)
        except httpx.HTTPError:
            raise AIError("The AI provider could not be reached.", transient=True)
        if res.status_code == 429 or res.status_code >= 500:
            raise AIError(f"The AI provider is busy (status {res.status_code}).", transient=True)
        if res.status_code >= 400:
            raise AIError(f"The AI provider refused the request (status {res.status_code}).", transient=False)  # body not echoed: it may hold request text
        try:
            data = res.json()
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage") or {}
            return AIResult(text, int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0)), str(data.get("model") or self._model))
        except (KeyError, IndexError, TypeError, ValueError):
            raise AIError("The AI provider sent an unreadable reply.", transient=False)


class MockProvider(Provider):
    """Deterministic and offline. Builds a listing from the product name it is shown, so tests and local development
    exercise the whole pipeline without a key. `fail_times` makes the first N calls fail transiently."""

    name = "mock"

    def __init__(self, fail_times: int = 0, reply: str | None = None) -> None:
        self.fail_times = fail_times
        self.reply = reply
        self.calls = 0
        self.last_system = ""
        self.last_user = ""
        self.last_image: bytes | None = None

    def complete_vision(self, system: str, user: str, image: bytes, content_type: str, *, timeout: float, max_output_tokens: int) -> AIResult:
        self.calls += 1
        self.last_system, self.last_user, self.last_image = system, user, image
        if self.calls <= self.fail_times:
            raise AIError("mock transient failure", transient=True)
        text = self.reply if self.reply is not None else json.dumps({"description": "A clear product photo.", "alt_text": "Product photo"})
        return AIResult(text, len(user) // 4 + 800, len(text) // 4, "mock")

    def complete(self, system: str, user: str, *, timeout: float, max_output_tokens: int) -> AIResult:
        self.calls += 1
        self.last_system, self.last_user = system, user
        if self.calls <= self.fail_times:
            raise AIError("mock transient failure", transient=True)
        if self.reply is not None:
            return AIResult(self.reply, len(user) // 4, len(self.reply) // 4, "mock")
        name = "Product"
        for line in user.splitlines():
            if line.startswith("Name:"):
                name = line[5:].strip() or name
                break
        text = json.dumps({
            "title": f"{name} — Fresh and Ready to Order", "description": f"{name}. A clear, honest description written for your shoppers.",
            "seo_title": f"Buy {name} Online", "seo_description": f"Order {name} online with fast delivery.",
            "tags": ["new", name.lower()], "keywords": [name.lower(), f"buy {name.lower()}"],
        })
        return AIResult(text, len(user) // 4, len(text) // 4, "mock")


def build_provider(s: Settings) -> Provider | None:
    if s.ai_provider == "mock":
        return MockProvider()
    if s.ai_provider == "openai_compatible" and s.ai_api_key and s.ai_model:
        return OpenAICompatible(s.ai_base_url, s.ai_api_key, s.ai_model)
    return None
