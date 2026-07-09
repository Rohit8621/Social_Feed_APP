const API_BASE = "http://127.0.0.1:8000";

const els = {
  // Auth
  email: document.getElementById("email"),
  password: document.getElementById("password"),
  btnLogin: document.getElementById("btnLogin"),
  btnSignup: document.getElementById("btnSignup"),
  authMsg: document.getElementById("authMsg"),

  // Home
  btnLogout: document.getElementById("btnLogout"),
  screenAuth: document.getElementById("screenAuth"),
  screenHome: document.getElementById("screenHome"),
  feedMsg: document.getElementById("feedMsg"),
  feed: document.getElementById("feed"),
};

function setMsg(el, text, type) {
  if (!el) return;
  el.textContent = text || "";
  el.classList.remove("error", "ok");
  if (type) el.classList.add(type);
}

function getToken() {
  return localStorage.getItem("token");
}

function setToken(token) {
  if (token) localStorage.setItem("token", token);
  else localStorage.removeItem("token");
}

function authHeaders() {
  const token = getToken();
  if (!token) return {};
  return { Authorization: `Bearer ${token}` };
}

function showAuth() {
  els.screenAuth.style.display = "block";
  els.screenHome.style.display = "none";
}

function showHome() {
  els.screenAuth.style.display = "none";
  els.screenHome.style.display = "block";
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "<")
    .replaceAll(">", ">")
    .replaceAll('"', """)
    .replaceAll("'", "&#039;");
}

function renderPost(post) {
  const media = post.file_type === "video"
    ? `<video controls src="${post.url}"></video>`
    : `<img src="${post.url}" alt="post" />`;

  return `
    <div class="post">
      <div class="meta">
        <div class="who">${escapeHtml(post.email || "User")}</div>
        <div class="time">${new Date(post.created_at).toLocaleString()}</div>
      </div>
      <div class="caption">${escapeHtml(post.caption || "")}</div>
      <div class="media">${media}</div>
    </div>
  `;
}

async function fetchFeed() {
  setMsg(els.feedMsg, "", null);
  els.feed.innerHTML = "";

  try {
    const res = await fetch(`${API_BASE}/feed`, {
      method: "GET",
      headers: { ...authHeaders() },
    });

    if (!res.ok) {
      const t = await res.text();
      throw new Error(t || `HTTP ${res.status}`);
    }

    const data = await res.json();
    const posts = data.posts || [];
    els.feed.innerHTML = posts.map(renderPost).join("");
  } catch (err) {
    setMsg(els.feedMsg, err.message || String(err), "error");
  }
}

async function handleLogin() {
  setMsg(els.authMsg, "Logging in...", null);

  const email = els.email?.value;
  const password = els.password?.value;

  const res = await fetch(`${API_BASE}/auth/jwt/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ email, password }).toString(),
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || data.message || `HTTP ${res.status}`);
  }

  const token = data.access_token || data.token || data.jwt || data.accessToken;
  if (!token) throw new Error("No access token returned by backend.");

  setToken(token);
  setMsg(els.authMsg, "Login successful", "ok");
  showHome();
  await fetchFeed();
}

async function handleSignup() {
  setMsg(els.authMsg, "Signing up...", null);

  const email = els.email?.value;
  const password = els.password?.value;

  const res = await fetch(`${API_BASE}/auth`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ email, password }).toString(),
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || data.message || `HTTP ${res.status}`);
  }

  setMsg(els.authMsg, "Signup successful. Please login.", "ok");
}

els.btnLogin?.addEventListener("click", async () => {
  try {
    await handleLogin();
  } catch (err) {
    setMsg(els.authMsg, err.message || String(err), "error");
  }
});

els.btnSignup?.addEventListener("click", async () => {
  try {
    await handleSignup();
  } catch (err) {
    setMsg(els.authMsg, err.message || String(err), "error");
  }
});

els.btnLogout?.addEventListener("click", () => {
  setToken(null);
  els.feed.innerHTML = "";
  setMsg(els.feedMsg, "", null);
  setMsg(els.authMsg, "Logged out", null);
  showAuth();
});

(() => {
  const token = getToken();
  if (token) {
    showHome();
    fetchFeed();
  } else {
    showAuth();
  }
})();

