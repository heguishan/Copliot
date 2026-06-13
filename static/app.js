const state = {
  token: localStorage.getItem("copliot_token") || "",
  username: localStorage.getItem("copliot_username") || "",
  mode: "simple",
  busy: false,
  currentTaskId: "",
  conversationId: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
  messages: [],
  deliveredTaskIds: new Set(),
  taskPollTimers: new Map(),
  pendingPlan: null,
};

const $ = (id) => document.getElementById(id);

function show(target, data) {
  target.textContent = typeof data === "string" ? data : JSON.stringify(data, null, 2);
}

function formatApiError(error) {
  const payload = error?.data;
  const apiError = payload?.error || payload;
  if (apiError && typeof apiError === "object") {
    const message = apiError.message || payload?.message || error.message || "Request failed";
    const code = apiError.code ? ` [${apiError.code}]` : "";
    const requestId = apiError.request_id ? ` (request_id: ${apiError.request_id})` : "";
    return `${message}${code}${requestId}`;
  }
  if (typeof payload === "string") return payload;
  return error?.message || "Request failed";
}

function getTaskPhase(task) {
  if (!task) return "";
  if (task.status === -1) return "完成";
  if (task.status === 0) return "初始化";
  if (String(task.systemOutput || "").includes("已处理完成子任务") || task.status > 1) {
    return "子任务进行";
  }
  return "任务拆分";
}

function showTaskStatus(data) {
  const phase = getTaskPhase(data?.task);
  show($("taskOutput"), phase || "");
}

function appendTerminal(title, data) {
  const current = $("resultOutput").textContent.trim();
  const body = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  const next = `[${new Date().toLocaleTimeString()}] ${title}\n${body}`;
  $("resultOutput").textContent = current ? `${next}\n\n${current}` : next;
}

function setBusy(isBusy) {
  state.busy = isBusy;
  for (const button of document.querySelectorAll("button")) {
    button.disabled = isBusy;
  }
}

function setLoginState() {
  const loggedIn = Boolean(state.token);
  $("loginState").textContent = loggedIn ? "已登录" : "未登录";
  $("loginState").className = loggedIn ? "badge ok" : "badge muted";
  $("loginForm").classList.toggle("hidden", loggedIn);
  $("loggedInPanel").classList.toggle("hidden", !loggedIn);
  $("currentUser").textContent = state.username || "-";
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (options.body && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(path, { ...options, headers });
  const text = await response.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = text;
  }

  if (!response.ok) {
    const error = new Error(`HTTP ${response.status}`);
    error.data = data;
    throw error;
  }

  return data;
}

async function withBusy(work) {
  if (state.busy) return;
  setBusy(true);
  try {
    await work();
  } finally {
    setBusy(false);
  }
}

async function login() {
  await withBusy(async () => {
    try {
      const username = $("username").value.trim();
      const data = await api("/login_user", {
        method: "POST",
        body: JSON.stringify({ username, password: $("password").value }),
      });
      state.token = data?.auth_data?.token?.access_token || "";
      state.username = username;
      localStorage.setItem("copliot_token", state.token);
      localStorage.setItem("copliot_username", state.username);
      setLoginState();
      show($("authOutput"), "登录成功");
      appendTerminal("Login", { username, token_type: data?.auth_data?.token?.token_type });
      await loadTools();
    } catch (error) {
      const formatted = formatApiError(error);
      show($("authOutput"), formatted);
      appendTerminal("Login failed", formatted);
    }
  });
}

async function register() {
  await withBusy(async () => {
    try {
      const username = $("username").value.trim();
      const password = $("password").value;
      const data = await api("/register_user", {
        method: "POST",
        body: JSON.stringify({ username, password, confirm: password }),
      });
      show($("authOutput"), data);
      appendTerminal("Register", data);
    } catch (error) {
      const formatted = formatApiError(error);
      show($("authOutput"), formatted);
      appendTerminal("Register failed", formatted);
    }
  });
}

function logout() {
  state.token = "";
  state.username = "";
  localStorage.removeItem("copliot_token");
  localStorage.removeItem("copliot_username");
  setLoginState();
  show($("authOutput"), "已退出");
  appendTerminal("Logout", "current user logged out");
}

function switchAccount() {
  logout();
  $("username").focus();
}

