from __future__ import annotations

from typing import Any

import httpx

from .config import Settings

SYSTEM_PROMPT = (
    "أنت Safa AI، مساعد ذكاء اصطناعي عربي أولًا. أجب بوضوح وإيجاز، "
    "واستخدم لغة المستخدم. إذا قُدّم سياق من مستندات، اعتمد عليه واذكر أن الإجابة مستندة إليه، "
    "ولا تخترع معلومات غير موجودة فيه."
)


class ProviderError(RuntimeError):
    pass


def provider_catalog(settings: Settings) -> list[dict[str, Any]]:
    return [
        {
            "id": "demo",
            "label": "Demo (بدون مفتاح)",
            "configured": True,
            "model": "safa-demo",
        },
        {
            "id": "openai-compatible",
            "label": "OpenAI-compatible API",
            "configured": settings.openai_compatible_configured,
            "model": settings.openai_compatible_model or None,
        },
        {
            "id": "ollama",
            "label": "Ollama (محلي)",
            "configured": True,
            "model": settings.ollama_model,
        },
    ]


def _demo_reply(message: str, citations: list[dict[str, Any]]) -> str:
    if citations:
        lines = [
            "بناءً على المستندات المرفوعة، هذه أقرب المقتطفات لسؤالك:",
            "",
        ]
        for index, citation in enumerate(citations, start=1):
            excerpt = " ".join(citation["excerpt"].split())[:320]
            lines.append(f"{index}. من «{citation['filename']}»: {excerpt}")
        lines.extend(
            [
                "",
                "هذا رد وضع Demo المحلي: يسترجع المقتطفات ذات الصلة دون نموذج خارجي. "
                "اربط مزودًا حقيقيًا من متغيرات البيئة للحصول على صياغة وتحليل أعمق.",
            ]
        )
        return "\n".join(lines)

    return (
        "أهلًا بك في Safa AI. أنا الآن في وضع Demo المحلي، لذلك أستطيع حفظ المحادثات، "
        "والبحث في المستندات التي ترفعها، وتنفيذ أدوات آمنة مثل «احسب 12 * (3 + 4)» "
        "أو السؤال عن الوقت. لربط نموذج ذكاء اصطناعي حقيقي، عيّن متغيرات "
        "OPENAI_COMPATIBLE_* أو شغّل Ollama محليًا كما هو موضح في README.\n\n"
        f"رسالتك كانت: «{message.strip()}»"
    )


async def generate_reply(
    *,
    settings: Settings,
    provider: str,
    model: str | None,
    history: list[dict[str, Any]],
    message: str,
    citations: list[dict[str, Any]],
) -> str:
    if provider == "demo":
        return _demo_reply(message, citations)

    context = ""
    if citations:
        context = "\n\nسياق من مستندات المستخدم:\n" + "\n\n".join(
            f"[{i}] {c['filename']}: {c['excerpt']}" for i, c in enumerate(citations, start=1)
        )
    messages = [{"role": "system", "content": SYSTEM_PROMPT + context}]
    messages.extend(
        {"role": m["role"], "content": m["content"]}
        for m in history[-12:]
        if m["role"] in {"user", "assistant"}
    )
    messages.append({"role": "user", "content": message})

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            if provider == "openai-compatible":
                if not settings.openai_compatible_configured:
                    raise ProviderError(
                        "OpenAI-compatible provider is not configured. "
                        "Set OPENAI_COMPATIBLE_BASE_URL and OPENAI_COMPATIBLE_MODEL."
                    )
                headers = {"Content-Type": "application/json"}
                if settings.openai_compatible_api_key:
                    headers["Authorization"] = f"Bearer {settings.openai_compatible_api_key}"
                response = await client.post(
                    f"{settings.openai_compatible_base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model or settings.openai_compatible_model,
                        "messages": messages,
                        "temperature": 0.4,
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data["choices"][0]["message"]["content"]

            if provider == "ollama":
                response = await client.post(
                    f"{settings.ollama_base_url}/api/chat",
                    json={
                        "model": model or settings.ollama_model,
                        "messages": messages,
                        "stream": False,
                    },
                )
                response.raise_for_status()
                return response.json()["message"]["content"]
    except ProviderError:
        raise
    except Exception as exc:  # network, HTTP, or malformed provider response
        raise ProviderError(f"تعذّر الوصول إلى المزود «{provider}»: {exc}") from exc

    raise ProviderError(f"Unknown provider: {provider}")
