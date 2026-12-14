/* SYNAX Social Studio Pro — Frontend Controller */
const STATE = {
  platforms: [],
  accounts: [],
  publications: [],
  media: [],
  audits: [],
  analytics: null,
  automations: { rules: [], logs: [], webhook_url: "", verify_token: "" },
  biolinks: [],
  activeTab: "overview",
  queueFilter: "all",
  modalPlatform: null,
};

const PLATFORM_ICONS = {
  instagram: { abbr: "IG", bg: "linear-gradient(135deg,#f58529,#dd2a7b,#8134af)" },
  facebook:  { abbr: "f",  bg: "linear-gradient(135deg,#1877f2,#0d5bd9)" },
  tiktok:    { abbr: "TT", bg: "linear-gradient(135deg,#111,#fe2c55 55%,#25f4ee)" },
  youtube:   { abbr: "YT", bg: "linear-gradient(135deg,#ff0000,#b91c1c)" },
  x:         { abbr: "𝕏",  bg: "linear-gradient(135deg,#1f2937,#000)" },
  linkedin:  { abbr: "in", bg: "linear-gradient(135deg,#0a66c2,#004182)" },
};

const STATE_LABELS = {
  draft: ["Taslak", "info"],
  awaiting_approval: ["Onay Bekliyor", "warn"],
  scheduled: ["Zamanlandı", "ok"],
  preparing: ["Hazırlanıyor", "info"],
  publishing: ["Yayımlanıyor", "info"],
  published: ["Yayımlandı", "ok"],
  external_active: ["Dış Kaynak Aktif", "warn"],
  failed: ["Başarısız", "err"],
  uncertain: ["Kontrol Gerekli", "err"],
  needs_user_action: ["Kullanıcı İşlemi", "warn"],
  cancelled: ["İptal Edildi", "err"],
};

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toast(msg, isErr = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast show" + (isErr ? " err" : "");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => { el.className = "toast"; }, 4200);
}

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  let data = {};
  try { data = await r.json(); } catch (_) {}
  if (!r.ok) {
    const err = new Error(data.error || `HTTP ${r.status}`);
    err.status = r.status;
    throw err;
  }
  return data;
}

async function doLogin() {
  const key = document.getElementById("keyInput").value.trim();
  const msg = document.getElementById("authMsg");
  if (!key) { msg.textContent = "Lütfen erişim anahtarını girin."; return; }
  try {
    await api("/api/v1/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key }),
    });
    msg.textContent = "";
    document.getElementById("keyInput").value = "";
    await refreshAll();
    toast("SYNAX Social Studio oturumu açıldı.");
  } catch (e) {
    msg.textContent = "⚠ " + e.message;
  }
}

