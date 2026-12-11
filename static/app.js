/* 萤石控制台前端：直播（hls.js）、云台按住转动、抓拍、录像、图库 */
const $ = (id) => document.getElementById(id);
const player = $("player");
const videoMsg = $("video-msg");
let hls = null;
let liveUrls = null;      // {hls, hlsHd, rtmp, rtmpHd}
let useHd = true;
let recTimer = null;
let recSeconds = 0;

async function api(path, opts) {
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok || data.ok === false) throw new Error(data.error || ("请求失败 HTTP " + r.status));
  return data;
}

function toast(msg, isError) {
  const el = $("notice");
  el.textContent = msg;
  el.classList.toggle("hidden", !msg);
  el.style.background = isError ? "#fee2e2" : "#fef3c7";
  el.style.color = isError ? "#991b1b" : "#92400e";
  if (msg) setTimeout(() => { if (el.textContent === msg) el.classList.add("hidden"); }, 8000);
}

/* ---- 状态 ---- */
async function loadStatus() {
  const pill = $("status-pill");
  try {
    const s = await api("/api/status");
    if (!s.ezviz_configured) {
      pill.textContent = "未配置萤石账号";
      pill.className = "pill bad";
      toast("还没配萤石账号：请在服务器上设置环境变量 EZVIZ_AUTH（AppKey&Secret），再重启服务。", true);
      return;
    }
    if (s.device_error) {
      pill.textContent = "摄像头异常";
      pill.className = "pill bad";
      toast(s.device_error, true);
      return;
    }
    const d = s.device;
    pill.textContent = d.online ? ("● 在线 · " + (d.name || d.serial)) : ("○ 离线 · " + (d.name || d.serial));
    pill.className = "pill " + (d.online ? "ok" : "bad");
    if (!s.cos_configured) {
      toast("COS 还没配：抓拍和录像能跑，但不会存档。请按 README 配好 COS_BUCKET 等变量。");
    }
  } catch (e) {
    pill.textContent = "连接失败";
    pill.className = "pill bad";
    toast("连不上服务器：" + e.message, true);
  }
}

/* ---- 直播 ---- */
function playUrl(url) {
  videoMsg.classList.add("hidden");
  if (hls) { hls.destroy(); hls = null; }
  if (player.canPlayType("application/vnd.apple.mpegurl")) {
    player.src = url;
  } else if (window.Hls && Hls.isSupported()) {
    hls = new Hls({ maxBufferLength: 30 });
    hls.loadSource(url);
    hls.attachMedia(player);
    hls.on(Hls.Events.ERROR, (_, data) => {
      if (data.fatal) videoMsg.textContent = "播放出错：" + (data.details || "请点“刷新直播”重试");
    });
  } else {
    videoMsg.textContent = "这个浏览器不支持 HLS 播放，请用 Chrome / Edge 打开";
    videoMsg.classList.remove("hidden");
    return;
  }
  player.play().catch(() => {});
}

async function loadLive() {
  videoMsg.textContent = "正在加载直播…";
  videoMsg.classList.remove("hidden");
  try {
    liveUrls = await api("/api/live");
    const url = useHd ? (liveUrls.hlsHd || liveUrls.hls) : (liveUrls.hls || liveUrls.hlsHd);
    if (!url) throw new Error("没拿到 HLS 播放地址");
    $("btn-quality").textContent = useHd ? "高清" : "标清";
    playUrl(url);
  } catch (e) {
    videoMsg.textContent = "直播加载失败：" + e.message;
    videoMsg.classList.remove("hidden");
  }
}

$("btn-refresh-live").onclick = loadLive;
$("btn-quality").onclick = () => {
  useHd = !useHd;
  if (liveUrls) {
    const url = useHd ? (liveUrls.hlsHd || liveUrls.hls) : (liveUrls.hls || liveUrls.hlsHd);
    if (url) { $("btn-quality").textContent = useHd ? "高清" : "标清"; playUrl(url); }
  }
};

/* ---- 云台：按住转，松开停 ---- */
async function ptz(direction, action) {
  try {
    await api("/api/ptz", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ direction, action }),
    });
  } catch (e) {
    toast("云台" + (action === "start" ? "转动" : "停止") + "失败：" + e.message, true);
  }
}

let heldDir = null;
let heldSince = 0;
document.querySelectorAll(".pad-btn[data-dir], .zoom .btn[data-dir]").forEach((btn) => {
  const dir = btn.dataset.dir;
  const start = (e) => { e.preventDefault(); heldDir = dir; heldSince = Date.now(); btn.classList.add("held"); ptz(dir, "start"); };
  const stop = (e) => {
    e.preventDefault();
    if (heldDir === dir) {
      heldDir = null; btn.classList.remove("held");
      const heldMs = Date.now() - heldSince;
      if (heldMs < 350) {
        // 轻点一下：多转一会儿再停，不然转的时间太短根本看不出来
        setTimeout(() => ptz(dir, "stop"), 900 - heldMs);
        toast("转了一下，画面延迟约 10 秒，稍等就能看到。");
      } else {
        ptz(dir, "stop");
      }
    }
  };
  btn.addEventListener("pointerdown", start);
  btn.addEventListener("pointerup", stop);
  btn.addEventListener("pointerleave", stop);
  btn.addEventListener("pointercancel", stop);
  btn.addEventListener("contextmenu", (e) => e.preventDefault());
});
$("btn-ptz-stop").onclick = () => ptz(heldDir || "up", "stop");