function renderTools(tools) {
  const list = $("toolsList");
  list.innerHTML = "";

  if (!tools.length) {
    list.innerHTML = '<article class="tool-card"><h3>暂无工具</h3><p>请上传 OpenAPI JSON 或导入示例工具。</p></article>';
    return;
  }

  for (const tool of tools) {
    const card = document.createElement("article");
    card.className = "tool-card";
    card.innerHTML = `
      <h3>${tool.index || ""}. ${escapeHtml(tool.name || "未命名工具")}</h3>
      <p>${escapeHtml(tool.description || "")}</p>
      <div class="tool-meta">
        <span>ID: ${escapeHtml(String(tool.key ?? ""))}</span>
        <span>${escapeHtml((tool.method || "").toUpperCase())}</span>
      </div>
    `;
    list.appendChild(card);
  }
}

async function loadTools() {
  try {
    const data = await api("/get_all_tools");
    renderTools(data.results || []);
    appendTerminal("Tools loaded", { count: (data.results || []).length });
  } catch (error) {
    const formatted = formatApiError(error);
    appendTerminal("Tools failed", formatted);
  }
}

async function refreshTools() {
  await withBusy(loadTools);
}

async function uploadToolFile(file) {
  if (!file) return;
  await withBusy(async () => {
    const form = new FormData();
    form.append("file", file);

    try {
      const data = await api("/upload_tool", { method: "POST", body: form });
      appendTerminal("Upload", data);
      await loadTools();
    } catch (error) {
      const formatted = formatApiError(error);
      appendTerminal("Upload failed", formatted);
    } finally {
      $("toolFile").value = "";
    }
  });
}

function contextMessages() {
  const limit = Number($("contextNumber").value || 6);
  return state.messages
    .filter((message) => message.role === "user" || message.role === "assistant")
    .slice(-limit)
    .map((message) => ({ role: message.role, content: message.content }));
}

function addMessage(role, content) {
  state.messages.push({ role, content, time: new Date().toLocaleTimeString() });
  renderConversation();
}

function renderConversation() {
  const list = $("conversationList");
  list.innerHTML = "";

  if (!state.messages.length) {
    return;
  }

  for (const message of state.messages) {
    if (message.role !== "user" && message.role !== "assistant") continue;
    const node = document.createElement("div");
    node.className = `message ${message.role}`;
    node.innerHTML = `<div>${escapeHtml(message.content)}</div>`;
    list.appendChild(node);
  }
  list.scrollTop = list.scrollHeight;
}

function appendCompletedTaskAnswer(task) {
  if (!task || task.status !== -1 || state.deliveredTaskIds.has(task.task_id)) return;

  state.deliveredTaskIds.add(task.task_id);
  if (task.systemOutput) {
    const parsed = parseJsonObject(task.systemOutput);
    if (parsed?.selection_required) {
      state.pendingPlan = parsed;
      renderPlanSelection(parsed);
      addMessage("assistant", "已生成工具 Plan，请选择每一步的候选后确认。");
      return;
    }
    hidePlanSelection();
    addMessage("assistant", task.systemOutput);
  }
}

function stopTaskMonitor(taskId) {
  if (taskId) {
    const timer = state.taskPollTimers.get(taskId);
    if (timer) clearTimeout(timer);
    state.taskPollTimers.delete(taskId);
    return;
  }

  for (const timer of state.taskPollTimers.values()) {
    clearTimeout(timer);
  }
  state.taskPollTimers.clear();
}

function startTaskMonitor(taskId) {
  stopTaskMonitor(taskId);

  const tick = async () => {
    if (!taskId || state.deliveredTaskIds.has(taskId)) return;
    const task = await pollTask(false, { silentErrors: true, taskId });
    if (task?.status === -1) {
      stopTaskMonitor(taskId);
      return;
    }
    state.taskPollTimers.set(taskId, setTimeout(tick, 2000));
  };

  state.taskPollTimers.set(taskId, setTimeout(tick, 2000));
}

