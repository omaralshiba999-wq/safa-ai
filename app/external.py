from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class ExternalToolError(RuntimeError):
    pass


def tools_catalog(settings: Settings) -> dict[str, Any]:
    return {
        "web_search": {
            "configured": settings.web_search_configured,
            "provider": settings.web_search_provider or None,
            "note": (
                "جاهز"
                if settings.web_search_configured
                else "غير مهيأ: عيّن SAFA_WEB_SEARCH_PROVIDER وSAFA_WEB_SEARCH_API_KEY"
            ),
        },
        "image_generation": {
            "configured": settings.image_configured,
            "model": settings.image_model or None,
            "note": (
                "جاهز"
                if settings.image_configured
                else "غير مهيأ: عيّن SAFA_IMAGE_BASE_URL وSAFA_IMAGE_MODEL ومفتاح المزود"
            ),
        },
        "code_sandbox": {
            "configured": True,
            "note": "محاكاة Python آمنة محدودة عبر AST، دون ملفات أو شبكة أو imports",
        },
        "voice": {
            "configured": True,
            "note": "صوت إلى نص ونص إلى صوت عبر متصفح المستخدم عند دعمه Web Speech API",
        },
    }


async def web_search(
    settings: Settings, query: str, limit: int = 5
) -> list[dict[str, str]]:
    if not settings.web_search_configured:
        raise ExternalToolError(
            "بحث الويب غير مهيأ على هذا الخادم. عيّن SAFA_WEB_SEARCH_PROVIDER "
            "(brave أو tavily) وSAFA_WEB_SEARCH_API_KEY في بيئة التشغيل."
        )
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            if settings.web_search_provider == "brave":
                response = await client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params={"q": query, "count": limit},
                    headers={
                        "Accept": "application/json",
                        "X-Subscription-Token": settings.web_search_api_key,
                    },
                )
                response.raise_for_status()
                results = response.json().get("web", {}).get("results", [])
                return [
                    {
                        "title": str(item.get("title", "")),
                        "url": str(item.get("url", "")),
                        "snippet": str(item.get("description", "")),
                    }
                    for item in results[:limit]
                ]
            # Tavily
            response = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": settings.web_search_api_key,
                    "query": query,
                    "max_results": limit,
                    "search_depth": "basic",
                },
            )
            response.raise_for_status()
            return [
                {
                    "title": str(item.get("title", "")),
                    "url": str(item.get("url", "")),
                    "snippet": str(item.get("content", ""))[:600],
                }
                for item in response.json().get("results", [])[:limit]
            ]
    except ExternalToolError:
        raise
    except Exception as exc:
        raise ExternalToolError(f"تعذّر تنفيذ بحث الويب: {exc}") from exc


async def generate_image(
    settings: Settings, prompt: str, size: str = "1024x1024"
) -> dict[str, Any]:
    if not settings.image_configured:
        raise ExternalToolError(
            "إنشاء الصور غير مهيأ على هذا الخادم. عيّن SAFA_IMAGE_BASE_URL "
            "وSAFA_IMAGE_MODEL ومفتاح المزود في بيئة التشغيل."
        )
    headers = {"Content-Type": "application/json"}
    if settings.image_api_key:
        headers["Authorization"] = f"Bearer {settings.image_api_key}"
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                f"{settings.image_base_url}/images/generations",
                headers=headers,
                json={
                    "model": settings.image_model,
                    "prompt": prompt,
                    "size": size,
                    "n": 1,
                    "response_format": "b64_json",
                },
            )
            response.raise_for_status()
            data = response.json().get("data", [])
    except Exception as exc:
        raise ExternalToolError(f"تعذّر إنشاء الصورة: {exc}") from exc
    if not data:
        raise ExternalToolError("لم يُرجع مزود الصور أي نتيجة.")
    item = data[0]
    if item.get("b64_json"):
        return {"image": f"data:image/png;base64,{item['b64_json']}", "model": settings.image_model}
    if item.get("url"):
        return {"image": item["url"], "model": settings.image_model}
    raise ExternalToolError("أرجع مزود الصور نتيجة بصيغة غير مدعومة.")