/* ---- 预置点 ---- */
$("btn-preset-add").onclick = async () => {
  try {
    const r = await api("/api/ptz/preset", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "add" }),
    });
    toast("已保存为预置点" + (r.index != null ? " " + r.index + " 号" : "") + "，转到时填这个编号。");
  } catch (e) { toast("保存预置点失败：" + e.message, true); }
};
$("btn-preset-move").onclick = async () => {
  const index = $("preset-index").value;
  try {
    await api("/api/ptz/preset", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "move", index }),
    });
    toast("正在转到预置点 " + index + " 号…");
  } catch (e) { toast("转到预置点失败：" + e.message, true); }
};
$("btn-preset-clear").onclick = async () => {
  const index = $("preset-index").value;
  if (!confirm("确定删除预置点 " + index + " 号吗？")) return;
  try {
    await api("/api/ptz/preset", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "clear", index }),
    });
    toast("已删除预置点 " + index + " 号。");
  } catch (e) { toast("删除预置点失败：" + e.message, true); }
};

/* ---- 抓拍 ---- */
$("btn-capture").onclick = async () => {
  const btn = $("btn-capture");
  btn.disabled = true;
  btn.textContent = "抓拍中…";
  try {
    const r = await api("/api/capture", { method: "POST" });
    const link = r.cos_url || r.pic_url;
    $("capture-result").innerHTML = "已抓拍：<a href=\"" + link + "\" target=\"_blank\">点开看照片</a>" +
      (r.cos_key ? "（已存 COS：" + r.cos_key + "）" : "") +
      (r.note ? "　" + r.note : "");
    toast("抓拍成功" + (r.cos_key ? "，已存到 COS。" : "。"));
    loadGallery();
  } catch (e) {
    $("capture-result").textContent = "抓拍失败：" + e.message;
    toast("抓拍失败：" + e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "📷 抓拍一张";
  }
};

/* ---- 录像 ---- */
function fmtTime(s) {
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
}
function setRecordingUI(running, startedAt) {
  const btn = $("btn-record");
  const ind = $("rec-indicator");
  if (running) {
    btn.textContent = "■ 停止录像";
    btn.classList.remove("danger");
    ind.classList.remove("hidden");
    if (recTimer) clearInterval(recTimer);
    recSeconds = 0;
    $("rec-time").textContent = "00:00";
    recTimer = setInterval(() => { recSeconds += 1; $("rec-time").textContent = fmtTime(recSeconds); }, 1000);
  } else {
    btn.textContent = "● 开始录像";
    btn.classList.add("danger");
    ind.classList.add("hidden");
    if (recTimer) { clearInterval(recTimer); recTimer = null; }
  }
}
async function syncRecordStatus() {
  try {
    const s = await api("/api/record/status");
    setRecordingUI(s.running, s.started_at);
    if (s.running && s.elapsed) { recSeconds = s.elapsed; $("rec-time").textContent = fmtTime(s.elapsed); }
    if (s.last && !s.running && s.last.stopped_at) {
      // 上一段刚结束的结果已在 stop 接口里提示过，这里不再重复弹
    }
  } catch (e) { /* 状态同步失败不打扰 */ }
}
$("btn-record").onclick = async () => {
  const btn = $("btn-record");
  btn.disabled = true;
  try {
    const s = await api("/api/record/status");
    if (s.running) {
      const r = await api("/api/record/stop", { method: "POST" });
      setRecordingUI(false);
      if (r.ok) {
        toast("录像已停止，共 " + fmtTime(r.duration || 0) + (r.cos_key ? "，已存到 COS：" + r.cos_key : "（未上传 COS，见提示）"));
      } else {
        toast("录像停止了，但有问题：" + (r.error || "未知"), true);
      }
      loadGallery();
    } else {
      await api("/api/record/start", { method: "POST" });
      setRecordingUI(true);
      toast("开始录像…");
    }
  } catch (e) {
    toast("录像操作失败：" + e.message, true);
  } finally {
    btn.disabled = false;
  }
};

/* ---- 图库 ---- */
function groupLabel(key) {
  // key 形如 photos/2026-12-11/093000.jpg 或 videos/2026-12-11/093000.mp4
  const parts = key.split("/");
  return parts.length >= 2 ? parts[1] : "";
}
async function loadGallery() {
  const box = $("gallery");
  const type = $("gallery-type").value;
  try {
    const g = await api("/api/gallery?type=" + type + "&limit=60");
    if (!g.items.length) {
      box.innerHTML = "<p class=\"hint\">图库还是空的：抓拍一张或录一段，就会显示在这里。</p>";
      return;
    }
    let html = "";
    let lastDate = "";
    for (const item of g.items) {
      const d = groupLabel(item.key);
      if (d !== lastDate) { html += "<div class=\"date-head\">" + d + "</div>"; lastDate = d; }
      const name = item.key.split("/").pop();
      if (item.type === "photo") {
        html += "<figure><a href=\"" + item.url + "\" target=\"_blank\"><img src=\"" + item.url + "\" loading=\"lazy\" alt=\"" + name + "\"></a><figcaption>" + name + "</figcaption></figure>";
      } else {
        html += "<figure><video src=\"" + item.url + "\" controls preload=\"none\"></video><figcaption>" + name + "</figcaption></figure>";
      }
    }
    box.innerHTML = html;
  } catch (e) {
    box.innerHTML = "<p class=\"hint\">图库加载失败：" + e.message + "</p>";
  }
}
$("btn-refresh-gallery").onclick = loadGallery;
$("gallery-type").onchange = loadGallery;

/* ---- 启动 ---- */
loadStatus();
loadLive();
loadGallery();
syncRecordStatus();
setInterval(syncRecordStatus, 10000);
