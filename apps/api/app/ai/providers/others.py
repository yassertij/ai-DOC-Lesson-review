"""Anthropic, Google Gemini and Ollama adapters."""
from app.ai.providers.base import (Adapter, Capabilities, EmbeddingResult, GenerationOptions,
                                   GenerationResult, Message)
from app.core.config import settings


class Anthropic(Adapter):
    name = "anthropic"
    capabilities = Capabilities(vision=True, max_context=200000)  # no embeddings API
    url = "https://api.anthropic.com/v1"

    def _h(self) -> dict:
        return {"x-api-key": self.key or "", "anthropic-version": "2023-06-01"}

    async def generate(self, messages: list[Message], model: str,
                       options: GenerationOptions) -> GenerationResult:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        body = {"model": model, "max_tokens": options.max_tokens, "temperature": options.temperature,
                "messages": [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]}
        if system:
            body["system"] = system
        d = await self.request("POST", f"{self.url}/messages", json=body, headers=self._h())
        text = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
        u = d.get("usage") or {}
        return GenerationResult(text, u.get("input_tokens", 0), u.get("output_tokens", 0))

    async def models(self) -> list[str]:
        d = await self.request("GET", f"{self.url}/models", headers=self._h())
        return sorted(m["id"] for m in d.get("data", []))


class Google(Adapter):
    name = "google"
    capabilities = Capabilities(embeddings=True, vision=True, json_mode=True, max_context=1000000)
    url = "https://generativelanguage.googleapis.com/v1beta"

    def _h(self) -> dict:
        return {"x-goog-api-key": self.key or ""}  # header, never the ?key= query string

    async def generate(self, messages: list[Message], model: str,
                       options: GenerationOptions) -> GenerationResult:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        body = {"contents": [{"role": "model" if m.role == "assistant" else "user",
                              "parts": [{"text": m.content}]} for m in messages if m.role != "system"],
                "generationConfig": {"maxOutputTokens": options.max_tokens,
                                     "temperature": options.temperature}}
        if options.json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        d = await self.request("POST", f"{self.url}/models/{model}:generateContent", json=body,
                               headers=self._h())
        parts = (d.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        u = d.get("usageMetadata") or {}
        return GenerationResult("".join(p.get("text", "") for p in parts),
                                u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0))

    async def embed(self, texts: list[str], model: str) -> EmbeddingResult:
        body = {"requests": [{"model": f"models/{model}", "content": {"parts": [{"text": t}]}}
                             for t in texts]}
        d = await self.request("POST", f"{self.url}/models/{model}:batchEmbedContents", json=body,
                               headers=self._h())
        return EmbeddingResult([e["values"] for e in d["embeddings"]])

    async def models(self) -> list[str]:
        d = await self.request("GET", f"{self.url}/models", headers=self._h())
        return sorted(m["name"].removeprefix("models/") for m in d.get("models", []))


class Ollama(Adapter):
    """Local models. The URL is server configuration, never user input (no SSRF)."""
    name = "ollama"
    needs_key = False
    capabilities = Capabilities(embeddings=True, json_mode=True)

    @property
    def url(self) -> str:
        return settings.ollama_url.rstrip("/")

    async def generate(self, messages: list[Message], model: str,
                       options: GenerationOptions) -> GenerationResult:
        body = {"model": model, "stream": False,
                "messages": [{"role": m.role, "content": m.content} for m in messages],
                "options": {"num_predict": options.max_tokens, "temperature": options.temperature}}
        if options.json_mode:
            body["format"] = "json"
        d = await self.request("POST", f"{self.url}/api/chat", json=body)
        return GenerationResult(d.get("message", {}).get("content", ""),
                                d.get("prompt_eval_count", 0), d.get("eval_count", 0))

    async def embed(self, texts: list[str], model: str) -> EmbeddingResult:
        d = await self.request("POST", f"{self.url}/api/embed", json={"model": model, "input": texts})
        return EmbeddingResult(d["embeddings"], d.get("prompt_eval_count", 0))

    async def models(self) -> list[str]:
        d = await self.request("GET", f"{self.url}/api/tags")
        return sorted(m["name"] for m in d.get("models", []))