async function doLogout() {
  try { await api("/api/v1/auth/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); } catch (_) {}
  document.getElementById("appShell").classList.add("hidden");
  document.getElementById("authGate").classList.remove("hidden");
  toast("Oturum kapatıldı.");
}

function switchTab(tab) {
  STATE.activeTab = tab;
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.add("hidden"));
  const target = document.getElementById("tab-" + tab);
  if (target) target.classList.remove("hidden");
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
}

async function refreshAll() {
  try {
    const [cal, plats, med, an, auto, bio] = await Promise.all([
      api("/api/v1/calendar"),
      api("/api/v1/platforms"),
      api("/api/v1/media"),
      api("/api/v1/analytics"),
      api("/api/v1/automations"),
      api("/api/v1/biolinks"),
    ]);
    STATE.accounts = cal.accounts || [];
    STATE.publications = cal.publications || [];
    STATE.audits = cal.audit_events || [];
    STATE.platforms = plats.platforms || [];
    STATE.media = med.media || [];
    STATE.analytics = an;
    STATE.automations = auto || { rules: [], logs: [] };
    STATE.biolinks = (bio && bio.biolinks) || [];

    document.getElementById("authGate").classList.add("hidden");
    document.getElementById("appShell").classList.remove("hidden");

    renderBadges();
    renderOverview();
    renderAutopilot();
    renderManychat();
    renderPlatforms();
    renderComposerSelectors();
    renderQueue();
    renderMedia();
    renderAnalytics();
  } catch (e) {
    if (e.status === 401) {
      document.getElementById("appShell").classList.add("hidden");
      document.getElementById("authGate").classList.remove("hidden");
    } else {
      toast("Veri yükleme hatası: " + e.message, true);
    }
  }
}

function renderBadges() {
  const connected = STATE.accounts.filter(a => a.status === "connected" && a.health_status === "healthy").length;
  document.getElementById("badgeConnected").textContent = connected;
  document.getElementById("badgeQueue").textContent = STATE.publications.length;
  document.getElementById("badgeMedia").textContent = STATE.media.length;
  const activeRules = (STATE.automations.rules || []).filter(r => r.is_active).length;
  const ba = document.getElementById("badgeAuto");
  if (ba) ba.textContent = activeRules;
}

/* Auto-Pilot & SmartLinks */
function renderAutopilot() {
  const opts = STATE.accounts.map(a =>
    `<option value="${esc(a.id)}">@${esc(a.handle)} (${esc(a.platform)}${a.status === "connected" ? " · ✓ Bağlı" : " · Taslak Hazır"})</option>`
  ).join("") || `<option value="">Hesap yok</option>`;
  ["apAccount", "mcAccount", "simAccount"].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    const prev = el.value;
    el.innerHTML = opts;
    if (prev && [...el.options].some(o => o.value === prev)) el.value = prev;
  });

  const bioEl = document.getElementById("bioLinksList");
  if (bioEl) {
    bioEl.innerHTML = STATE.biolinks.length
      ? STATE.biolinks.map(b => `<div class="acc-chip">
          <div>
            <strong>${esc(b.title)}</strong>
            <div class="muted">${esc(b.subtitle)}</div>
          </div>
          <a class="btn btn-sec btn-sm" href="${esc(b.public_url)}" target="_blank" rel="noopener">↗ ${esc(b.public_url.replace("https://", ""))}</a>
        </div>`).join("")
      : `<div class="muted">Bio sayfası henüz yok.</div>`;
  }
}

async function runAutopilot() {
  const social_account_id = document.getElementById("apAccount").value;
  const days = parseInt(document.getElementById("apDays").value, 10) || 7;
  const custom_topic = document.getElementById("apTopic").value.trim();
  if (!social_account_id) { toast("Hedef hesap seçin.", true); return; }
  const btn = document.getElementById("apGenBtn");
  btn.disabled = true;
  btn.textContent = "⏳ Görseller ve içerikler üretiliyor…";
  try {
    const res = await api("/api/v1/autopilot/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ social_account_id, days, custom_topic }),
    });
    document.getElementById("apTopic").value = "";
    await refreshAll();
    toast(`✓ @${res.handle} için ${res.created_count} adet 1080×1080 görsel + Türkçe Instagram gönderisi üretildi!`);
    switchTab("queue");
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "⚡ Otomatik İçerik + Görsel Üret";
  }
}

