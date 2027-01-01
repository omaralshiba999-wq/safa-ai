const state = {
  conversationId: null,
  providers: [],
  user: null,
  authMode: "login",
  selectedDocuments: new Set(),
  sending: false,
};
const $ = (id) => document.getElementById(id);

function setStatus(text) {
  $("status").textContent = text || "";
}

async function api(path, options = {}) {
  const response = await fetch(path, { credentials: "same-origin", ...options });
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

function jsonOptions(method, body) {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}

function scrollMessages() {
  $("messages").scrollTop = $("messages").scrollHeight;
}

function renderWelcome() {
  $("messages").innerHTML = `
    <div class="welcome">
      <div class="orb" aria-hidden="true">ص</div>
      <h2>كيف أقدر أساعدك اليوم؟</h2>
      <p>حادثني، ارفع مستندًا وابحث فيه، احفظ ذاكرة شخصية، أو جرّب الأدوات الآمنة.</p>
      <div class="suggestions">
        <button data-prompt="اشرح لي فكرة الذكاء الاصطناعي ببساطة">اشرح الذكاء الاصطناعي</button>
        <button data-prompt="احسب 12 * (3 + 4)">جرّب الحاسبة</button>
        <button data-prompt="ماذا تتذكر عني؟">ذاكرتي</button>
        <button data-prompt="لخّص مستنداتي">تلخيص المستندات</button>
      </div>
    </div>`;
  document.querySelectorAll("[data-prompt]").forEach((button) => {
    button.onclick = () => {
      $("messageInput").value = button.dataset.prompt;
      $("chatForm").requestSubmit();
    };
  });
}

function appendCitations(bubble, citations = [], webSources = []) {
  if (!citations.length && !webSources.length) return;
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
  webSources.forEach((source, index) => {
    const item = document.createElement("div");
    item.className = "citation";
    const title = document.createElement("strong");
    const link = document.createElement("a");
    link.href = source.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = `ويب ${index + 1}: ${source.title}`;
    title.appendChild(link);
    const excerpt = document.createElement("span");
    excerpt.textContent = source.snippet || source.url;
    item.append(title, excerpt);
    box.appendChild(item);
  });
  bubble.appendChild(box);
}

function addMessage(role, content, options = {}) {
  document.querySelector(".welcome")?.remove();
  const wrapper = document.createElement("div");
  wrapper.className = `message ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  const text = document.createElement("div");
  text.className = "message-text";
  text.textContent = content;
  bubble.appendChild(text);
  appendCitations(bubble, options.citations, options.webSources);

  if (role === "assistant") {
    const actions = document.createElement("div");
    actions.className = "message-actions";
    const copy = document.createElement("button");
    copy.type = "button";
    copy.textContent = "نسخ";
    copy.onclick = async () => {
      await navigator.clipboard.writeText(text.textContent);
      copy.textContent = "تم النسخ";
      setTimeout(() => { copy.textContent = "نسخ"; }, 1400);
    };
    const speak = document.createElement("button");
    speak.type = "button";
    speak.textContent = "استماع";
    speak.onclick = () => speakText(text.textContent);
    actions.append(copy, speak);
    if (options.messageId) {
      [["👍", 1], ["👎", -1]].forEach(([label, value]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        if (options.feedback === value) button.classList.add("selected");
        button.onclick = async () => {
          try {
            await api(`/api/messages/${options.messageId}/feedback`, jsonOptions("POST", { feedback: value }));
            actions.querySelectorAll("button").forEach((item) => item.classList.remove("selected"));
            button.classList.add("selected");
          } catch (error) {
            setStatus(`تعذّر حفظ التقييم: ${error.message}`);
          }
        };
        actions.appendChild(button);
      });
    }
    bubble.appendChild(actions);
  }
  wrapper.appendChild(bubble);
  $("messages").appendChild(wrapper);
  scrollMessages();
  return { wrapper, bubble, text };
}

function speakText(text) {
  if (!("speechSynthesis" in window)) {
    setStatus("المتصفح لا يدعم قراءة النص صوتيًا.");
    return;
  }
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = /[\u0600-\u06FF]/.test(text) ? "ar-SA" : "en-US";
  speechSynthesis.speak(utterance);
}

async function loadMe() {
  const data = await api("/api/auth/me");
  state.user = data.user;
  if (state.user) {
    $("accountName").textContent = state.user.display_name || state.user.email;
    $("accountHint").textContent = state.user.email;
    $("authButton").classList.add("hidden");
    $("logoutButton").classList.remove("hidden");
  } else {
    $("accountName").textContent = "وضع الضيف";
    $("accountHint").textContent = "بياناتك معزولة في مساحة ضيف محلية";
    $("authButton").classList.remove("hidden");
    $("logoutButton").classList.add("hidden");
  }
}

function updateModels() {
  const provider = state.providers.find((item) => item.id === $("providerSelect").value);
  const select = $("modelSelect");
  select.innerHTML = "";
  (provider?.models || []).forEach((model) => {
    const option = document.createElement("option");
    option.value = model;
    option.textContent = model;
    select.appendChild(option);
  });
  select.disabled = !provider?.configured;
  $("providerHint").textContent = provider?.id === "demo"
    ? "وضع Demo محلي: مستندات وذاكرة وأدوات، دون نموذج خارجي"
    : provider?.configured
      ? `متصل عبر ${provider.label}`
      : `${provider?.label || "المزود"} غير مهيأ على الخادم`;
}

async function loadProviders() {
  state.providers = await api("/api/providers");
  const select = $("providerSelect");
  select.innerHTML = "";
  state.providers.forEach((provider) => {
    const option = document.createElement("option");
    option.value = provider.id;
    option.textContent = provider.configured ? provider.label : `${provider.label} (غير مهيأ)`;
    option.disabled = !provider.configured;
    select.appendChild(option);
  });
  updateModels();
}

async function loadTools() {
  const tools = await api("/api/tools");
  $("webHint").textContent = tools.web_search.note;
  $("imageHint").textContent = tools.image_generation.note;
  $("useWeb").disabled = !tools.web_search.configured;
  if (!tools.web_search.configured) $("useWeb").checked = false;
}

async function loadConversations() {
  const query = $("conversationSearch").value.trim();
  const conversations = await api(`/api/conversations?q=${encodeURIComponent(query)}`);
  const list = $("conversationList");
  list.innerHTML = "";
  if (!conversations.length) {
    list.innerHTML = "<p class='hint'>لا توجد محادثات مطابقة.</p>";
    return;
  }
  conversations.forEach((conversation) => {
    const row = document.createElement("div");
    row.className = `conversation ${conversation.id === state.conversationId ? "active" : ""}`;
    const open = document.createElement("span");
    open.textContent = conversation.title;
    open.title = conversation.summary || conversation.title;
    open.onclick = () => openConversation(conversation.id);
    const rename = document.createElement("button");
    rename.className = "mini";
    rename.type = "button";
    rename.textContent = "✎";
    rename.title = "إعادة تسمية";
    rename.onclick = async () => {
      const title = prompt("اسم المحادثة", conversation.title);
      if (!title?.trim()) return;
      await api(`/api/conversations/${conversation.id}`, jsonOptions("PATCH", { title }));
      await loadConversations();
    };
    const remove = document.createElement("button");
    remove.className = "mini";
    remove.type = "button";
    remove.textContent = "×";
    remove.title = "حذف";
    remove.onclick = async () => {
      if (!confirm(`حذف محادثة «${conversation.title}»؟`)) return;
      await api(`/api/conversations/${conversation.id}`, { method: "DELETE" });
      if (state.conversationId === conversation.id) {
        state.conversationId = null;
        renderWelcome();
      }
      await loadConversations();
    };
    row.append(open, rename, remove);
    list.appendChild(row);
  });
}

async function openConversation(id) {
  const conversation = await api(`/api/conversations/${id}`);
  state.conversationId = id;
  $("messages").innerHTML = "";
  if (!conversation.messages.length) renderWelcome();
  conversation.messages.forEach((message) => addMessage(message.role, message.content, {
    messageId: message.id,
    feedback: message.feedback,
  }));
  $("sidebar").classList.remove("open");
  await loadConversations();
}

async function loadDocuments() {
  const documents = await api("/api/documents");
  const list = $("documentList");
  list.innerHTML = "";
  const available = new Set(documents.map((doc) => doc.id));
  state.selectedDocuments = new Set([...state.selectedDocuments].filter((id) => available.has(id)));
  if (!documents.length) {
    list.innerHTML = "<p class='hint'>لم ترفع مستندات بعد.</p>";
    return;
  }
  documents.forEach((doc) => {
    const item = document.createElement("div");
    item.className = "document";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.className = "doc-check";
    checkbox.checked = state.selectedDocuments.has(doc.id);
    checkbox.title = "تحديد للتلخيص أو المقارنة";
    checkbox.onchange = () => {
      if (checkbox.checked) state.selectedDocuments.add(doc.id);
      else state.selectedDocuments.delete(doc.id);
    };
    const text = document.createElement("div");
    text.style.flex = "1";
    const name = document.createElement("strong");
    name.textContent = doc.filename;
    const meta = document.createElement("small");
    meta.textContent = `${doc.kind} · ${doc.status} · ${doc.chunk_count} مقطعًا · ${doc.char_count} حرفًا`;
    text.append(name, meta);
    const remove = document.createElement("button");
    remove.className = "mini";
    remove.type = "button";
    remove.textContent = "حذف";
    remove.onclick = async () => {
      await api(`/api/documents/${doc.id}`, { method: "DELETE" });
      await loadDocuments();
    };
    item.append(checkbox, text, remove);
    list.appendChild(item);
  });
}

async function loadMemories() {
  const memories = await api("/api/memories");
  const list = $("memoryList");
  list.innerHTML = "";
  if (!memories.length) {
    list.innerHTML = "<p class='hint'>لا حقائق محفوظة بعد.</p>";
    return;
  }
  memories.forEach((memory) => {
    const item = document.createElement("div");
    item.className = "memory";
    const text = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `${memory.key}: ${memory.value}`;
    const meta = document.createElement("small");
    meta.textContent = memory.source === "chat" ? "استُخرجت من المحادثة" : "أضفتها يدويًا";
    text.append(title, meta);
    const remove = document.createElement("button");
    remove.className = "mini";
    remove.type = "button";
    remove.textContent = "×";
    remove.title = "حذف من الذاكرة";
    remove.onclick = async () => {
      await api(`/api/memories/${memory.id}`, { method: "DELETE" });
      await loadMemories();
    };
    item.append(text, remove);
    list.appendChild(item);
  });
}

async function refreshWorkspace() {
  await Promise.all([loadMe(), loadConversations(), loadDocuments(), loadMemories()]);
}

function parseSse(buffer, handlers) {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() || "";
  blocks.forEach((block) => {
    let event = "message";
    const dataLines = [];
    block.split("\n").forEach((line) => {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
    });
    if (dataLines.length && handlers[event]) {
      handlers[event](JSON.parse(dataLines.join("\n")));
    }
  });
  return rest;
}

async function sendStreaming(message) {
  addMessage("user", message);
  const assistant = addMessage("assistant", "");
  assistant.text.classList.add("typing");
  let citations = [];
  let webSources = [];
  let finalMessage = null;
  setStatus("جارٍ توليد الرد مباشرة...");
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      conversation_id: state.conversationId,
      provider: $("providerSelect").value,
      model: $("modelSelect").value || null,
      use_documents: $("useDocuments").checked,
      use_web: $("useWeb").checked,
      document_ids: [...state.selectedDocuments],
    }),
  });
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail || detail; } catch (_) {}
    throw new Error(detail);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let streamError = null;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    buffer = parseSse(buffer, {
      meta: (data) => {
        state.conversationId = data.conversation_id;
        citations = data.citations || [];
        webSources = data.web_sources || [];
      },
      token: (data) => {
        assistant.text.textContent += data.token;
        scrollMessages();
      },
      done: (data) => {
        finalMessage = data;
        assistant.text.textContent = data.reply;
        citations = data.citations || citations;
        webSources = data.web_sources || webSources;
      },
      error: (data) => { streamError = new Error(data.detail); },
    });
  }
  assistant.text.classList.remove("typing");
  if (streamError) throw streamError;
  appendCitations(assistant.bubble, citations, webSources);
  if (finalMessage?.message?.id) {
    // Re-render once so copy/feedback actions bind to the saved message id.
    const content = assistant.text.textContent;
    assistant.wrapper.remove();
    addMessage("assistant", content, {
      citations,
      webSources,
      messageId: finalMessage.message.id,
      feedback: finalMessage.message.feedback,
    });
  }
  await Promise.all([loadConversations(), loadMemories()]);
  setStatus("");
}

$("chatForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.sending) return;
  const message = $("messageInput").value.trim();
  if (!message) return;
  $("messageInput").value = "";
  state.sending = true;
  $("sendButton").disabled = true;
  try {
    await sendStreaming(message);
  } catch (error) {
    addMessage("assistant", `حدث خطأ: ${error.message}`);
    setStatus("");
  } finally {
    state.sending = false;
    $("sendButton").disabled = false;
    $("messageInput").focus();
  }
});

$("messageInput").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("chatForm").requestSubmit();
  }
});

$("providerSelect").addEventListener("change", updateModels);
$("newChat").onclick = () => {
  state.conversationId = null;
  renderWelcome();
  loadConversations();
  $("sidebar").classList.remove("open");
  $("messageInput").focus();
};
let searchTimer;
$("conversationSearch").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadConversations, 250);
});
$("sidebarToggle").onclick = () => $("sidebar").classList.toggle("open");
$("themeToggle").onclick = () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("safa-theme", next);
};

$("fileInput").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  setStatus(`جارٍ رفع «${file.name}» وفهرسته...`);
  try {
    const doc = await api("/api/documents", { method: "POST", body: form });
    await loadDocuments();
    setStatus(doc.status === "ocr_unavailable"
      ? "رُفعت الصورة، لكن OCR غير متاح على الخادم حاليًا."
      : "تم رفع المستند وفهرسته. اسأل عنه الآن.");
  } catch (error) {
    setStatus(`تعذّر الرفع: ${error.message}`);
  } finally {
    event.target.value = "";
  }
});

$("summarizeDocs").onclick = async () => {
  const ids = [...state.selectedDocuments];
  if (!ids.length) return setStatus("حدّد مستندًا واحدًا على الأقل للتلخيص.");
  try {
    const data = await api("/api/documents/summarize", jsonOptions("POST", { document_ids: ids }));
    addMessage("assistant", data.results.map((item) => `## ${item.filename}\n${item.summary}`).join("\n\n"));
  } catch (error) {
    setStatus(`تعذّر التلخيص: ${error.message}`);
  }
};