async function submitTask() {
  await withBusy(async () => {
    const query = $("queryInput").value.trim();
    if (!query) return;

    const contexts = $("useContext").checked ? contextMessages() : [];
    hidePlanSelection();
    addMessage("user", query);
    $("queryInput").value = "";

    try {
      const data = await api("/api_planning", {
        method: "POST",
        body: JSON.stringify({
          query,
          contexts,
          mode: state.mode,
          agents: ["codex", "claude-code"],
          isCopilot: state.mode === "planning",
          isContext: $("useContext").checked,
          contextNumber: Number($("contextNumber").value || 6),
        }),
      });

      if (data.task_id) {
        state.currentTaskId = data.task_id;
        $("taskIdInput").value = data.task_id;
        show($("taskOutput"), "初始化");
        appendTerminal("Task submitted", data);
        const task = await pollTask(false, { silentErrors: true, taskId: data.task_id });
        if (task?.status !== -1) startTaskMonitor(data.task_id);
      } else {
        addMessage("assistant", JSON.stringify(data, null, 2));
        appendTerminal("Immediate result", data);
      }
    } catch (error) {
      const formatted = formatApiError(error);
      addMessage("assistant", formatted);
      appendTerminal("Task failed", formatted);
    }
  });
}

async function pollTask(showBusy = true, options = {}) {
  const work = async () => {
    const taskId = options.taskId || $("taskIdInput").value.trim();
    if (!taskId) {
      show($("taskOutput"), "");
      return null;
    }

    try {
      const data = await api("/api_task_status", {
        method: "POST",
        body: JSON.stringify({ task_id: taskId }),
      });
      showTaskStatus(data);
      appendTerminal("Task status", data);

      const task = data.task;
      appendCompletedTaskAnswer(task);
      return task;
    } catch (error) {
      if (!options.silentErrors) show($("taskOutput"), "");
      const formatted = formatApiError(error);
      appendTerminal("Task status failed", formatted);
      return null;
    }
  };

  if (showBusy) {
    let result = null;
    await withBusy(async () => {
      result = await work();
    });
    return result;
  } else {
    return work();
  }
}

function renderPlanSelection(plan) {
  const panel = $("planSelectionPanel");
  const list = $("planSelectionList");
  list.innerHTML = "";

  const steps = (plan.plan || []).filter((step) => (step.candidates || []).length);
  if (!steps.length) {
    hidePlanSelection();
    return;
  }

  for (const step of steps) {
    const section = document.createElement("section");
    section.className = "plan-step";
    const options = step.candidates.map((candidate, index) => {
      const inputId = `${escapeAttr(step.id)}-${escapeAttr(candidate.id)}`;
      const badgeClass = candidate.requires_install ? "candidate-badge download" : "candidate-badge local";
      const installHint = candidate.requires_install ? "需要下载" : "本地";
      return `
        <label class="candidate-option" for="${inputId}">
          <input id="${inputId}" type="radio" name="plan-${escapeAttr(step.id)}" value="${escapeAttr(candidate.id)}" ${index === 0 ? "checked" : ""}>
          <span>
            <strong>${escapeHtml(candidate.name || "未命名候选")}</strong>
            <span class="${badgeClass}">${installHint}</span>
            <small>${escapeHtml(candidate.description || candidate.package || "")}</small>
          </span>
        </label>
      `;
    }).join("");
    section.innerHTML = `
      <h3>${step.order || ""}. ${escapeHtml(step.sub_question || step.step || "步骤")}</h3>
      <p>${escapeHtml(step.description || "")}</p>
      <div class="candidate-list">${options}</div>
    `;
    list.appendChild(section);
  }
  panel.classList.remove("hidden");
}

function hidePlanSelection() {
  state.pendingPlan = null;
  $("planSelectionPanel").classList.add("hidden");
  $("planSelectionList").innerHTML = "";
}

function collectPlanSelections() {
  if (!state.pendingPlan) return [];
  return (state.pendingPlan.plan || []).map((step) => {
    const checked = document.querySelector(`input[name="plan-${cssEscape(step.id)}"]:checked`);
    return checked ? { step_id: step.id, candidate_id: checked.value } : null;
  }).filter(Boolean);
}

async function confirmPlanSelection() {
  if (!state.pendingPlan) return;
  await withBusy(async () => {
    try {
      const result = await api("/api_planning/confirm", {
        method: "POST",
        body: JSON.stringify({
          draft_plan: state.pendingPlan,
          selections: collectPlanSelections(),
          agents: ["codex", "claude-code"],
        }),
      });
      hidePlanSelection();
      const chatResponse = result.chat_response || JSON.stringify(result, null, 2);
      addMessage("assistant", chatResponse);
      appendTerminal("Plan confirmed", result);
    } catch (error) {
      const formatted = formatApiError(error);
      appendTerminal("Plan confirmation failed", formatted);
    }
  });
}