async function approveAllDrafts() {
  try {
    const res = await api("/api/v1/publications/approve-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    await refreshAll();
    if (res.approved_count > 0) {
      toast(`✅ ${res.approved_count} gönderi onaylandı ve zamanlandı!`);
    } else if (res.failed && res.failed.length) {
      toast(`⚠ Onay için önce Hesap Bağlantıları'ndan Instagram OAuth bağlayın (${res.failed[0].error}).`, true);
    } else {
      toast("Onay bekleyen taslak bulunmuyor.");
    }
  } catch (e) {
    toast(e.message, true);
  }
}

/* ManyChat Comment-to-DM */
function renderManychat() {
  const wh = document.getElementById("mcWebhookUrl");
  const vt = document.getElementById("mcVerifyToken");
  if (wh && STATE.automations.webhook_url) wh.textContent = STATE.automations.webhook_url;
  if (vt && STATE.automations.verify_token) vt.textContent = STATE.automations.verify_token;

  const listEl = document.getElementById("mcRulesList");
  if (!listEl) return;
  const rules = STATE.automations.rules || [];
  if (!rules.length) {
    listEl.innerHTML = `<div class="muted">Henüz otomasyon kuralı yok.</div>`;
    return;
  }
  listEl.innerHTML = rules.map(r => `<div class="pub-item">
    <div class="pub-top">
      <div>
        <strong>${esc(r.name)}</strong>
        <span class="pill info">@${esc(r.handle)}</span>
        <span class="pill ${r.is_active ? "ok" : "warn"}">${r.is_active ? "✓ Aktif" : "Pasif"}</span>
      </div>
      <span class="muted">Tetiklenme: <strong>${r.trigger_count || 0}</strong></span>
    </div>
    <div class="cap-list">${(r.keywords || []).map(k => `<span class="cap">🔑 ${esc(k)}</span>`).join("")}</div>
    <div class="muted"><strong>Yorum Yanıtı:</strong> ${esc(r.public_reply_text || "—")}</div>
    <div style="color:#1e293b;font-size:12.5px;"><strong>Özel DM:</strong> ${esc(r.dm_message_text)} ${r.dm_cta_url ? `→ <code>${esc(r.dm_cta_url)}</code>` : ""}</div>
    <div class="pub-actions">
      <button class="btn-sec btn-sm" onclick="toggleAutomation('${esc(r.id)}', ${r.is_active ? "false" : "true"})">${r.is_active ? "⏸ Duraklat" : "▶ Aktive Et"}</button>
      <button class="btn-danger btn-sm" onclick="deleteAutomation('${esc(r.id)}')">Sil</button>
    </div>
  </div>`).join("");
}

async function createAutomation() {
  const social_account_id = document.getElementById("mcAccount").value;
  const name = document.getElementById("mcName").value.trim();
  const keywords = document.getElementById("mcKeywords").value.split(",").map(s => s.trim()).filter(Boolean);
  const public_reply_text = document.getElementById("mcPubReply").value.trim();
  const dm_message_text = document.getElementById("mcDmText").value.trim();
  const dm_cta_label = document.getElementById("mcCtaLabel").value.trim();
  const dm_cta_url = document.getElementById("mcCtaUrl").value.trim();
  if (!social_account_id || !keywords.length || !dm_message_text) {
    toast("Hesap, en az bir anahtar kelime ve DM metni gereklidir.", true);
    return;
  }
  try {
    await api("/api/v1/automations/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ social_account_id, name, keywords, public_reply_text, dm_message_text, dm_cta_label, dm_cta_url }),
    });
    document.getElementById("mcName").value = "";
    document.getElementById("mcKeywords").value = "";
    document.getElementById("mcDmText").value = "";
    await refreshAll();
    toast("Yeni Yorum → DM otomasyon akışı aktive edildi!");
  } catch (e) {
    toast(e.message, true);
  }
}

async function toggleAutomation(rule_id, is_active) {
  try {
    await api("/api/v1/automations/toggle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rule_id, is_active }),
    });
    await refreshAll();
    toast(is_active ? "Kural aktive edildi." : "Kural duraklatıldı.");
  } catch (e) {
    toast(e.message, true);
  }
}

async function deleteAutomation(rule_id) {
  if (!confirm("Bu otomasyon akışını silmek istiyor musunuz?")) return;
  try {
    await api("/api/v1/automations/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rule_id }),
    });
    await refreshAll();
    toast("Otomasyon kuralı silindi.");
  } catch (e) {
    toast(e.message, true);
  }
}

async function runAutomationSim() {
  const social_account_id = document.getElementById("simAccount").value;
  const incoming_text = document.getElementById("simText").value.trim();
  if (!incoming_text) { toast("Test etmek için bir örnek yorum yazın.", true); return; }
  try {
    const res = await api("/api/v1/automations/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ social_account_id, incoming_text }),
    });
    const box = document.getElementById("simResult");
    if (!res.matched) {
      box.innerHTML = `<div class="pill warn">⚠ ${esc(res.message)}</div>`;
    } else {
      box.innerHTML = `<div class="pub-item" style="border-color:rgba(16,185,129,.45);">
        <div><span class="pill ok">✓ Eşleşti: ${esc(res.matched_keyword)}</span> <strong>${esc(res.rule_name)}</strong></div>
        <div class="muted"><strong>Yorum Yanıtı:</strong> ${esc(res.public_reply || "—")}</div>
        <div style="white-space:pre-wrap;color:#0f172a;"><strong>Gönderilecek DM:</strong>\n${esc(res.dm_message)}</div>
      </div>`;
      await refreshAll();
    }
  } catch (e) {
    toast(e.message, true);
  }
}

