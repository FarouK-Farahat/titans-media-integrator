// Frontend: talks ONLY to our own backend (/api/...), never directly to Bluesky/Mastodon.
// Flow: user clicks Refresh -> POST /api/refresh (backend fetches + saves to DB)
//       -> GET /api/posts (backend reads DB) -> we draw the cards.

const $ = (sel) => document.querySelector(sel);
const NAMES = { bluesky: "Bluesky", mastodon: "Mastodon" };

// ---------- talking to the backend, with error handling ----------
async function api(path, options = {}) {
  let res;
  try {
    res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch {
    // fetch() itself failed: our server is down or there is no connection
    throw new Error("Can't reach the app server. Is it running? Check your connection.");
  }
  let data = null;
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (HTTP ${res.status})`);
  return data;
}

function showMessage(text, kind = "info", sticky = false) {
  const div = document.createElement("div");
  div.className = `msg ${kind}`;
  div.textContent = text;
  $("#messages").prepend(div);
  if (!sticky) setTimeout(() => div.remove(), 7000);
}

// ---------- accounts ----------
async function loadStatus() {
  const s = await api("/api/status");
  $("#mock-badge").hidden = !s.mock_mode;
  if (!$("#masto-instance").value) $("#masto-instance").value = s.default_mastodon_instance;
  setAccount("bsky", s.accounts.bluesky);
  setAccount("masto", s.accounts.mastodon);
  const counts = Object.entries(s.stored_posts).map(([p, n]) => `${NAMES[p]}: ${n}`).join(" · ");
  $("#stats").textContent = `Saved in database: ${counts || "no posts yet"}`;
  return s;
}

function setAccount(prefix, handle) {
  $(`#${prefix}-who`).textContent = handle ? `@${handle}` : "not logged in";
  $(`#${prefix}-form`).hidden = !!handle;
  $(`#${prefix}-logout`).hidden = !handle;
}

$("#bsky-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = e.submitter; btn.disabled = true;
  try {
    const r = await api("/api/login/bluesky", {
      method: "POST",
      body: JSON.stringify({ handle: $("#bsky-handle").value, app_password: $("#bsky-pass").value }),
    });
    $("#bsky-pass").value = "";            // don't keep the password on the page
    showMessage(`Logged in to Bluesky as @${r.handle}`, "ok");
    await loadStatus();
    await refreshFeed();
  } catch (err) {
    showMessage(`Bluesky: ${err.message}`, "error");
  } finally { btn.disabled = false; }
});

$("#masto-form").addEventListener("submit", (e) => {
  e.preventDefault();
  // Full-page redirect: the backend sends us to the Mastodon login page (OAuth)
  location.href = "/auth/mastodon/start?instance=" + encodeURIComponent($("#masto-instance").value);
});

for (const [prefix, platform] of [["bsky", "bluesky"], ["masto", "mastodon"]]) {
  $(`#${prefix}-logout`).addEventListener("click", async () => {
    await api(`/api/logout/${platform}`, { method: "POST" }).catch((e) => showMessage(e.message, "error"));
    loadStatus();
  });
}

// ---------- refresh ----------
async function refreshFeed() {
  const btn = $("#refresh");
  btn.disabled = true; btn.textContent = "Refreshing…";
  try {
    const report = await api("/api/refresh", { method: "POST" });
    for (const [platform, r] of Object.entries(report)) {
      if (r.ok) showMessage(`${NAMES[platform]}: ${r.new} new post(s), ${r.updated} already saved (updated).`, "ok");
      else showMessage(`${NAMES[platform]}: ${r.error} Showing saved posts instead.`, "error", true);
    }
  } catch (err) {
    showMessage(err.message, "error");
  } finally {
    btn.disabled = false; btn.textContent = "⟳ Refresh feed";
  }
  await Promise.all([loadAuthors(), loadFeed(), loadStatus()]).catch((e) => showMessage(e.message, "error"));
}
$("#refresh").addEventListener("click", () => { $("#messages").innerHTML = ""; refreshFeed(); });

// ---------- filters ----------
async function loadAuthors() {
  const authors = await api("/api/authors");
  const sel = $("#f-author"), keep = sel.value;
  sel.innerHTML = '<option value="">All authors</option>';
  for (const a of authors) {
    const opt = document.createElement("option");
    opt.value = a.author_handle;
    opt.textContent = `${a.author_name || a.author_handle} (${NAMES[a.platform]}, ${a.posts})`;
    sel.append(opt);
  }
  sel.value = keep;
}

function filterQuery() {
  const q = new URLSearchParams();
  document.querySelectorAll(".pf:checked").forEach((c) => q.append("platform", c.value));
  if ($("#f-author").value) q.set("author", $("#f-author").value);
  if ($("#f-from").value) q.set("date_from", $("#f-from").value);
  if ($("#f-to").value) q.set("date_to", $("#f-to").value);
  return q.toString();
}