async function clearIncompleteTasks() {
  await withBusy(async () => {
    try {
      const result = await api("/clear_incomplete_tasks", {
        method: "POST",
        body: JSON.stringify({}),
      });
      stopTaskMonitor();
      state.currentTaskId = "";
      state.deliveredTaskIds.clear();
      hidePlanSelection();
      $("taskIdInput").value = "";
      show($("taskOutput"), result.message || "已清除未完成任务");
      appendTerminal("Incomplete tasks cleared", result);
    } catch (error) {
      const formatted = formatApiError(error);
      appendTerminal("Clear incomplete tasks failed", formatted);
    }
  });
}

async function healthCheck() {
  await withBusy(async () => {
    try {
      const data = await api("/health");
      appendTerminal("Health", data);
    } catch (error) {
      const formatted = formatApiError(error);
      appendTerminal("Health degraded", formatted);
    }
  });
}

async function syncTools(rebuild = false) {
  await withBusy(async () => {
    try {
      const data = await api("/sync_tools_index", {
        method: "POST",
        body: JSON.stringify({ rebuild }),
      });
      appendTerminal(rebuild ? "Index rebuilt" : "Index sync check", data);
      await loadTools();
    } catch (error) {
      const formatted = formatApiError(error);
      appendTerminal(rebuild ? "Index rebuild failed" : "Index sync mismatch", formatted);
    }
  });
}

function newConversation() {
  state.conversationId = crypto.randomUUID ? crypto.randomUUID() : String(Date.now());
  state.messages = [];
  state.currentTaskId = "";
  state.deliveredTaskIds.clear();
  stopTaskMonitor();
  hidePlanSelection();
  $("taskIdInput").value = "";
  $("taskOutput").textContent = "";
  renderConversation();
  appendTerminal("New conversation", { conversationId: state.conversationId });
}

function setMode(mode) {
  state.mode = mode;
  $("simpleModeBtn").classList.toggle("active", mode === "simple");
  $("planningModeBtn").classList.toggle("active", mode === "planning");
}

function scrollTools(delta) {
  $("toolsList").scrollBy({ left: delta, behavior: "smooth" });
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  }[char]));
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/`/g, "&#096;");
}

function cssEscape(value) {
  if (window.CSS?.escape) return CSS.escape(value);
  return String(value).replace(/[^a-zA-Z0-9_-]/g, "\\$&");
}

function parseJsonObject(value) {
  if (typeof value !== "string") return null;
  try {
    const parsed = JSON.parse(value);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

$("loginBtn").addEventListener("click", login);
$("registerBtn").addEventListener("click", register);
$("logoutBtn").addEventListener("click", logout);
$("switchAccountBtn").addEventListener("click", switchAccount);
$("refreshToolsBtn").addEventListener("click", refreshTools);
$("toolFile").addEventListener("change", (event) => uploadToolFile(event.target.files[0]));
$("submitTaskBtn").addEventListener("click", submitTask);
$("pollTaskBtn").addEventListener("click", () => pollTask(true));
$("clearTasksBtn").addEventListener("click", clearIncompleteTasks);
$("confirmPlanBtn").addEventListener("click", confirmPlanSelection);
$("clearOutputBtn").addEventListener("click", () => show($("resultOutput"), ""));
$("simpleModeBtn").addEventListener("click", () => setMode("simple"));
$("planningModeBtn").addEventListener("click", () => setMode("planning"));
$("healthBtn").addEventListener("click", healthCheck);
$("syncToolsBtn").addEventListener("click", () => syncTools(false));
$("rebuildToolsBtn").addEventListener("click", () => syncTools(true));
$("newConversationBtn").addEventListener("click", newConversation);
$("toolsPrevBtn").addEventListener("click", () => scrollTools(-280));
$("toolsNextBtn").addEventListener("click", () => scrollTools(280));
$("queryInput").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    submitTask();
  }
});

setLoginState();
renderConversation();
healthCheck();
if (state.token) loadTools();
