import io
import json

from docx import Document
from openpyxl import Workbook
from PIL import Image


def register(client, email="user@example.com", password="strong-password"):
    return client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "مستخدم تجريبي"},
    )


def test_register_login_logout_and_guest_claim(client):
    chat = client.post("/api/chat", json={"message": "اسمي عمر وأسكن في لينتس"})
    assert chat.status_code == 200
    conversation_id = chat.json()["conversation_id"]

    response = register(client)
    assert response.status_code == 201
    assert response.json()["user"]["email"] == "user@example.com"
    assert client.get("/api/auth/me").json()["guest"] is False
    # Guest conversation and extracted memories moved into the account.
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 200
    memories = client.get("/api/memories").json()
    assert {m["key"]: m["value"] for m in memories}["الاسم"] == "عمر"

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").json()["guest"] is True
    bad = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "wrong-password"},
    )
    assert bad.status_code == 401
    good = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "strong-password"},
    )
    assert good.status_code == 200
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 200


def test_user_data_isolation(client):
    assert register(client, "first@example.com").status_code == 201
    chat = client.post("/api/chat", json={"message": "سر المستخدم الأول"})
    conversation_id = chat.json()["conversation_id"]
    upload = client.post(
        "/api/documents",
        files={"file": ("private.txt", "معلومة خاصة بالأول".encode(), "text/plain")},
    )
    document_id = upload.json()["id"]
    client.post("/api/memories", json={"key": "المدينة", "value": "لينتس"})
    client.post("/api/auth/logout")

    assert register(client, "second@example.com").status_code == 201
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 404
    assert client.get("/api/conversations").json() == []
    assert client.get("/api/documents").json() == []
    assert client.get("/api/memories").json() == []
    assert client.delete(f"/api/documents/{document_id}").status_code == 404


def test_streaming_chat_and_feedback(client):
    with client.stream(
        "POST", "/api/chat/stream", json={"message": "مرحبا صفا", "provider": "demo"}
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "event: meta" in body
    assert "event: token" in body
    assert "event: done" in body
    done_line = [line for line in body.splitlines() if line.startswith("data:")][-1]
    done = json.loads(done_line[5:])
    assert "Safa AI" in done["reply"]
    message_id = done["message"]["id"]
    feedback = client.post(f"/api/messages/{message_id}/feedback", json={"feedback": 1})
    assert feedback.status_code == 200
    assert feedback.json()["feedback"] == 1


def test_provider_catalog_models(client):
    providers = client.get("/api/providers").json()
    demo = providers[0]
    assert demo["models"] == ["safa-demo"]
    assert demo["streaming"] is True
    tools = client.get("/api/tools").json()
    assert tools["code_sandbox"]["configured"] is True
    assert tools["web_search"]["configured"] is False
    assert tools["image_generation"]["configured"] is False


def _docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("تقرير صفا عن الذكاء الاصطناعي العربي")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "المدينة"
    table.rows[0].cells[1].text = "لينتس"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "المبيعات"
    sheet.append(["المنتج", "القيمة"])
    sheet.append(["اشتراك", 42])
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (24, 12), color=(15, 118, 110)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_document_formats_summarize_and_compare(client):
    uploads = [
        ("report.docx", _docx_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("sales.xlsx", _xlsx_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("data.csv", "الاسم,القيمة\nصفا,42\n".encode(), "text/csv"),
    ]
    ids = []
    for filename, content, content_type in uploads:
        response = client.post(
            "/api/documents", files={"file": (filename, content, content_type)}
        )
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "indexed"
        ids.append(response.json()["id"])

    search = client.get("/api/search", params={"q": "الذكاء الاصطناعي العربي"})
    assert search.json()[0]["filename"] == "report.docx"

    summary = client.post("/api/documents/summarize", json={"document_ids": ids[:1]})
    assert summary.status_code == 200
    assert "صفا" in summary.json()["results"][0]["summary"]

    comparison = client.post("/api/documents/compare", json={"document_ids": ids[:2]})
    assert comparison.status_code == 200
    assert "مقارنة المستندات" in comparison.json()["comparison"]


def test_image_upload_reports_ocr_state(client):
    response = client.post(
        "/api/documents", files={"file": ("sample.png", _png_bytes(), "image/png")}
    )
    assert response.status_code == 201
    data = response.json()
    assert data["kind"] == "image"
    # In CI Tesseract may or may not exist; either state must be explicit.
    assert data["status"] in {"indexed", "ocr_unavailable", "ocr_failed"}
    assert data["metadata"]["width"] == 24


def test_safe_code_sandbox(client):
    ok = client.post(
        "/api/tools/code",
        json={"code": "numbers = [3, 1, 4]\nprint(sorted(numbers))\nprint(sum(numbers))"},
    )
    assert ok.status_code == 200
    assert ok.json()["output"] == "[1, 3, 4]\n8"

    for code in [
        "import os\nprint(os.getcwd())",
        "print(open('/etc/passwd').read())",
        "x = (1).__class__",
        "while True:\n    pass",
    ]:
        response = client.post("/api/tools/code", json={"code": code})
        assert response.status_code == 422, code


def test_external_tools_honest_when_unconfigured(client):
    web = client.post("/api/tools/web-search", json={"query": "Safa AI"})
    assert web.status_code == 501
    assert "غير مهيأ" in web.json()["detail"]
    image = client.post("/api/tools/image", json={"prompt": "حديقة صباحية"})
    assert image.status_code == 501
    assert "غير مهيأ" in image.json()["detail"]


def test_conversation_search_rename_delete(client):
    chat = client.post("/api/chat", json={"message": "موضوع عن السفر إلى فيينا"})
    conversation_id = chat.json()["conversation_id"]
    found = client.get("/api/conversations", params={"q": "فيينا"})
    assert [item["id"] for item in found.json()] == [conversation_id]
    renamed = client.patch(
        f"/api/conversations/{conversation_id}", json={"title": "رحلة فيينا"}
    )
    assert renamed.json()["title"] == "رحلة فيينا"
    assert client.delete(f"/api/conversations/{conversation_id}").status_code == 204
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 404