function renderOverview() {
  const connected = STATE.accounts.filter(a => a.status === "connected" && a.health_status === "healthy");
  const scheduled = STATE.publications.filter(p => p.state === "scheduled").length;
  const awaiting = STATE.publications.filter(p => p.state === "draft" || p.state === "awaiting_approval").length;
  const published = STATE.publications.filter(p => p.state === "published").length;

  document.getElementById("kpiGrid").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Aktif Kanal</div><div class="kpi-val">${connected.length}</div><div class="kpi-sub">6 platform destekli</div></div>
    <div class="kpi-card"><div class="kpi-label">Zamanlanmış</div><div class="kpi-val">${scheduled}</div><div class="kpi-sub">Onaylı kuyrukta</div></div>
    <div class="kpi-card"><div class="kpi-label">Taslak / Onay Bekleyen</div><div class="kpi-val">${awaiting}</div><div class="kpi-sub">SHA-256 kilitli</div></div>
    <div class="kpi-card"><div class="kpi-label">Yayımlanan</div><div class="kpi-val">${published}</div><div class="kpi-sub">Doğrulanmış gönderi</div></div>
    <div class="kpi-card"><div class="kpi-label">Medya Kasası</div><div class="kpi-val">${STATE.media.length}</div><div class="kpi-sub">İmzalı HTTPS URL</div></div>
  `;

  if (!STATE.accounts.length) {
    document.getElementById("overviewChannels").innerHTML = `<div class="muted">Henüz bağlı hesap yok. <strong>Hesap Bağlantıları</strong> sekmesinden Instagram, Facebook, TikTok, YouTube, X veya LinkedIn hesabınızı hemen bağlayın.</div>`;
  } else {
    document.getElementById("overviewChannels").innerHTML = `<div class="connected-list">` + STATE.accounts.map(a => {
      const ok = a.status === "connected" && a.health_status === "healthy";
      return `<div class="acc-chip ${ok ? "" : "disconnected"}">
        <div><strong>@${esc(a.handle)}</strong> <span class="pill info">${esc(a.platform)}</span> <span class="muted">${esc(a.active_provider || "")}</span></div>
        <span class="pill ${ok ? "ok" : "warn"}">${ok ? "✓ Aktif" : "Bağlı Değil"}</span>
      </div>`;
    }).join("") + `</div>`;
  }

  const upcoming = STATE.publications.slice(0, 6);
  if (!upcoming.length) {
    document.getElementById("overviewUpcoming").innerHTML = `<div class="muted">Henüz planlanmış gönderi yok. <strong>İçerik Stüdyosu</strong>ndan ilk gönderinizi oluşturabilirsiniz.</div>`;
  } else {
    document.getElementById("overviewUpcoming").innerHTML = upcoming.map(p => renderPubCard(p, true)).join("");
  }
}

function renderPlatforms() {
  document.getElementById("platformGrid").innerHTML = STATE.platforms.map(p => {
    const ic = PLATFORM_ICONS[p.id] || { abbr: p.id.slice(0, 2).toUpperCase(), bg: "#0ea5a4" };
    const hasConn = p.connected_count > 0;
    const statusPill = hasConn
      ? `<span class="pill ok">✓ ${p.connected_count} Hesap Aktif</span>`
      : (p.oauth_configured
          ? `<span class="pill info">OAuth Hazır</span>`
          : `<span class="pill warn">Kurulum / Token Bekliyor</span>`);

    const accHtml = (p.accounts || []).length
      ? `<div class="connected-list">` + p.accounts.map(a => {
          const isOk = a.status === "connected" && a.health_status === "healthy";
          return `<div class="acc-chip ${isOk ? "" : "disconnected"}">
            <div style="min-width:0;">
              <strong style="display:block;">@${esc(a.handle)}</strong>
              <span class="muted" style="font-size:11px;">${isOk ? "✓ Bağlı · " + esc(a.login_flow || "oauth") : "Bağlantı kesik"}</span>
            </div>
            ${isOk
              ? `<button class="btn-danger btn-sm" onclick="disconnectAcc('${esc(a.id)}','${esc(a.handle)}')">Kes</button>`
              : p.id === "instagram"
                ? `<button class="btn-sec btn-sm" onclick="startOAuth('${esc(p.id)}','${esc(a.handle)}')">🔗 Bağla</button>`
                : `<button class="btn-sec btn-sm" onclick="openTokenModal('${esc(p.id)}','${esc(a.handle)}')">Aktive Et</button>`
            }
          </div>`;
        }).join("") + `</div>`
      : `<div class="muted" style="font-size:12px;">Bu platformda henüz aktif hesap yok.</div>`;

    return `<div class="plat-card ${hasConn ? "is-connected" : ""}">
      <div class="plat-top">
        <div class="plat-icon" style="background:${ic.bg};">${ic.abbr}</div>
        <div class="plat-title">
          <strong>${esc(p.name)}</strong>
          <span>${esc(p.tagline)}</span>
        </div>
        ${statusPill}
      </div>
      <div class="cap-list">${(p.capabilities || []).map(c => `<span class="cap">${esc(c)}</span>`).join("")}</div>
      ${accHtml}
      <div class="compliance-note">${esc(p.compliance_note)}</div>
      <div class="plat-actions">
        <button class="btn-primary btn-sm" onclick="startOAuth('${esc(p.id)}')">🔗 OAuth ile Bağlan</button>
        <button class="btn-sec btn-sm" onclick="openTokenModal('${esc(p.id)}','')">🔑 Token ile Aktive Et</button>
        <button class="btn-sec btn-sm" onclick="openConfigModal('${esc(p.id)}')">⚙️ OAuth Ayarları${p.oauth_configured ? " ✓" : ""}</button>
      </div>
    </div>`;
  }).join("");
}

function openConfigModal(pid) {
  const p = STATE.platforms.find(x => x.id === pid);
  if (!p) return;
  STATE.modalPlatform = pid;
  document.getElementById("cfgModalTitle").textContent = `⚙️ ${p.name} — OAuth Uygulama Ayarları`;
  document.getElementById("cfgModalDesc").textContent = p.compliance_note;
  document.getElementById("cfgRedirectUri").textContent = p.redirect_uri;
  document.getElementById("cfgClientId").value = "";
  document.getElementById("cfgClientId").placeholder = p.client_id_masked ? `Kayıtlı: ${p.client_id_masked} (güncellemek için yazın)` : "App ID / Client ID";
  document.getElementById("cfgClientSecret").value = "";
  document.getElementById("cfgUnifiedField").hidden = pid !== "instagram";
  document.getElementById("cfgUnifiedId").value = p.config_id || "";
  document.getElementById("cfgDevPortal").href = p.dev_portal_url;
  document.getElementById("oauthConfigModal").classList.add("open");
}

async function saveOAuthConfig() {
  const pid = STATE.modalPlatform;
  const client_id = document.getElementById("cfgClientId").value.trim();
  const client_secret = document.getElementById("cfgClientSecret").value.trim();
  if (!client_id) { toast("Client ID / App ID gereklidir.", true); return; }
  try {
    await api(`/api/v1/platforms/${pid}/config`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id, client_secret, ...(pid === "instagram" ? { config_id: document.getElementById("cfgUnifiedId").value.trim() } : {}) }),
    });
    closeModal("oauthConfigModal");
    await refreshAll();
    toast(`${pid.toUpperCase()} OAuth ayarları AEAD-256 şifreli olarak kaydedildi.`);
  } catch (e) {
    toast(e.message, true);
  }
}

async function startOAuth(pid, handleHint = "") {
  const p = STATE.platforms.find(x => x.id === pid);
  if (p && !p.oauth_configured) {
    toast(`${p.name} için önce OAuth App ID/Secret girin veya 'Token ile Aktive Et' seçeneğini kullanın.`, true);
    openConfigModal(pid);
    return;
  }
  if (pid === "instagram" && !handleHint) {
    const answer = window.prompt("Bağlanacak Instagram kullanıcı adı (@ olmadan):", "");
    if (!answer) return;
    handleHint = answer.trim().replace(/^@/, "");
  }
  if (pid === "instagram" && !/^[A-Za-z0-9_.]{1,30}$/.test(handleHint)) {
    toast("Geçerli bir Instagram kullanıcı adı girin.", true);
    return;
  }
  try {
    const res = await api(`/api/v1/oauth/${pid}/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ handle_hint: handleHint }),
    });
    if (res.authorize_url) {
      window.location.href = res.authorize_url;
    }
  } catch (e) {
    toast(e.message, true);
  }
}

