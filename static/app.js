const state = { conversationId: null };
const $ = (id) => document.getElementById(id);

function setStatus(text) {
  $("status").textContent = text || "";
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch (_) { /* keep status text */ }
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

function addMessage(role, content, citations = []) {
  document.querySelector(".welcome")?.remove();
  const wrapper = document.createElement("div");
  wrapper.className = `message ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = content;
  if (citations.length) {
    const box = document.createElement("div");
    box.className = "citations";
    citations.forEach((citation, index) => {
      const item = document.createElement("div");
      item.className = "citation";
      const title = document.createElement("strong");
      title.textContent = `المصدر ${index + 1}: ${citation.filename}`;
      const excerpt = document.createElement("span");
      excerpt.textContent = citation.excerpt;
      item.append(title, excerpt);
      box.appendChild(item);
    });
    bubble.appendChild(box);
  }
  wrapper.appendChild(bubble);
  $("messages").appendChild(wrapper);
  $("messages").scrollTop = $("messages").scrollHeight;
}

async function loadProviders() {
  const providers = await api("/api/providers");
  const select = $("providerSelect");
  select.innerHTML = "";
  providers.forEach((provider) => {
    const option = document.createElement("option");
    option.value = provider.id;
    option.textContent = provider.configured
      ? `${provider.label}${provider.model ? ` — ${provider.model}` : ""}`
      : `${provider.label} (غير مهيأ)`;
    option.disabled = !provider.configured;
    select.appendChild(option);
  });
}

async function loadConversations() {
  const conversations = await api("/api/conversations");
  const list = $("conversationList");
  list.innerHTML = "";
  if (!conversations.length) {
    list.innerHTML = "<p class='hint'>لا توجد محادثات بعد.</p>";
    return;
  }
  conversations.forEach((conversation) => {
    const button = document.createElement("button");
    button.textContent = conversation.title;
    button.className = conversation.id === state.conversationId ? "active" : "";
    button.onclick = () => openConversation(conversation.id);
    list.appendChild(button);
  });
}

async function openConversation(id) {
  const conversation = await api(`/api/conversations/${id}`);
  state.conversationId = id;
  $("messages").innerHTML = "";
  conversation.messages.forEach((message) => addMessage(message.role, message.content));
  await loadConversations();
}

async function loadDocuments() {
  const documents = await api("/api/documents");
  const list = $("documentList");
  list.innerHTML = "";
  if (!documents.length) {
    list.innerHTML = "<p class='hint'>لم ترفع مستندات بعد.</p>";
    return;
  }
  documents.forEach((doc) => {
    const item = document.createElement("div");
    item.className = "document";
    const text = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = doc.filename;
    const meta = document.createElement("small");
    meta.textContent = `${doc.chunk_count} مقطعًا · ${doc.char_count} حرفًا`;
    text.append(name, meta);
    const remove = document.createElement("button");
    remove.textContent = "حذف";
    remove.onclick = async () => {
      await api(`/api/documents/${doc.id}`, { method: "DELETE" });
      await loadDocuments();
    };
    item.append(text, remove);
    list.appendChild(item);
  });
}

$("newChat").onclick = () => {
  state.conversationId = null;
  location.reload();
};

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.onclick = () => {
    $("messageInput").value = button.dataset.prompt;
    $("chatForm").requestSubmit();
  };
});

$("fileInput").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  setStatus(`جارٍ رفع «${file.name}» وفهرسته...`);
  try {
    await api("/api/documents", { method: "POST", body: form });
    await loadDocuments();
    setStatus("تم رفع المستند وفهرسته. اسأل عنه الآن.");
  } catch (error) {
    setStatus(`تعذّر الرفع: ${error.message}`);
  } finally {
    event.target.value = "";
  }
});

$("chatForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = $("messageInput").value.trim();
  if (!message) return;
  $("messageInput").value = "";
  addMessage("user", message);
  setStatus("جارٍ التفكير...");
  try {
    const result = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        conversation_id: state.conversationId,
        provider: $("providerSelect").value,
        use_documents: true,
      }),
    });
    state.conversationId = result.conversation_id;
    addMessage("assistant", result.reply, result.citations);
    await loadConversations();
    setStatus("");
  } catch (error) {
    addMessage("assistant", `حدث خطأ: ${error.message}`);
    setStatus("");
  }
});

Promise.all([loadProviders(), loadConversations(), loadDocuments()])
  .catch((error) => setStatus(`تعذّر التحميل: ${error.message}`));
