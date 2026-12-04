"""OpenAI, Mistral and Groq share the OpenAI chat/embeddings/models API shape."""
from app.ai.providers.base import (Adapter, Capabilities, EmbeddingResult, GenerationOptions,
                                   GenerationResult, Message)


class OpenAICompatible(Adapter):
    base_url: str

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"}

    async def generate(self, messages: list[Message], model: str,
                       options: GenerationOptions) -> GenerationResult:
        body = {"model": model, "messages": [{"role": m.role, "content": m.content} for m in messages],
                "max_tokens": options.max_tokens, "temperature": options.temperature}
        if options.json_mode and self.capabilities.json_mode:
            body["response_format"] = {"type": "json_object"}
        d = await self.request("POST", f"{self.base_url}/chat/completions", json=body, headers=self._h())
        u = d.get("usage") or {}
        return GenerationResult(d["choices"][0]["message"]["content"] or "",
                                u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

    async def embed(self, texts: list[str], model: str) -> EmbeddingResult:
        if not self.capabilities.embeddings:
            return await super().embed(texts, model)
        d = await self.request("POST", f"{self.base_url}/embeddings",
                               json={"model": model, "input": texts}, headers=self._h())
        rows = sorted(d["data"], key=lambda x: x["index"])
        return EmbeddingResult([r["embedding"] for r in rows], (d.get("usage") or {}).get("prompt_tokens", 0))

    async def models(self) -> list[str]:
        d = await self.request("GET", f"{self.base_url}/models", headers=self._h())
        return sorted(m["id"] for m in d.get("data", []))


class OpenAI(OpenAICompatible):
    name = "openai"
    base_url = "https://api.openai.com/v1"
    capabilities = Capabilities(embeddings=True, vision=True, json_mode=True, max_context=128000)


class Mistral(OpenAICompatible):
    name = "mistral"
    base_url = "https://api.mistral.ai/v1"
    capabilities = Capabilities(embeddings=True, json_mode=True, max_context=128000)


class Groq(OpenAICompatible):
    name = "groq"
    base_url = "https://api.groq.com/openai/v1"
    capabilities = Capabilities(json_mode=True, max_context=128000)  # no embeddings endpoint
