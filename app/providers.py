from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx

from .config import Settings
from .retrieval import extractive_summary, split_sentences

SYSTEM_PROMPT = (
    "أنت Safa AI، مساعد ذكاء اصطناعي عربي أولًا. أجب بوضوح وإيجاز، "
    "واستخدم لغة المستخدم. إذا قُدّم سياق من مستندات أو بحث ويب أو ذاكرة شخصية، "
    "اعتمد عليه واذكر مصدره، ولا تخترع معلومات غير موجودة فيه."
)


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ProviderProfile:
    id: str
    label: str
    kind: str  # demo | openai-compatible | ollama
    base_url: str = ""
    api_key: str = ""
    models: tuple[str, ...] = ()

    @property
    def configured(self) -> bool:
        if self.kind == "demo":
            return True
        if self.kind == "ollama":
            return bool(self.base_url and self.models)
        return bool(self.base_url and self.models)


def provider_profiles(settings: Settings) -> list[ProviderProfile]:
    profiles = [
        ProviderProfile(
            id="demo",
            label="Demo محلي (بدون مفتاح)",
            kind="demo",
            models=("safa-demo",),
        ),
        ProviderProfile(
            id="openai-compatible",
            label="OpenAI-compatible API",
            kind="openai-compatible",
            base_url=settings.openai_compatible_base_url,
            api_key=settings.openai_compatible_api_key,
            models=tuple(settings.openai_models),
        ),
        ProviderProfile(
            id="ollama",
            label="Ollama (محلي)",
            kind="ollama",
            base_url=settings.ollama_base_url,
            models=tuple(settings.ollama_model_list),
        ),
    ]
    if settings.provider_profiles_json.strip():
        try:
            raw_profiles = json.loads(settings.provider_profiles_json)
        except json.JSONDecodeError:
            raw_profiles = []
        if isinstance(raw_profiles, list):
            for raw in raw_profiles:
                if not isinstance(raw, dict):
                    continue
                profile_id = str(raw.get("id", "")).strip()
                base_url = str(raw.get("base_url", "")).strip().rstrip("/")
                models = tuple(
                    str(model).strip()
                    for model in raw.get("models", [])
                    if str(model).strip()
                )
                if not profile_id or profile_id in {p.id for p in profiles}:
                    continue
                api_key_env = str(raw.get("api_key_env", "")).strip()
                profiles.append(
                    ProviderProfile(
                        id=profile_id,
                        label=str(raw.get("label") or profile_id),
                        kind="openai-compatible",
                        base_url=base_url,
                        api_key=os.getenv(api_key_env, "") if api_key_env else "",
                        models=models,
                    )
                )
    return profiles


def get_profile(settings: Settings, provider_id: str) -> ProviderProfile:
    for profile in provider_profiles(settings):
        if profile.id == provider_id:
            return profile
    raise ProviderError(f"Unknown provider: {provider_id}")


def provider_catalog(settings: Settings) -> list[dict[str, Any]]:
    return [
        {
            "id": profile.id,
            "label": profile.label,
            "kind": profile.kind,
            "configured": profile.configured,
            "model": profile.models[0] if profile.models else None,
            "models": list(profile.models),
            "streaming": True,
        }
        for profile in provider_profiles(settings)
    ]


def resolve_model(profile: ProviderProfile, requested: str | None) -> str:
    if requested:
        if profile.models and requested not in profile.models:
            raise ProviderError(
                f"النموذج «{requested}» غير متاح لهذا المزود. "
                f"المتاح: {', '.join(profile.models)}"
            )
        return requested
    if not profile.models:
        raise ProviderError(f"المزود «{profile.label}» غير مهيأ بنموذج.")
    return profile.models[0]


# ---------------------------------------------------------------------------
# Demo provider: deterministic, offline, honest about its limits.
# ---------------------------------------------------------------------------

