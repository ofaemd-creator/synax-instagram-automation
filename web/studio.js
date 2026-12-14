const $ = (id) => document.getElementById(id);
let state = { channels: [], posts: [], events: [] };
let filter = "all", account = null, selected = null, messageTimer;
const labels = {draft:"Taslak",external:"Metricool'da bekliyor",pending:"Onaylandı",sending:"İşlem sürüyor",
  submitted:"Buffer'a iletildi",published:"Yayımlandı",failed:"Düzeltme gerekiyor",uncertain:"Platformdan kontrol edin"};
const actions = {draft_created:"Taslak kaydedildi",imported:"Metricool kaydı yedeklendi",approved:"Yayın onaylandı",
  paused:"Yayın duraklatıldı",delivery_started:"Yayın işlemi başladı",channel_configured:"Kanal ayarlandı",
  published:"Yayın doğrulandı",submitted:"Buffer gönderiyi kabul etti",failed:"İşlem tamamlanamadı",
  uncertain:"Yayın sonucu kontrol bekliyor",rescheduled:"Tarih güncellendi","external-cleared":"Kaynak kuyruk kontrol edildi",
  manually_resolved:"Yayın sonucu elle doğrulandı",channel_added:"Hesap eklendi",meta_container:"Meta medyayı hazırlıyor",
  buffer_asset:"Medya Buffer'a aktarıldı"};