$("compareDocs").onclick = async () => {
  const ids = [...state.selectedDocuments];
  if (ids.length < 2) return setStatus("حدّد مستندين على الأقل للمقارنة.");
  try {
    const data = await api("/api/documents/compare", jsonOptions("POST", { document_ids: ids }));
    addMessage("assistant", data.comparison);
  } catch (error) {
    setStatus(`تعذّرت المقارنة: ${error.message}`);
  }
};

$("memoryForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api("/api/memories", jsonOptions("POST", {
      key: $("memoryKey").value.trim(),
      value: $("memoryValue").value.trim(),
    }));
    event.target.reset();
    await loadMemories();
    setStatus("حُفظت الحقيقة في ذاكرتك المحلية.");
  } catch (error) {
    setStatus(`تعذّر حفظ الذاكرة: ${error.message}`);
  }
});

// Auth dialog
function setAuthMode(mode) {
  state.authMode = mode;
  const registering = mode === "register";
  $("authTitle").textContent = registering ? "إنشاء حساب" : "تسجيل الدخول";
  $("authSubmit").textContent = registering ? "إنشاء الحساب" : "دخول";
  $("authSwitch").textContent = registering
    ? "لديك حساب؟ سجّل الدخول"
    : "ليس لديك حساب؟ أنشئ حسابًا";
  $("displayNameLabel").classList.toggle("hidden", !registering);
  $("authPassword").autocomplete = registering ? "new-password" : "current-password";
  $("authError").textContent = "";
}
$("authButton").onclick = () => {
  setAuthMode("login");
  $("authDialog").showModal();
};
$("authSwitch").onclick = () => setAuthMode(state.authMode === "login" ? "register" : "login");
$("authForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const registering = state.authMode === "register";
  try {
    await api(registering ? "/api/auth/register" : "/api/auth/login", jsonOptions("POST", {
      email: $("authEmail").value.trim(),
      password: $("authPassword").value,
      display_name: $("displayName").value.trim(),
    }));
    $("authDialog").close();
    state.conversationId = null;
    renderWelcome();
    await refreshWorkspace();
    setStatus(registering ? "أُنشئ حسابك ونُقلت بيانات الضيف إليه." : "تم تسجيل الدخول.");
  } catch (error) {
    $("authError").textContent = error.message;
  }
});
$("logoutButton").onclick = async () => {
  await api("/api/auth/logout", { method: "POST" });
  state.conversationId = null;
  renderWelcome();
  await refreshWorkspace();
  setStatus("تم تسجيل الخروج. أنت الآن في وضع الضيف.");
};