def _demo_reply(
    message: str,
    citations: list[dict[str, Any]],
    memories: list[dict[str, Any]],
    web_sources: list[dict[str, str]],
    history: list[dict[str, Any]],
) -> str:
    text = message.strip()
    lowered = text.lower()

    if web_sources:
        lines = ["وجدت هذه النتائج من بحث الويب:", ""]
        for index, source in enumerate(web_sources, start=1):
            lines.append(f"{index}. {source['title']}\n{source['snippet']}\n{source['url']}")
        lines.append(
            "\nهذا تجميع لنتائج البحث في وضع Demo؛ اربط نموذجًا حقيقيًا لتحليلها وصياغتها."
        )
        return "\n".join(lines)

    if citations:
        if any(word in lowered for word in ("لخّص", "لخص", "تلخيص", "summarize", "summary")):
            combined = "\n\n".join(c["excerpt"] for c in citations)
            return (
                "ملخص استخراجي من أقرب مقتطفات مستنداتك:\n\n"
                + extractive_summary(combined, max_sentences=5)
                + "\n\nالمصادر: "
                + "، ".join(sorted({c["filename"] for c in citations}))
            )
        lines = ["بناءً على مستنداتك، هذه أقرب الإجابات الموثقة لسؤالك:", ""]
        for index, citation in enumerate(citations, start=1):
            excerpt = " ".join(citation["excerpt"].split())[:420]
            lines.append(f"{index}. من «{citation['filename']}»: {excerpt}")
        lines.extend(
            [
                "",
                "وضع Demo يسترجع ويعرض المقتطفات محليًا دون نموذج خارجي؛ "
                "اربط مزودًا حقيقيًا لتحليل أعمق.",
            ]
        )
        return "\n".join(lines)

    if any(word in lowered for word in ("ما اسمي", "شو اسمي", "what is my name")):
        for memory in memories:
            if memory["key"] == "الاسم":
                return f"اسمك المحفوظ في ذاكرتك المحلية هو: {memory['value']}."
        return "لا أعرف اسمك بعد. قل لي «اسمي ...» وسأحفظه في ذاكرتك المحلية."

    if any(word in lowered for word in ("ماذا تتذكر عني", "شو بتتذكر عني", "ذاكرتك عني")):
        if not memories:
            return "لا توجد حقائق محفوظة عنك بعد. يمكنك إضافتها من لوحة الذاكرة."
        return "الحقائق المحفوظة محليًا عنك:\n" + "\n".join(
            f"- {memory['key']}: {memory['value']}" for memory in memories
        )

    if re.search(r"(^|\s)(مرحبا|أهلا|اهلا|سلام|hello|hi)(\s|!|،|$)", lowered):
        name = next((m["value"] for m in memories if m["key"] == "الاسم"), "")
        greeting = f"أهلًا {name}" if name else "أهلًا بك"
        return (
            f"{greeting} في Safa AI. أستطيع في وضع Demo حفظ المحادثات والذاكرة، "
            "والبحث في مستنداتك وتلخيصها ومقارنتها، وتشغيل أدوات آمنة. "
            "للمحادثة الذكية الكاملة اربط نموذجًا من الإعدادات."
        )

    if "ذكاء اصطناعي" in lowered or "artificial intelligence" in lowered:
        return (
            "الذكاء الاصطناعي هو بناء أنظمة تتعلم الأنماط من البيانات لتؤدي مهام مثل "
            "فهم اللغة، والبحث، والتلخيص، واتخاذ قرارات مساعدة. النماذج اللغوية الكبيرة "
            "تتنبأ بالنص التالي بناءً على سياق ضخم تعلمته أثناء التدريب، لذلك قد تبدو "
            "ذكية لكنها تحتاج دائمًا إلى التحقق من المصادر.\n\n"
            "أنا الآن في وضع Demo المحلي، فهذه إجابة تعليمية ثابتة وليست توليدًا من نموذج."
        )

    if any(word in lowered for word in ("اكتب كود", "write code", "برمج")):
        return (
            "جرّب لوحة «الكود الآمن» في الواجهة لتشغيل جزء محدود وآمن من Python، مثل:\n\n"
            "```python\nnumbers = [3, 1, 4, 1, 5]\nprint(sorted(numbers))\nprint(sum(numbers))\n```\n\n"
            "ولكتابة كود كامل وتحليله، اربط نموذجًا حقيقيًا عبر OpenAI-compatible أو Ollama."
        )

    previous = [m["content"] for m in history if m.get("role") == "user"]
    context_note = ""
    if previous:
        context_note = f"\n\nآخر موضوع تحدثنا عنه: «{previous[-1][:120]}»."

    return (
        "أنا في وضع Demo المحلي، لذلك لا أملك فهمًا لغويًا كاملًا مثل النماذج الكبيرة. "
        "لكن أستطيع مساعدتك الآن في: البحث والتلخيص والمقارنة داخل مستنداتك، "
        "حفظ حقائق عنك، الحساب، الوقت، وتشغيل كود آمن محدود."
        f"{context_note}\n\nرسالتك كانت: «{text}»\n"
        "اربط مزودًا حقيقيًا من متغيرات البيئة للحصول على إجابات مولّدة كاملة."
    )


