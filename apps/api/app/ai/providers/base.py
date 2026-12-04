"""Provider interface (spec §6.1). Adapters speak each provider's HTTP API directly through httpx."""
import asyncio
from dataclasses import dataclass, field
from typing import Literal

import httpx

Role = Literal["system", "user", "assistant"]


@dataclass
class Message:
    role: Role
    content: str


@dataclass
class Capabilities:
    chat: bool = True
    embeddings: bool = False
    vision: bool = False
    json_mode: bool = False
    max_context: int = 8192


@dataclass
class GenerationOptions:
    max_tokens: int = 1024
    temperature: float = 0.2
    json_mode: bool = False


@dataclass
class GenerationResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]
    input_tokens: int = 0


@dataclass
class ValidationResult:
    ok: bool
    models: list[str] = field(default_factory=list)
    error: str | None = None


class ProviderError(Exception):
    """code is safe to show; provider response bodies are never forwarded (they may echo keys)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


RETRIES = 3
BACKOFF = 0.5  # seconds, doubled per retry, capped at 4 s (spec §6.1)


class Adapter:
    name: str
    capabilities: Capabilities
    needs_key = True

    def __init__(self, api_key: str | None, client: httpx.AsyncClient):
        self.key = api_key
        self.http = client

    async def request(self, method: str, url: str, **kw) -> dict:
        for attempt in range(RETRIES):
            try:
                r = await self.http.request(method, url, **kw)
            except httpx.TimeoutException:
                code = "TIMEOUT"
            except httpx.HTTPError:
                raise ProviderError("UNREACHABLE")
            else:
                if r.status_code < 400:
                    return r.json()
                if r.status_code in (401, 403):
                    raise ProviderError("INVALID_KEY")
                if r.status_code == 404:
                    raise ProviderError("MODEL_NOT_FOUND")
                if r.status_code != 429 and r.status_code < 500:
                    raise ProviderError("BAD_REQUEST")
                code = "RATE_LIMITED" if r.status_code == 429 else "PROVIDER_ERROR"
            if attempt < RETRIES - 1:
                await asyncio.sleep(min(BACKOFF * 2 ** attempt, 4))
        raise ProviderError(code)

    async def generate(self, messages: list[Message], model: str,
                       options: GenerationOptions) -> GenerationResult:
        raise NotImplementedError

    async def embed(self, texts: list[str], model: str) -> EmbeddingResult:
        raise ProviderError("NOT_SUPPORTED")

    async def validate_key(self) -> ValidationResult:
        try:
            return ValidationResult(True, await self.models())
        except ProviderError as e:
            return ValidationResult(False, error=e.code)

    async def models(self) -> list[str]:
        raise NotImplementedError
