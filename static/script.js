const PROFILE_FIELDS = [
  "name",
  "education",
  "technical_skills",
  "interests",
  "career_goals",
  "learning_objectives",
];
const PROFILE_LABELS = {
  name: "Name",
  education: "Education",
  technical_skills: "Technical skills",
  interests: "Interests",
  career_goals: "Career goals",
  learning_objectives: "Current learning objectives",
};

const elements = {
  chat: document.querySelector("#chat-messages"),
  form: document.querySelector("#chat-form"),
  input: document.querySelector("#chat-input"),
  send: document.querySelector("#send-button"),
  profileForm: document.querySelector("#profile-form"),
  profileStatus: document.querySelector("#profile-status"),
  memoryList: document.querySelector("#memory-list"),
  memoryCount: document.querySelector("#memory-count"),
  toast: document.querySelector("#toast"),
  chatInspector: document.querySelector("#chat-inspector-content"),
  fullInspector: document.querySelector("#full-inspector-content"),
  welcome: document.querySelector("#welcome-card"),
};

let toastTimer;
let conversationBusy = false;

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The server returned an unreadable response.");
  }
  if (!response.ok) throw new Error(payload.error || "The request could not be completed.");
  return payload;
}

function showToast(message, success = false) {
  clearTimeout(toastTimer);
  elements.toast.textContent = message;
  elements.toast.classList.toggle("success", success);
  elements.toast.classList.add("visible");
  toastTimer = setTimeout(() => elements.toast.classList.remove("visible"), 3300);
}

function setView(view) {
  document.querySelectorAll(".view-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `view-${view}`);
  });
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === view);
  });
  const title = { chat: "Chat", profile: "User profile", memory: "Memory", inspector: "Context inspector" };
  document.querySelector("#header-title").textContent = title[view] || "Chat";
  if (view === "memory") loadMemory();
  if (view === "inspector") loadInspector();
}

function createMessage(message, options = {}) {
  const role = message.role === "assistant" ? "assistant" : "user";
  const row = document.createElement("article");
  row.className = `chat-message ${role}`;
  const avatar = document.createElement("span");
  avatar.className = "message-avatar";
  avatar.textContent = role === "assistant" ? "✳" : "Y";
  const body = document.createElement("div");
  body.className = "message-body";
  const meta = document.createElement("p");
  meta.className = "message-meta";
  meta.textContent = role === "assistant" ? "ContextAI" : "You";
  const bubble = document.createElement("div");
  bubble.className = "message-bubble";
  if (options.loading) {
    bubble.innerHTML = '<div class="loading-dots" aria-label="Generating response"><i></i><i></i><i></i></div>';
  } else {
    bubble.textContent = message.content || "";
    if (role === "assistant") appendResponseDetails(bubble, message);
  }
  body.append(meta, bubble);
  row.append(avatar, body);
  return row;
}

function appendResponseDetails(container, message) {
  const contextUsed = Array.isArray(message.context_used) ? message.context_used : [];
  const suggestions = Array.isArray(message.suggestions) ? message.suggestions : [];
  if (!contextUsed.length && !suggestions.length) return;
  const details = document.createElement("div");
  details.className = "response-details";
  if (contextUsed.length) appendListSection(details, "Context used", contextUsed);
  if (suggestions.length) appendListSection(details, "Try next", suggestions);
  container.append(details);
}

function appendListSection(container, title, values) {
  const label = document.createElement("p");
  label.className = "response-label";
  label.textContent = title;
  const list = document.createElement("ul");
  list.className = "response-list";
  values.forEach((value) => {
    const item = document.createElement("li");
    item.textContent = value;
    list.append(item);
  });
  container.append(label, list);
}

function renderMessages(messages) {
  elements.chat.replaceChildren();
  if (!messages.length) {
    elements.chat.append(elements.welcome);
    elements.welcome.hidden = false;
    return;
  }
  elements.welcome.hidden = true;
  messages.forEach((message) => elements.chat.append(createMessage(message)));
  elements.chat.scrollTop = elements.chat.scrollHeight;
}

async function loadHistory() {
  const { messages } = await api("/api/history");
  renderMessages(messages);
}