const date = (value, options) => new Intl.DateTimeFormat("tr-TR", {timeZone:"Europe/Istanbul", ...options}).format(new Date(value));
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function message(text) {
  $("message").textContent = text; $("message").hidden = false;
  clearTimeout(messageTimer); messageTimer = setTimeout(() => {$("message").hidden = true;}, 9000);
}
async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) { $("app").hidden = true; $("login").hidden = false; }
    throw new Error(result.error || "İşlem tamamlanamadı.");
  }
  return result;
}
async function refresh() {
  try {
    state = await api("/api/state");
    $("login").hidden = true; $("app").hidden = false; render();
  } catch (error) {
    if (!String(error.message).includes("anahtarı")) message(error.message);
  }
}
function render() {
  const channels = $("channels"); channels.replaceChildren();
  for (const c of state.channels) {
    const b = el("button", undefined, "nav" + (account === c.id ? " selected" : ""));
    b.append(el("span", c.name, "channel-name"));
    const meta = el("span", undefined, "channel-meta");
    meta.append(el("span", undefined, "channel-dot" + (c.configured ? " ready" : "")));
    meta.append(document.createTextNode(c.service + (c.configured ? " • Ayarlı" : " • Bağlantı bekliyor")));
    b.append(meta); b.onclick = () => { account = c.id; render(); }; channels.append(b);
  }
  const count = state.posts.filter(p => p.state === "external").length;
  $("migration-notice").textContent = count
    ? count + " gönderi Metricool'dan yedeklendi. Kaynak sistemdeki yayın durumunu kontrol ettikten sonra aktarımı tamamlayın. Yerel takvim otomatik yayın yapmıyor."
    : "Takviminiz bu bilgisayarda saklanır. Yalnızca açıkça onayladığınız gönderiler, yayın işçisi çalışırken işlenir.";
  const posts = state.posts.filter(p => (!account || p.channel_id === account) &&
    (filter === "all" || (filter === "review" ? ["failed","uncertain","sending"].includes(p.state) : p.state === filter)));
  const calendar = $("calendar"); calendar.replaceChildren();
  if (!posts.length) calendar.append(el("div", "Bu görünümde gönderi yok. Yeni bir taslak hazırlayabilirsiniz.", "empty"));
  const groups = new Map();
  for (const post of posts) {
    const day = post.scheduled_at ? date(post.scheduled_at, {day:"numeric", month:"long", year:"numeric"}) : "Tarihsiz taslaklar";
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day).push(post);
  }
  for (const [day, items] of groups) {
    const section = el("section", undefined, "day"), heading = el("div", undefined, "day-heading");
    heading.append(el("h2", day), el("span", items.length + " içerik")); section.append(heading);
    for (const p of items) {
      const b = el("button", undefined, "post" + (selected === p.id ? " selected" : ""));
      b.append(el("time", p.scheduled_at ? date(p.scheduled_at, {hour:"2-digit", minute:"2-digit"}) : "—"));
      if (p.media[0] && ["photo","carousel"].includes(p.kind)) {
        const img = el("img"); img.src = p.media[0]; img.alt = ""; img.loading = "lazy"; b.append(img);
      } else b.append(el("span", p.kind === "reel" ? "Video" : "Medya", "hint"));
      const content = el("div"); content.append(el("span", p.caption.split("\n")[0] || "Başlıksız taslak", "post-title"));
      const meta = el("span", undefined, "post-meta");
      meta.append(el("span", state.channels.find(c => c.id === p.channel_id)?.name || ""),
        el("span", p.media.length + " medya"), el("span", labels[p.state] || p.state, "badge " + p.state));
      content.append(meta); b.append(content); b.onclick = () => { selected = p.id; render(); showDetail(); }; section.append(b);
    }
    calendar.append(section);
  }
  const events = $("events"); events.replaceChildren();
  for (const e of state.events.slice(0, 6))
    events.append(el("div", date(e.created * 1000, {day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}) +
      " — " + (actions[e.action] || e.action), "event"));
  if (selected) showDetail();
}
function localInput(iso) {
  if (!iso) return "";
  const d = new Date(iso); d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0,16);
}
function showDetail() {
  const p = state.posts.find(x => x.id === selected), detail = $("detail"); detail.replaceChildren();
  if (!p) return;
  detail.append(el("span", labels[p.state] || p.state, "badge " + p.state));
  const media = el("div", undefined, "detail-media");
  if (["photo","carousel"].includes(p.kind)) for (const [i,u] of p.media.entries()) {
    const img = el("img"); img.src = u; img.alt = "Gönderi görseli " + (i+1); img.loading = "lazy"; media.append(img);
  }
  detail.append(media, el("p", p.caption, "caption"));
  if (p.error) detail.append(el("p", p.error, "error"));
  const buttons = el("div", undefined, "detail-actions");
  const button = (text, run) => {
    const b = el("button", text); b.onclick = async () => {
      b.disabled = true; try {await run(); await refresh();} catch(e) {message(e.message);} finally {b.disabled=false;}
    }; buttons.append(b);
  };
  const act = (action, body={}) => api("/api/posts/" + p.id + "/" + action, body);
  if (p.state === "external") {
    buttons.append(el("p", "Bu kayıt hâlâ Metricool'a ait. Önce oradaki bekleyen yayını kaldırdığınızı ve Instagram'da yayımlanmadığını doğrulayın.", "hint"));
    button("Kaynak kuyruktan kaldırıldığını kaydet", async () => {
      const note = prompt("Metricool'dan kaldırma ve Instagram yayın kontrolünü nasıl doğruladınız?");
      if (note) await act("external-cleared", {note});
    });
  }
  if (["draft","failed"].includes(p.state)) {
    const label = el("label", "Yeni yayın saati (tarayıcı saat dilimi)"); label.htmlFor = "detail-date";
    const input = el("input"); input.id="detail-date"; input.type="datetime-local"; input.value=localInput(p.scheduled_at);
    buttons.append(label,input);
    const iso = () => {if(!input.value) throw new Error("Yayın saati seçin."); return new Date(input.value).toISOString();};
    button("Tarihi kaydet", () => act("reschedule", {scheduled_at:iso()}));
    button("Yayını onayla", () => act("approve", {scheduled_at:iso()}));
  }
  if (p.state === "pending") button("Yayını duraklat", () => act("pause"));
  if (p.state === "submitted") buttons.append(el("p", "Buffer isteği kabul etti. Instagram/TikTok/YouTube üzerinde yayımlandığı henüz bu uygulamada doğrulanmadı.", "hint"));
  if (["uncertain","submitted"].includes(p.state)) {
    buttons.append(el("p", "Otomatik tekrar yapılmaz. Hesabı ve sağlayıcı kayıtlarını kontrol ettikten sonra sonucu işaretleyin.", "hint"));
    button("Platform kontrolü sonucunu kaydet", async () => {
      const outcome=prompt("Yayımlandıysa published, yayımlanmadığı kesinleştiyse failed yazın.");
      if(!outcome) return;
      const note=prompt("Hangi platform kaydını kontrol ettiniz?");
      const remote_id=outcome==="published" ? prompt("Gönderinin adresi veya kimliği") : "";
      await act("resolve",{outcome,note,remote_id});
    });
  }
  detail.append(buttons);
}
$("login-form").onsubmit = async e => {
  e.preventDefault(); try {await api("/api/session",{key:$("access-key").value.trim()});
    $("access-key").value=""; await refresh();} catch(error) {message(error.message);}
};
$("logout").onclick = async () => {await api("/api/logout",{}); $("app").hidden=true; $("login").hidden=false;};
$("refresh").onclick=refresh;
$("all-posts").onclick=()=>{account=null;render();};
for (const b of document.querySelectorAll("[data-filter]")) b.onclick=()=>{
  filter=b.dataset.filter; document.querySelectorAll("[data-filter]").forEach(x=>x.classList.toggle("active",x===b));render();
};
function platformFields() {
  const yt = state.channels.find(c=>c.id===$("channel").value)?.service==="youtube";
  $("youtube-fields").hidden=!yt; $("yt-title").required=yt; $("yt-kids").required=yt;
  if(yt) $("kind").value="reel";
}
$("channel").onchange=platformFields;
$("new-post").onclick=()=>{
  $("channel").replaceChildren();
  for(const c of state.channels) {const o=el("option",c.name+" ("+c.service+")");o.value=c.id;$("channel").append(o);}
  if(account) $("channel").value=account;
  platformFields();$("composer").showModal();
};
$("close-composer").onclick=()=>$("composer").close();
$("compose-form").onsubmit=async e=>{
  e.preventDefault();
  try {
    const metadata={};
    if(!$("youtube-fields").hidden) metadata.youtube={title:$("yt-title").value,type:$("yt-format").value,
      privacy:$("yt-privacy").value,madeForKids:$("yt-kids").value==="true",categoryId:$("yt-category").value,
      notifySubscribers:false,embeddable:true};
    await api("/api/posts",{channel_id:$("channel").value,caption:$("caption").value,kind:$("kind").value,
      media:$("media").value.split("\n").map(x=>x.trim()).filter(Boolean),metadata,
      scheduled_at:$("scheduled").value ? new Date($("scheduled").value).toISOString() : null});
    $("composer").close();$("compose-form").reset();message("Taslak kaydedildi.");await refresh();
  } catch(error) {message(error.message);}
};
$("export").onclick=async()=>{
  try {
    const data=await api("/api/export"), url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    const a=el("a");a.href=url;a.download="social-studio-takvim.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  } catch(error){message(error.message);}
};
refresh();