function openTokenModal(pid, prefillHandle = "") {
  const p = STATE.platforms.find(x => x.id === pid);
  STATE.modalPlatform = pid;
  document.getElementById("tokModalTitle").textContent = `🔑 ${p ? p.name : pid} — Hesabı Token ile Aktive Et`;
  document.getElementById("tokHandle").value = prefillHandle;
  document.getElementById("tokDisplay").value = "";
  document.getElementById("tokExtId").value = "";
  document.getElementById("tokAccess").value = "";
  document.getElementById("tokenModal").classList.add("open");
}

async function submitDirectToken() {
  const pid = STATE.modalPlatform;
  const handle = document.getElementById("tokHandle").value.trim();
  const display_name = document.getElementById("tokDisplay").value.trim();
  const external_account_id = document.getElementById("tokExtId").value.trim();
  const access_token = document.getElementById("tokAccess").value.trim();
  if (!handle || !access_token) { toast("Kullanıcı adı ve erişim anahtarı gereklidir.", true); return; }
  try {
    await api("/api/v1/accounts/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ platform: pid, handle, display_name, external_account_id, access_token }),
    });
    closeModal("tokenModal");
    await refreshAll();
    toast(`@${handle.replace(/^@/, "")} (${pid}) başarıyla bağlandı ve aktive edildi.`);
  } catch (e) {
    toast(e.message, true);
  }
}