def _build_messages(
    *,
    history: list[dict[str, Any]],
    message: str,
    citations: list[dict[str, Any]],
    memories: list[dict[str, Any]],
    web_sources: list[dict[str, str]],
    summary: str,
) -> list[dict[str, str]]:
    context_parts = []
    if summary:
        context_parts.append(f"ملخص المحادثة السابق: {summary}")
    if memories:
        context_parts.append(
            "حقائق محفوظة عن المستخدم:\n"
            + "\n".join(f"- {m['key']}: {m['value']}" for m in memories)
        )
    if citations:
        context_parts.append(
            "سياق من مستندات المستخدم:\n"
            + "\n\n".join(
                f"[{i}] {c['filename']}: {c['excerpt']}"
                for i, c in enumerate(citations, start=1)
            )
        )
    if web_sources:
        context_parts.append(
            "نتائج بحث ويب حديثة:\n"
            + "\n\n".join(
                f"[{i}] {s['title']} ({s['url']}): {s['snippet']}"
                for i, s in enumerate(web_sources, start=1)
            )
        )
    system = SYSTEM_PROMPT
    if context_parts:
        system += "\n\n" + "\n\n".join(context_parts)
    messages = [{"role": "system", "content": system}]
    messages.extend(
        {"role": m["role"], "content": m["content"]}
        for m in history[-16:]
        if m["role"] in {"user", "assistant"}
    )
    messages.append({"role": "user", "content": message})
    return messages


async def generate_reply(
    *,
    settings: Settings,
    provider: str,
    model: str | None,
    history: list[dict[str, Any]],
    message: str,
    citations: list[dict[str, Any]],
    memories: list[dict[str, Any]] | None = None,
    web_sources: list[dict[str, str]] | None = None,
    summary: str = "",
) -> tuple[str, str]:
    profile = get_profile(settings, provider)
    selected_model = resolve_model(profile, model)
    memories = memories or []
    web_sources = web_sources or []
    if profile.kind == "demo":
        return (
            _demo_reply(message, citations, memories, web_sources, history),
            selected_model,
        )
    if not profile.configured:
        raise ProviderError(f"المزود «{profile.label}» غير مهيأ على هذا الخادم.")

    messages = _build_messages(
        history=history,
        message=message,
        citations=citations,
        memories=memories,
        web_sources=web_sources,
        summary=summary,
    )
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            if profile.kind == "openai-compatible":
                headers = {"Content-Type": "application/json"}
                if profile.api_key:
                    headers["Authorization"] = f"Bearer {profile.api_key}"
                response = await client.post(
                    f"{profile.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": selected_model,
                        "messages": messages,
                        "temperature": 0.4,
                    },
                )
                response.raise_for_status()
                return response.json()["choices"][0]["message"]["content"], selected_model

            response = await client.post(
                f"{profile.base_url}/api/chat",
                json={"model": selected_model, "messages": messages, "stream": False},
            )
            response.raise_for_status()
            return response.json()["message"]["content"], selected_model
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError(f"تعذّر الوصول إلى المزود «{profile.label}»: {exc}") from exc


async def stream_reply(
    *,
    settings: Settings,
    provider: str,
    model: str | None,
    history: list[dict[str, Any]],
    message: str,
    citations: list[dict[str, Any]],
    memories: list[dict[str, Any]] | None = None,
    web_sources: list[dict[str, str]] | None = None,
    summary: str = "",
) -> AsyncIterator[tuple[str, str]]:
    """Yield (token, selected_model) chunks as they arrive."""
    profile = get_profile(settings, provider)
    selected_model = resolve_model(profile, model)
    memories = memories or []
    web_sources = web_sources or []

    if profile.kind == "demo":
        reply = _demo_reply(message, citations, memories, web_sources, history)
        # Stream by word groups so the UI experience matches real providers.
        for chunk in re.findall(r"\S+\s*|\n", reply):
            yield chunk, selected_model
            await asyncio.sleep(0)
        return

    if not profile.configured:
        raise ProviderError(f"المزود «{profile.label}» غير مهيأ على هذا الخادم.")

    messages = _build_messages(
        history=history,
        message=message,
        citations=citations,
        memories=memories,
        web_sources=web_sources,
        summary=summary,
    )
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            if profile.kind == "openai-compatible":
                headers = {"Content-Type": "application/json"}
                if profile.api_key:
                    headers["Authorization"] = f"Bearer {profile.api_key}"
                async with client.stream(
                    "POST",
                    f"{profile.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": selected_model,
                        "messages": messages,
                        "temperature": 0.4,
                        "stream": True,
                    },
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            data = json.loads(payload)
                            token = data["choices"][0]["delta"].get("content") or ""
                        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                            continue
                        if token:
                            yield token, selected_model
                return

            async with client.stream(
                "POST",
                f"{profile.base_url}/api/chat",
                json={"model": selected_model, "messages": messages, "stream": True},
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                        token = data.get("message", {}).get("content") or ""
                    except json.JSONDecodeError:
                        continue
                    if token:
                        yield token, selected_model
                    if data.get("done"):
                        break
    except ProviderError:
        raise
    except Exception as exc:
        raise ProviderError(f"تعذّر الوصول إلى المزود «{profile.label}»: {exc}") from exc