document.querySelectorAll(".pf, #f-author, #f-from, #f-to").forEach((el) =>
  el.addEventListener("change", () => loadFeed().catch((e) => showMessage(e.message, "error"))));
$("#f-clear").addEventListener("click", () => {
  document.querySelectorAll(".pf").forEach((c) => (c.checked = true));
  $("#f-author").value = $("#f-from").value = $("#f-to").value = "";
  loadFeed();
});

// ---------- drawing the feed ----------
async function loadFeed() {
  const feed = $("#feed");
  if (!document.querySelectorAll(".pf:checked").length) {
    feed.innerHTML = '<p class="empty">Tick at least one platform.</p>';
    return;
  }
  const posts = await api("/api/posts?" + filterQuery());
  feed.innerHTML = "";
  if (!posts.length) {
    feed.innerHTML = '<p class="empty">No posts yet. Log in and press Refresh (or loosen the filters).</p>';
    return;
  }
  for (const p of posts) feed.append(renderPost(p));
}

function renderPost(p) {
  const node = $("#post-tpl").content.firstElementChild.cloneNode(true);
  node.classList.add(p.platform);
  node.querySelector(".badge").classList.add(p.platform);
  node.querySelector(".badge").textContent = NAMES[p.platform];
  const av = node.querySelector(".avatar");
  const BLANK = "data:image/gif;base64,R0lGODlhAQABAAAAACw=";   // 1px transparent -> grey circle shows
  av.onerror = () => { av.onerror = null; av.src = BLANK; };
  av.src = p.author_avatar || BLANK;
  node.querySelector(".name").textContent = p.author_name || p.author_handle;   // textContent = safe, no HTML injection
  node.querySelector(".handle").textContent = "@" + p.author_handle;
  node.querySelector(".text").textContent = p.content;
  const t = new Date(p.created_at);
  node.querySelector("time").textContent = t.toLocaleString();
  node.querySelector("time").dateTime = p.created_at;
  node.querySelector(".counts").textContent = `♥ ${p.likes}  ⟲ ${p.reposts}`;
  node.querySelector(".open").href = p.url;
  const box = node.querySelector(".media");
  for (const m of p.media) box.append(renderMedia(m));
  return node;
}

function broken(text) {
  const d = document.createElement("div");
  d.className = "broken"; d.textContent = text;
  return d;
}

function renderMedia(m) {
  if (m.type === "image") {
    const img = document.createElement("img");
    img.src = m.url; img.alt = m.alt || ""; img.loading = "lazy";
    img.onerror = () => img.replaceWith(broken("Image unavailable"));
    return img;
  }
  if (m.type === "video" || m.type === "gif") {
    const v = document.createElement("video");
    v.controls = m.type === "video";
    if (m.type === "gif") { v.autoplay = v.loop = v.muted = true; v.playsInline = true; }
    v.preload = "metadata";
    if (m.preview_url) v.poster = m.preview_url;
    if (m.url.includes(".m3u8") && window.Hls && Hls.isSupported()) {
      const hls = new Hls();                       // Bluesky HLS stream
      hls.loadSource(m.url); hls.attachMedia(v);
      hls.on(Hls.Events.ERROR, (_, d) => { if (d.fatal) v.replaceWith(broken("Video unavailable")); });
    } else {
      v.src = m.url;                               // Mastodon mp4 (or Safari native HLS)
      v.onerror = () => v.replaceWith(broken("Video unavailable"));
    }
    return v;
  }
  // link preview card
  const a = document.createElement("a");
  a.className = "linkcard"; a.href = m.url; a.target = "_blank"; a.rel = "noopener";
  if (m.preview_url) { const i = document.createElement("img"); i.src = m.preview_url; i.alt = ""; i.onerror = () => i.remove(); a.append(i); }
  const s = document.createElement("span"); s.textContent = m.alt || m.url; a.append(s);
  return a;
}

// ---------- internet connection on/off ----------
window.addEventListener("offline", () => showMessage("You are offline. Showing saved posts; Refresh will fail until you reconnect.", "error", true));
window.addEventListener("online", () => showMessage("Back online. Press Refresh to get new posts.", "ok"));

// ---------- start ----------
(async function start() {
  const params = new URLSearchParams(location.search);
  if (params.get("error")) showMessage(params.get("error"), "error", true);
  if (params.get("login") === "mastodon") showMessage("Logged in to Mastodon.", "ok");
  if (params.toString()) history.replaceState(null, "", "/");   // tidy the address bar
  try {
    await loadStatus();
    await Promise.all([loadAuthors(), loadFeed()]);   // show saved posts straight away
    if (params.get("login")) refreshFeed();
  } catch (err) {
    showMessage(err.message, "error", true);
  }
})();
