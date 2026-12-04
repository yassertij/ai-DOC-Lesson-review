from app.ai.providers.base import Adapter
from app.ai.providers.openai_compat import Groq, Mistral, OpenAI
from app.ai.providers.others import Anthropic, Google, Ollama

REGISTRY: dict[str, type[Adapter]] = {
    a.name: a for a in (OpenAI, Anthropic, Google, Mistral, Groq, Ollama)}
