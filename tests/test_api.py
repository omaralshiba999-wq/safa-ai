def test_health_and_providers(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    providers = client.get("/api/providers")
    assert providers.status_code == 200
    assert providers.json()[0]["id"] == "demo"
    assert providers.json()[0]["configured"] is True


def test_demo_chat_persists_conversation(client):
    response = client.post("/api/chat", json={"message": "مرحبا صفا", "provider": "demo"})
    assert response.status_code == 200
    data = response.json()
    assert data["conversation_id"] > 0
    assert "Safa AI" in data["reply"]

    conversation = client.get(f"/api/conversations/{data['conversation_id']}")
    assert conversation.status_code == 200
    roles = [message["role"] for message in conversation.json()["messages"]]
    assert roles == ["user", "assistant"]


def test_calculator_tool_through_chat(client):
    response = client.post("/api/chat", json={"message": "احسب 12 * (3 + 4)"})
    assert response.status_code == 200
    assert "= 84" in response.json()["reply"]


def test_document_upload_search_and_citations(client):
    content = (
        "Safa AI is an Arabic-first assistant platform.\n\n"
        "It stores conversations locally in SQLite and searches documents with TF-IDF.\n\n"
        "المنصة تدعم المحادثة العربية ورفع المستندات وعرض المصادر."
    )
    upload = client.post(
        "/api/documents",
        files={"file": ("notes.md", content.encode("utf-8"), "text/markdown")},
    )
    assert upload.status_code == 201
    assert upload.json()["chunk_count"] >= 1

    search = client.get("/api/search", params={"q": "SQLite TF-IDF"})
    assert search.status_code == 200
    assert search.json()
    assert search.json()[0]["filename"] == "notes.md"

    chat = client.post(
        "/api/chat",
        json={"message": "كيف تبحث المنصة في المستندات؟", "provider": "demo"},
    )
    assert chat.status_code == 200
    assert chat.json()["citations"]
    assert "notes.md" in chat.json()["reply"]


def test_rejects_unsupported_document(client):
    response = client.post(
        "/api/documents",
        files={"file": ("archive.zip", b"not a zip", "application/zip")},
    )
    assert response.status_code == 422