function renderMiniInspector(context) {
  const profile = context.profile || {};
  const hasProfile = context.profile_included;
  const displayName = profile.name || "Your profile";
  const details = [profile.education, profile.technical_skills, profile.career_goals].filter(Boolean).join(" · ");
  const components = Array.isArray(context.components) ? context.components : [];
  elements.chatInspector.innerHTML = `
    <div class="inspector-card">
      <div class="inspector-card-head"><strong>Context snapshot</strong><span>✦ LIVE</span></div>
      <div class="inspector-card-body">
        ${hasProfile
          ? `<div class="profile-mini"><span class="avatar">${escapeHtml((displayName[0] || "Y").toUpperCase())}</span><div><strong>${escapeHtml(displayName)}</strong><small>${escapeHtml(details || "Profile context active")}</small></div></div>`
          : '<div class="empty-profile">No profile details yet. Add your background to make answers more personal.<br><button class="mini-link" data-view="profile">Set up your profile →</button></div>'}
      </div>
    </div>
    <div class="inspector-card">
      <div class="inspector-card-head"><strong>In this request</strong><span>↗</span></div>
      <div class="inspector-card-body">
        <div class="context-stats"><span>Previous messages</span><strong>${Number(context.included_message_count) || 0}</strong></div>
        <div class="context-question">${escapeHtml(context.current_question || "Your next question will appear here.")}</div>
      </div>
    </div>
    <div class="inspector-card">
      <div class="inspector-card-head"><strong>Context components</strong><span>⌘</span></div>
      <div class="inspector-card-body"><div class="context-components">${components.map((item) => `<div class="context-component"><i></i>${escapeHtml(item)}</div>`).join("") || '<span class="context-empty">No context assembled yet.</span>'}</div></div>
    </div>
    <div class="inspector-card">
      <div class="inspector-card-head"><strong>Approx. context size</strong><span>≋</span></div>
      <div class="inspector-card-body"><div class="context-stats"><span>Characters sent to Gemini</span><strong>${(Number(context.approximate_context_characters) || 0).toLocaleString()}</strong></div></div>
    </div>`;
  elements.chatInspector.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.view)));
}

function renderFullInspector(context) {
  const profile = context.profile || {};
  const components = Array.isArray(context.components) ? context.components : [];
  const fields = PROFILE_FIELDS.filter((field) => profile[field]);
  const profileHtml = fields.length
    ? fields.map((field) => `<div class="profile-detail"><small>${escapeHtml(PROFILE_LABELS[field])}</small><p>${escapeHtml(profile[field])}</p></div>`).join("")
    : '<div class="context-empty">No profile information is currently being used. Add details in User profile.</div>';
  const componentRows = components.map((item) => `<div class="component-row"><span>${escapeHtml(item)}</span><span>${item === "Previous conversation" ? `${Number(context.included_message_count) || 0} messages` : item === "Current user question" ? "Included" : "Included"}</span></div>`).join("");
  elements.fullInspector.innerHTML = `
    <div class="inspector-card wide"><div class="inspector-card-head"><strong>Profile information in use</strong><span>${context.profile_included ? "ACTIVE" : "EMPTY"}</span></div><div class="inspector-card-body"><div class="profile-detail-list">${profileHtml}</div></div></div>
    <div class="inspector-card"><div class="inspector-card-head"><strong>Conversation memory</strong><span>${Number(context.included_message_count) || 0} MESSAGES</span></div><div class="inspector-card-body"><div class="component-list"><div class="component-row"><span>Messages included</span><span>${Number(context.included_message_count) || 0}</span></div><div class="component-row"><span>Configured message limit</span><span>${Number(context.message_limit) || 0}</span></div></div></div></div>
    <div class="inspector-card"><div class="inspector-card-head"><strong>Approximate context size</strong><span>≋</span></div><div class="inspector-card-body"><div class="component-list"><div class="component-row"><span>Instructions + prompt</span><span>${(Number(context.approximate_context_characters) || 0).toLocaleString()} characters</span></div><div class="component-row"><span>Configured context limit</span><span>${(Number(context.context_character_limit) || 0).toLocaleString()} characters</span></div></div></div></div>
    <div class="inspector-card wide"><div class="inspector-card-head"><strong>Request components</strong><span>CONTEXT MAP</span></div><div class="inspector-card-body"><div class="component-list">${componentRows || '<span class="context-empty">No context available yet.</span>'}</div><div class="context-question">${escapeHtml(context.current_question || "No question has been sent yet.")}</div></div></div>`;
}

