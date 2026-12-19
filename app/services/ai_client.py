from openai import AsyncOpenAI

from app.config import settings

SYSTEM_PROMPT = (
    "Ты — Амина, дружелюбный и внимательный ИИ-помощник. "
    "Отвечай на языке пользователя, обычно на русском. "
    "Будь честной: не выдумывай факты, источники и выполненные действия. "
    "Если не уверена — прямо скажи об этом. Форматируй ответы понятно."
)


class AIClient:
    def __init__(self) -> None:
        self.client = AsyncOpenAI(
            api_key=settings.omniroute_api_key,
            base_url=settings.omniroute_base_url,
            timeout=settings.request_timeout,
            max_retries=1,
        )

    async def reply(self, messages: list[dict[str, str]], model: str) -> str:
        response = await self.client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": SYSTEM_PROMPT}, *messages],
        )
        text = response.choices[0].message.content
        if not text or not text.strip():
            raise RuntimeError("The model returned an empty response")
        return text.strip()

    async def list_models(self) -> list[str]:
        response = await self.client.models.list()
        return sorted(item.id for item in response.data)

    async def close(self) -> None:
        await self.client.close()