// Tools
$("webForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const query = $("webQuery").value.trim();
  if (!query) return;
  $("webResults").textContent = "جارٍ البحث...";
  try {
    const data = await api("/api/tools/web-search", jsonOptions("POST", { query, limit: 5 }));
    $("webResults").innerHTML = "";
    data.results.forEach((result) => {
      const item = document.createElement("div");
      const link = document.createElement("a");
      link.href = result.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = result.title;
      const snippet = document.createElement("div");
      snippet.textContent = result.snippet;
      item.append(link, snippet);
      $("webResults").appendChild(item);
    });
  } catch (error) {
    $("webResults").textContent = error.message;
  }
});

$("imageForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = $("imagePrompt").value.trim();
  if (!prompt) return;
  $("imageResult").textContent = "جارٍ إنشاء الصورة...";
  try {
    const data = await api("/api/tools/image", jsonOptions("POST", { prompt }));
    const image = document.createElement("img");
    image.src = data.image;
    image.alt = prompt;
    $("imageResult").replaceChildren(image);
  } catch (error) {
    $("imageResult").textContent = error.message;
  }
});

$("codeForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("codeResult").textContent = "Running...";
  try {
    const data = await api("/api/tools/code", jsonOptions("POST", { code: $("codeInput").value }));
    $("codeResult").textContent = data.output || "(no output)";
  } catch (error) {
    $("codeResult").textContent = error.message;
  }
});

// Voice input through the browser, when supported.
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SpeechRecognition) {
  $("voiceHint").textContent = "الصوت مدعوم في متصفحك";
  $("voiceButton").onclick = () => {
    const recognition = new SpeechRecognition();
    recognition.lang = "ar-SA";
    recognition.interimResults = true;
    recognition.onresult = (event) => {
      $("messageInput").value = [...event.results].map((result) => result[0].transcript).join("");
    };
    recognition.onerror = () => setStatus("تعذّر التعرف على الصوت.");
    recognition.start();
    setStatus("أستمع الآن...");
  };
} else {
  $("voiceButton").disabled = true;
  $("voiceHint").textContent = "الصوت غير مدعوم في هذا المتصفح";
}

renderWelcome();
Promise.all([loadProviders(), loadTools(), refreshWorkspace()])
  .catch((error) => setStatus(`تعذّر التحميل: ${error.message}`));
