from app.retrieval import TfidfIndex, chunk_text, tokenize


def test_tokenize_arabic_and_english():
    assert tokenize("صفا AI يساعد المستخدم") == ["صفا", "ai", "يساعد", "المستخدم"]


def test_chunk_text_keeps_content():
    text = "فقرة أولى.\n\n" + ("كلمة " * 300)
    chunks = chunk_text(text, max_chars=300, overlap=40)
    assert len(chunks) > 1
    assert "فقرة أولى" in chunks[0]


def test_tfidf_ranks_relevant_chunk_first():
    chunks = [
        {"id": 1, "document_id": 1, "position": 0, "filename": "a.txt", "text": "القطط تحب النوم في الشمس"},
        {"id": 2, "document_id": 1, "position": 1, "filename": "a.txt", "text": "SQLite قاعدة بيانات محلية خفيفة"},
    ]
    results = TfidfIndex(chunks).search("قاعدة بيانات SQLite")
    assert results
    assert results[0]["chunk_id"] == 2