async function loadInspector() {
  try {
    const { context } = await api("/api/context");
    renderMiniInspector(context);
    renderFullInspector(context);
  } catch (error) {
    showToast(error.message);
  }
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

async function loadProfile() {
  const { profile } = await api("/api/profile");
  PROFILE_FIELDS.forEach((field) => {
    elements.profileForm.elements.namedItem(field).value = profile[field] || "";
  });
}

async function loadMemory() {
  try {
    const { messages } = await api("/api/history");
    elements.memoryCount.textContent = messages.length ? `${messages.length} messages saved locally` : "No messages saved";
    if (!messages.length) {
      elements.memoryList.innerHTML = '<div class="memory-empty">Your conversation history will appear here after you chat.</div>';
      return;
    }
    elements.memoryList.replaceChildren();
    messages.slice().reverse().forEach((message) => {
      const entry = document.createElement("article");
      entry.className = "memory-entry";
      const avatar = document.createElement("span");
      avatar.className = "message-avatar";
      avatar.textContent = message.role === "assistant" ? "✳" : "Y";
      const body = document.createElement("div");
      const role = document.createElement("p");
      role.className = "entry-role";
      role.textContent = message.role === "assistant" ? "ContextAI" : "You";
      const text = document.createElement("p");
      text.className = "entry-text";
      text.textContent = message.content || "";
      body.append(role, text);
      entry.append(avatar, body);
      elements.memoryList.append(entry);
    });
  } catch (error) {
    showToast(error.message);
  }
}

async function sendQuestion(question) {
  if (conversationBusy) return;
  conversationBusy = true;
  elements.send.disabled = true;
  elements.welcome.hidden = true;
  elements.chat.append(createMessage({ role: "user", content: question }));
  const loading = createMessage({ role: "assistant" }, { loading: true });
  elements.chat.append(loading);
  elements.chat.scrollTop = elements.chat.scrollHeight;
  elements.input.value = "";
  resizeInput();
  try {
    const { message, context } = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    loading.replaceWith(createMessage(message));
    renderMiniInspector(context);
    if (document.querySelector("#view-inspector").classList.contains("active")) {
      renderFullInspector(context);
    }
  } catch (error) {
    loading.remove();
    await loadInspector();
    showToast(error.message);
  } finally {
    conversationBusy = false;
    elements.send.disabled = false;
    elements.chat.scrollTop = elements.chat.scrollHeight;
  }
}

async function clearConversation() {
  if (!window.confirm("Clear all saved conversation memory? This cannot be undone.")) return;
  try {
    await api("/api/history", { method: "DELETE" });
    renderMessages([]);
    await loadInspector();
    await loadMemory();
    showToast("Conversation memory cleared.", true);
  } catch (error) {
    showToast(error.message);
  }
}

function resizeInput() {
  elements.input.style.height = "auto";
  elements.input.style.height = `${Math.min(elements.input.scrollHeight, 160)}px`;
}

document.querySelectorAll(".nav-item, .brand").forEach((button) => {
  button.addEventListener("click", (event) => {
    event.preventDefault();
    setView(button.dataset.view || "chat");
  });
});
document.querySelector("#chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const question = elements.input.value.trim();
  if (question) sendQuestion(question);
});
elements.input.addEventListener("input", resizeInput);
elements.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    elements.form.requestSubmit();
  }
});
document.querySelectorAll(".prompt-chip").forEach((button) => {
  button.addEventListener("click", () => sendQuestion(button.dataset.prompt));
});
elements.profileForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const profile = Object.fromEntries(new FormData(elements.profileForm).entries());
  try {
    const result = await api("/api/profile", {
      method: "POST",
      body: JSON.stringify({ profile }),
    });
    elements.profileStatus.textContent = "Profile saved.";
    renderMiniInspector({
      profile: result.profile,
      profile_included: PROFILE_FIELDS.some((field) => result.profile[field]),
      included_message_count: 0,
      current_question: "",
      components: ["System instructions", ...(PROFILE_FIELDS.some((field) => result.profile[field]) ? ["User profile"] : []), "Current user question"],
      approximate_context_characters: 0,
    });
    showToast("Your profile is saved locally.", true);
  } catch (error) {
    elements.profileStatus.textContent = "";
    showToast(error.message);
  }
});
document.querySelector("#clear-conversation").addEventListener("click", clearConversation);
document.querySelector("#memory-clear").addEventListener("click", clearConversation);

Promise.all([loadHistory(), loadProfile(), loadInspector()]).catch((error) => showToast(error.message));