async function disconnectAcc(id, handle) {
  if (!confirm(`@${handle} hesabının OAuth bağlantısını kesmek istiyor musunuz?`)) return;
  try {
    await api("/api/v1/accounts/disconnect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ social_account_id: id }),
    });
    await refreshAll();
    toast(`@${handle} bağlantısı kesildi.`);
  } catch (e) {
    toast(e.message, true);
  }
}

function closeModal(id) {
  document.getElementById(id).classList.remove("open");
}

/* Composer */
function renderComposerSelectors() {
  const accSel = document.getElementById("compAccount");
  const curAcc = accSel.value;
  accSel.innerHTML = STATE.accounts.length
    ? STATE.accounts.map(a => `<option value="${esc(a.id)}">@${esc(a.handle)} (${esc(a.platform)}${a.status === "connected" ? " · ✓" : " · bağlı değil"})</option>`).join("")
    : `<option value="">Önce Hesap Bağlantıları'ndan hesap ekleyin</option>`;
  if (curAcc && [...accSel.options].some(o => o.value === curAcc)) accSel.value = curAcc;

  const medSel = document.getElementById("compMediaSelect");
  const curMed = medSel.value;
  medSel.innerHTML = `<option value="">— Yüklü medyadan seç (opsiyonel) —</option>` + STATE.media.map(m =>
    `<option value="${esc(m.id)}" data-url="${esc(m.preview_url)}">${esc(m.original_filename)} (${m.width}×${m.height})</option>`
  ).join("");
  if (curMed && [...medSel.options].some(o => o.value === curMed)) medSel.value = curMed;

  if (!document.getElementById("compDate").value) {
    const dt = new Date(Date.now() + 3600 * 1000);
    const pad = n => String(n).padStart(2, "0");
    document.getElementById("compDate").value = `${dt.getFullYear()}-${pad(dt.getMonth()+1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  }
  syncComposerPreview();
}

function syncComposerPreview() {
  const accId = document.getElementById("compAccount").value;
  const acc = STATE.accounts.find(a => a.id === accId);
  const kind = document.getElementById("compKind").value;
  const caption = document.getElementById("compCaption").value;
  document.getElementById("charCount").textContent = `${caption.length} karakter`;
  document.getElementById("prevHandle").textContent = acc ? `@${acc.handle}` : "@hesap";
  document.getElementById("prevAvatar").textContent = acc ? acc.platform.slice(0, 2).toUpperCase() : "SX";
  document.getElementById("prevMeta").textContent = acc ? `${acc.platform} · ${kind}` : kind;
  document.getElementById("prevCaption").textContent = caption || "Gönderi metniniz burada canlı olarak önizlenir…";

  const medSel = document.getElementById("compMediaSelect");
  const opt = medSel.options[medSel.selectedIndex];
  const url = opt ? opt.getAttribute("data-url") : "";
  document.getElementById("prevMedia").innerHTML = url ? `<img src="${esc(url)}" alt="Önizleme" />` : "Görsel seçilmedi";
}

async function uploadFileHelper(file) {
  const buf = await file.arrayBuffer();
  const b64 = btoa(String.fromCharCode(...new Uint8Array(buf)));
  return api("/api/v1/media/upload", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename: file.name, content_base64: b64 }),
  });
}

async function uploadFromComposer(input) {
  if (!input.files || !input.files[0]) return;
  try {
    const asset = await uploadFileHelper(input.files[0]);
    await refreshAll();
    document.getElementById("compMediaSelect").value = asset.id;
    syncComposerPreview();
    toast("Görsel doğrulandı ve Medya Kasasına eklendi.");
  } catch (e) {
    toast("Medya yükleme hatası: " + e.message, true);
  }
  input.value = "";
}

async function uploadToVault(input) {
  if (!input.files || !input.files[0]) return;
  try {
    await uploadFileHelper(input.files[0]);
    await refreshAll();
    toast("Görsel Medya Kütüphanesine eklendi.");
  } catch (e) {
    toast("Medya yükleme hatası: " + e.message, true);
  }
  input.value = "";
}

async function submitPost(approveNow) {
  const social_account_id = document.getElementById("compAccount").value;
  if (!social_account_id) { toast("Lütfen önce bir sosyal hesap seçin.", true); return; }
  const kind = document.getElementById("compKind").value;
  const title = document.getElementById("compTitle").value.trim();
  const caption = document.getElementById("compCaption").value.trim();
  const mediaId = document.getElementById("compMediaSelect").value;
  const rawDate = document.getElementById("compDate").value;
  const note = document.getElementById("compNote").value.trim();
  if (!caption) { toast("Gönderi açıklaması boş olamaz.", true); return; }
  if (!rawDate) { toast("Yayın tarih/saati seçin.", true); return; }
  const scheduled_at_iso = rawDate.length === 16 ? rawDate + ":00+03:00" : rawDate;

  try {
    const draft = await api("/api/v1/drafts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        social_account_id,
        kind,
        title,
        caption,
        scheduled_at_iso,
        media_asset_ids: mediaId ? [mediaId] : [],
        clinical_review_note: note,
      }),
    });
    if (approveNow) {
      await api("/api/v1/publications/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          scheduled_publication_id: draft.scheduled_publication_id,
          expected_content_sha256: draft.content_sha256,
          note: note || "Stüdyodan onaylandı",
        }),
      });
      toast("Gönderi SHA-256 ile kilitlendi, onaylandı ve kuyruğa zamanlandı!");
    } else {
      toast("Gönderi taslak olarak kaydedildi.");
    }
    document.getElementById("compTitle").value = "";
    document.getElementById("compCaption").value = "";
    await refreshAll();
    switchTab("queue");
  } catch (e) {
    toast(e.message, true);
  }
}

/* Queue & Calendar */
function renderQueue() {
  const counts = { all: STATE.publications.length };
  STATE.publications.forEach(p => { counts[p.state] = (counts[p.state] || 0) + 1; });
  const filterKeys = ["all", "draft", "awaiting_approval", "scheduled", "published", "external_active", "failed", "cancelled"];
  document.getElementById("queueFilters").innerHTML = filterKeys.map(k => {
    const lbl = k === "all" ? "Tümü" : (STATE_LABELS[k] ? STATE_LABELS[k][0] : k);
    return `<button class="${STATE.queueFilter === k ? "btn-primary" : "btn-sec"} btn-sm" onclick="setQueueFilter('${k}')">${lbl} (${counts[k] || 0})</button>`;
  }).join("");

  const list = STATE.queueFilter === "all"
    ? STATE.publications
    : STATE.publications.filter(p => p.state === STATE.queueFilter);

  document.getElementById("queueList").innerHTML = list.length
    ? list.map(p => renderPubCard(p, false)).join("")
    : `<div class="card muted">Bu filtrede gönderi bulunmuyor.</div>`;
}

function setQueueFilter(k) {
  STATE.queueFilter = k;
  renderQueue();
}

function renderPubCard(p, compact) {
  const [stLabel, stCls] = STATE_LABELS[p.state] || [p.state, "info"];
  const dtStr = new Date(p.scheduled_at_utc * 1000).toLocaleString("tr-TR");
  const canApprove = ["draft", "awaiting_approval"].includes(p.state);
  const canCancel = ["draft", "awaiting_approval", "scheduled"].includes(p.state);
  return `<div class="pub-item">
    <div class="pub-top">
      <div>
        <strong>@${esc(p.handle)}</strong>
        <span class="pill info">${esc(p.platform)} · ${esc(p.kind)}</span>
        <span class="pill ${stCls}">${esc(stLabel)}</span>
      </div>
      <span class="muted">🕒 ${esc(dtStr)} (${esc(p.scheduled_timezone || "Europe/Istanbul")})</span>
    </div>
    <div style="white-space:pre-wrap;color:#1e293b;">${esc((p.caption || "").slice(0, compact ? 160 : 500))}</div>
    ${p.last_error_message ? `<div class="pill err">⚠ ${esc(p.last_error_message)}</div>` : ""}
    ${compact ? "" : `<div class="pub-actions">
      ${canApprove ? `<button class="btn-primary btn-sm" onclick="approvePub('${esc(p.id)}','${esc(p.content_sha256)}')">✅ Onayla &amp; Zamanla</button>` : ""}
      ${canCancel ? `<button class="btn-danger btn-sm" onclick="cancelPub('${esc(p.id)}')">✕ İptal Et</button>` : ""}
      <span class="muted" style="margin-left:auto;font-size:11px;">SHA256: ${esc((p.content_sha256 || "").slice(0, 12))}… · v${p.version || 1}</span>
    </div>`}
  </div>`;
}

async function approvePub(id, sha) {
  try {
    await api("/api/v1/publications/approve", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scheduled_publication_id: id, expected_content_sha256: sha, note: "Web panelinden onaylandı" }),
    });
    await refreshAll();
    toast("Gönderi onaylandı ve zamanlandı.");
  } catch (e) {
    toast(e.message, true);
  }
}

async function cancelPub(id) {
  if (!confirm("Bu gönderiyi iptal etmek istiyor musunuz?")) return;
  try {
    await api("/api/v1/publications/cancel", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scheduled_publication_id: id }),
    });
    await refreshAll();
    toast("Gönderi iptal edildi.");
  } catch (e) {
    toast(e.message, true);
  }
}

/* Media Vault */
function renderMedia() {
  if (!STATE.media.length) {
    document.getElementById("mediaGrid").innerHTML = `<div class="card muted" style="grid-column:1/-1;">Henüz medya yüklenmedi. Sağ üstten görsel yükleyebilirsiniz.</div>`;
    return;
  }
  document.getElementById("mediaGrid").innerHTML = STATE.media.map(m => `
    <div class="media-card">
      <div class="media-thumb"><img src="${esc(m.preview_url)}" alt="${esc(m.original_filename)}" loading="lazy" /></div>
      <div class="media-meta">
        <strong style="display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(m.original_filename)}</strong>
        <div class="muted">${m.width}×${m.height} · ${Math.round((m.byte_size || 0) / 1024)} KB</div>
        <button class="btn-sec btn-sm" style="width:100%;margin-top:6px;" onclick="useMediaInComposer('${esc(m.id)}')">Stüdyoda Kullan</button>
      </div>
    </div>
  `).join("");
}

function useMediaInComposer(id) {
  document.getElementById("compMediaSelect").value = id;
  syncComposerPreview();
  switchTab("composer");
}

/* Analytics & Audit */
function renderAnalytics() {
  const an = STATE.analytics || {};
  const mb = ((an.media_total_bytes || 0) / (1024 * 1024)).toFixed(2);
  document.getElementById("analyticsSummary").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Toplam Gönderi</div><div class="kpi-val">${an.total_publications || 0}</div><div class="kpi-sub">Tüm durumlar</div></div>
    <div class="kpi-card"><div class="kpi-label">Medya Depolama</div><div class="kpi-val">${mb} MB</div><div class="kpi-sub">${an.media_count || 0} dosya</div></div>
    <div class="kpi-card"><div class="kpi-label">Denetim Olayı</div><div class="kpi-val">${STATE.audits.length}</div><div class="kpi-sub">Değiştirilemez log</div></div>
  `;
  document.getElementById("auditList").innerHTML = STATE.audits.length
    ? STATE.audits.map(a => `<div class="pub-item" style="padding:10px 12px;">
        <div class="pub-top">
          <span><strong>${esc(a.action)}</strong> <span class="pill info">${esc(a.entity_type)}</span></span>
          <span class="muted">${new Date(a.created_at * 1000).toLocaleString("tr-TR")}</span>
        </div>
      </div>`).join("")
    : "Henüz denetim kaydı yok.";
}

/* Init */
document.getElementById("keyInput").addEventListener("keydown", e => { if (e.key === "Enter") doLogin(); });
(function checkUrlParams() {
  const q = new URLSearchParams(window.location.search);
  const tab = q.get("tab");
  if (tab) switchTab(tab);
  if (q.get("oauth_ok")) toast(`${q.get("oauth_ok").toUpperCase()} hesabı OAuth ile başarıyla bağlandı!`);
  if (q.get("oauth_err")) toast(`OAuth hatası: ${q.get("oauth_err")}`, true);
  if (q.has("oauth_ok") || q.has("oauth_err")) {
    window.history.replaceState({}, "", "/");
  }
})();
refreshAll();
