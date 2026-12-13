/* WEZEST 3D 라운지 — 🔔 웹푸시 알림 켜기/끄기 (브라우저 쪽)
 *
 * index.html 이 이 파일 하나만 불러 쓴다.  화면에 필요한 스타일도 여기서 넣어
 * 두어서, index.html 에는 <script src="/push-client.js" defer> 한 줄과
 * 헤더(#menu 안)의 버튼 하나만 있으면 된다.
 *
 * 알림 기본값은 '켜짐'.  입장해서 이름이 정해지면 조용히 켜 두고,
 * 사용자가 직접 '알림 끄기'를 누른 경우에만 꺼진 채로 둔다.
 *
 * 아이폰(iOS 16.4 이상)은 '홈 화면에 추가'한 앱에서만 웹푸시가 된다.
 * 사파리 탭에서 누르면 그 방법을 차근차근 알려 준다.
 */
(function () {
  "use strict";

  var SW_PATH = "sw.js";
  var S = { ready: false, on: false, busy: false, devices: 0, autoDone: false,
            name: "", reg: null, key: null, syncedAt: 0 };
  var PREF_KEY = "wezest3d.push.pref";     /* 알림 기본값은 '켜짐' */
  var NAME_KEY = "wezest3d.name";

  function prefOff() {
    try { return localStorage.getItem(PREF_KEY) === "off"; } catch (e) { return false; }
  }

  function savePref(onNow) {
    try { localStorage.setItem(PREF_KEY, onNow ? "on" : "off"); } catch (e) {}
  }

  function cookieGet(k) {
    try {
      var m = document.cookie.match(new RegExp("(?:^|; )" + k + "=([^;]*)"));
      return m ? decodeURIComponent(m[1]) : "";
    } catch (e) { return ""; }
  }

  function savedName() {
    try { return localStorage.getItem(NAME_KEY) || cookieGet("wezest3d_name") || ""; }
    catch (e) { return ""; }
  }

  /* ------------------------------------------------------------ 작은 도구 */
  function $(id) { return document.getElementById(id); }

  function ready(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fn);
    else fn();
  }

  function isIOS() {
    var ua = navigator.userAgent || "";
    if (/iPad|iPhone|iPod/.test(ua)) return true;
    return navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;   /* 아이패드 */
  }

  function standalone() {
    if (navigator.standalone === true) return true;
    try {
      return !!(window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    } catch (e) { return false; }
  }

  function supported() {
    return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  }

  function loginOpen() {                    /* 아직 이름으로 입장하기 전인가 */
    var s = $("startScrim");
    return !!(s && s.classList.contains("open"));
  }

  function api(method, path, body) {
    var opt = { method: method, headers: {}, credentials: "same-origin" };
    if (body !== undefined) {
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(body);
    }
    return fetch(path, opt).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (json) {
        if (!res.ok) {
          var err = new Error((json && json.error) || ("error " + res.status));
          err.status = res.status;
          throw err;
        }
        return json || {};
      });
    });
  }

  function toast(text) {
    var old = $("pushToast");
    if (old) old.remove();
    var n = document.createElement("div");
    n.id = "pushToast";
    n.className = "push-toast";
    n.textContent = text;
    document.body.appendChild(n);
    requestAnimationFrame(function () { n.classList.add("on"); });
    setTimeout(function () {
      n.classList.remove("on");
      setTimeout(function () { n.remove(); }, 260);
    }, 2600);
  }

  function b64ToU8(base64url) {
    var pad = "=".repeat((4 - (base64url.length % 4)) % 4);
    var b64 = (base64url + pad).replace(/-/g, "+").replace(/_/g, "/");
    var raw = atob(b64);
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
    return out;
  }

  function b64url(buffer) {
    if (!buffer) return "";
    var bytes = new Uint8Array(buffer);
    var text = "";
    for (var i = 0; i < bytes.length; i += 1) text += String.fromCharCode(bytes[i]);
    return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  /* --------------------------------------------------------------- 스타일 */
  var CSS = [
    "#pushBtn{display:inline-flex;align-items:center;justify-content:center;gap:5px;",
    "height:38px;padding:0 13px;border-radius:999px;border:1px solid rgba(190,160,120,.28);",
    "background:rgba(255,255,255,.93);color:#3d2c1e;font-family:inherit;font-size:15px;",
    "font-weight:800;box-shadow:0 4px 14px rgba(90,64,36,.11);cursor:pointer;white-space:nowrap;",
    "line-height:1}",
    "#pushBtn:active{transform:scale(.97)}",
    "#pushBtn .push-lbl{font-size:12.5px;font-weight:800;letter-spacing:-.01em}",
    "#pushBtn.on{background:#fff3d6;border-color:rgba(224,169,76,.9)}",
    "#pushBtn.busy{opacity:.55}",
    "@media(max-width:430px){#pushBtn .push-lbl{display:none}#pushBtn{padding:0 10px}}",
    ".push-back{position:fixed;inset:0;z-index:9998;display:flex;align-items:flex-end;",
    "justify-content:center;background:rgba(74,58,44,.45);padding:0}",
    "@media(min-width:560px){.push-back{align-items:center;padding:20px}}",
    ".push-sheet{width:100%;max-width:440px;background:#fffdf7;color:#3d2c1e;",
    "border-radius:24px 24px 0 0;padding:20px 20px calc(20px + env(safe-area-inset-bottom));",
    "box-shadow:0 -12px 40px rgba(60,40,20,.28);font-family:inherit;max-height:88vh;overflow:auto}",
    "@media(min-width:560px){.push-sheet{border-radius:24px}}",
    ".push-sheet h3{margin:0 0 6px;font-size:17.5px;font-weight:900;letter-spacing:-.02em;color:#4a3423}",
    ".push-sheet p{margin:0 0 12px;font-size:13.5px;line-height:1.6;color:#7a6750}",
    ".push-sheet ol{margin:0 0 14px;padding-left:20px;font-size:13.5px;line-height:1.8;color:#3d2c1e}",
    ".push-sheet ol b{font-weight:900}",
    ".push-actions{display:flex;flex-direction:column;gap:8px;margin-top:6px}",
    ".push-btn{border-radius:999px;padding:12px 16px;font-size:14px;font-weight:800;",
    "border:1px solid #e0cda6;background:#fff;color:#6b563e;cursor:pointer;font-family:inherit}",
    ".push-btn.primary{background:#5a4632;border-color:#5a4632;color:#fff6e6}",
    ".push-btn.quiet{background:transparent;border-color:transparent;color:#8a755c}",
    ".push-toast{position:fixed;left:50%;bottom:calc(24px + env(safe-area-inset-bottom));",
    "transform:translate(-50%,14px);z-index:9999;max-width:88vw;padding:11px 18px;border-radius:999px;",
    "background:rgba(74,58,44,.95);color:#fff6e6;font-size:13px;font-weight:700;line-height:1.45;",
    "text-align:center;opacity:0;transition:opacity .22s,transform .22s;pointer-events:none;",
    "box-shadow:0 10px 26px rgba(60,40,20,.24)}",
    ".push-toast.on{opacity:1;transform:translate(-50%,0)}"
  ].join("");

  function installCSS() {
    if ($("pushStyles")) return;
    var st = document.createElement("style");
    st.id = "pushStyles";
    st.textContent = CSS;
    document.head.appendChild(st);
  }

  /* ------------------------------------------------------------------ 상태 */
  function paint() {
    var b = $("pushBtn");
    if (!b) return;
    b.classList.toggle("on", S.on);
    b.classList.toggle("busy", S.busy);
    b.setAttribute("aria-pressed", S.on ? "true" : "false");
    var icon = b.querySelector(".push-ic");
    var label = b.querySelector(".push-lbl");
    if (icon) icon.textContent = S.on ? "🔔" : "🔕";
    if (label) label.textContent = S.on ? "알림 켜짐" : "알림 켜기";
    b.setAttribute("aria-label", S.on ? "알림 끄기" : "알림 켜기");
    b.title = S.on ? "알림 끄기" : "알림 켜기";
  }

  /* -------------------------------------------------------------- 시트(안내) */
  function closeSheet() {
    var n = $("pushSheet");
    if (n) n.remove();
  }

  function sheet(title, html, buttons) {
    closeSheet();
    var back = document.createElement("div");
    back.id = "pushSheet";
    back.className = "push-back";
    var card = document.createElement("div");
    card.className = "push-sheet";
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-modal", "true");
    var h = document.createElement("h3");
    h.textContent = title;
    card.appendChild(h);
    var body = document.createElement("div");
    body.innerHTML = html;
    card.appendChild(body);
    var acts = document.createElement("div");
    acts.className = "push-actions";
    (buttons || []).forEach(function (item) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "push-btn" + (item.kind ? " " + item.kind : "");
      b.textContent = item.text;
      b.addEventListener("click", function () {
        if (item.close !== false) closeSheet();
        if (item.onClick) item.onClick();
      });
      acts.appendChild(b);
    });
    card.appendChild(acts);
    back.appendChild(card);
    back.addEventListener("click", function (ev) { if (ev.target === back) closeSheet(); });
    document.body.appendChild(back);
    return card;
  }

  function guideIOS() {
    sheet(
      "📲 아이폰에서는 홈 화면 앱에서 열어야 해요",
      "<p>사파리 탭에서 열린 페이지는 아이폰이 알림을 막아 두었어요. " +
        "아래처럼 <b>홈 화면에 추가</b>한 다음, 그 아이콘으로 열면 알림이 와요.</p>" +
        "<ol>" +
        "<li>사파리 아래쪽 <b>공유 버튼(□↑)</b>을 눌러요</li>" +
        "<li>목록에서 <b>홈 화면에 추가</b>를 골라요</li>" +
        "<li>홈 화면에 생긴 <b>WEZEST 라운지</b> 아이콘을 눌러 열어요</li>" +
        "<li>그 화면 위쪽 <b>🔔 알림 켜기</b>를 누르고 <b>허용</b>을 골라요</li>" +
        "</ol>" +
        "<p>이미 홈 화면에 추가해 두었다면, 그 아이콘으로 다시 열어 주세요.</p>",
      [{ text: "알겠어요", kind: "primary" }]
    );
  }

  function guideUnsupported() {
    sheet(
      "이 브라우저에서는 알림을 켤 수 없어요",
      "<p>휴대폰·컴퓨터의 <b>최신 크롬이나 사파리</b>에서 열면 알림을 켤 수 있어요. " +
        "아이폰은 <b>홈 화면에 추가</b>한 앱에서만 알림이 와요.</p>",
      [{ text: "알겠어요", kind: "primary" }]
    );
  }

  function guideBlocked() {
    sheet(
      "알림이 막혀 있어요",
      "<p>이 사이트의 알림을 한 번 꺼 두어서 브라우저가 다시 물어보지 않아요.</p>" +
        "<ol>" +
        "<li>주소창 옆 <b>사이트 설정</b>(또는 아이폰은 설정 앱 → 알림 → WEZEST 라운지)을 열어요</li>" +
        "<li><b>알림</b>을 <b>허용</b>으로 바꿔요</li>" +
        "<li>이 화면으로 돌아와 <b>🔔 알림 켜기</b>를 다시 눌러요</li>" +
        "</ol>",
      [{ text: "알겠어요", kind: "primary" }]
    );
  }

  function panel() {
    var rows =
      "<p>다른 파트너가 라운지에 들어오면 이 기기로 알림이 와요. " +
      (S.devices ? "<b>지금 " + S.devices + "대 기기</b>에 켜져 있어요."
                : "<b>아직 이 이름으로 등록된 기기가 없어요.</b> 아래 테스트 알림으로 확인해 보세요.") +
      "</p>" +
      "<p>매일 <b>아침 8시</b>에는 것모닝 인증, <b>밤 10시</b>에는 10코어·코인 알림도 와요.</p>" +
      '<p style="font-size:12px">라운지에 누가 들어오면 알려 드려요 · 내가 들어온 것은 나에게 오지 않아요</p>';
    sheet("🔔 알림이 켜져 있어요", rows, [
      {
        text: "테스트 알림 보내기",
        onClick: function () {
          S.busy = true; paint();
          api("POST", "api/push/test", { name: S.name }).then(function () {
            toast("테스트 알림을 보냈어요. 잠시 뒤 알림이 와요!");
          }).catch(function (err) {
            toast((err && err.message) || "테스트 알림을 보내지 못했어요");
          }).then(function () { S.busy = false; paint(); });
        }
      },
      { text: "알림 끄기", kind: "quiet", onClick: function () { off(); } },
      { text: "닫기", kind: "quiet" }
    ]);
  }

  /* ------------------------------------------------------------ 켜기 / 끄기 */
  function ensureReg() {
    if (S.reg) return Promise.resolve(S.reg);
    return navigator.serviceWorker.register(SW_PATH, { scope: "./" }).then(function (reg) {
      S.reg = reg;
      return navigator.serviceWorker.ready.then(function () { return reg; });
    });
  }

  function postSubscription(sub) {
    return api("POST", "api/push/subscribe", {
      name: S.name,
      endpoint: sub.endpoint,
      keys: {
        p256dh: sub.getKey("p256dh") ? b64url(sub.getKey("p256dh")) : "",
        auth: sub.getKey("auth") ? b64url(sub.getKey("auth")) : ""
      },
      ua: navigator.userAgent
    }).then(function (res) {
      S.devices = (res && res.devices) || 1;
      S.on = true;
      paint();
      return res;
    });
  }

  function getKey() {
    if (S.key) return Promise.resolve(S.key);
    return api("GET", "api/push/vapid_key").then(function (res) {
      S.key = res.public_key;
      return S.key;
    });
  }

  /* 브라우저에 저장된 구독이 '지금 서버 공개키'로 만들어진 것인지 본다.
     서버 VAPID 키가 바뀌면(표를 새로 만들었거나 환경이 바뀌었을 때) 예전 구독은
     푸시 서비스에서 403 으로 **조용히** 거절된다 — 알림이 안 오는 가장 흔한 이유였다.
     그때는 예전 구독을 버리고 새 키로 다시 구독한다. */
  function sameKey(sub, keyB64) {
    if (!sub || !sub.options || !sub.options.applicationServerKey) return true;
    try {
      var have = new Uint8Array(sub.options.applicationServerKey);
      var want = b64ToU8(keyB64);
      if (have.length !== want.length) return false;
      for (var i = 0; i < have.length; i += 1) if (have[i] !== want[i]) return false;
      return true;
    } catch (e) { return true; }
  }

  function subscribeWith(reg, key) {
    return reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: b64ToU8(key)
    });
  }

  /* 지금 서버 공개키에 맞는 구독을 돌려준다 (필요하면 예전 것을 버리고 새로 만든다). */
  function ensureSub(reg, key) {
    if (!key) return Promise.reject(new Error("알림 열쇠를 받지 못했어요"));
    return reg.pushManager.getSubscription().then(function (sub) {
      if (!sub) return subscribeWith(reg, key);
      if (sameKey(sub, key)) return sub;
      return sub.unsubscribe().then(function () {
        return subscribeWith(reg, key);
      }).catch(function () { return subscribeWith(reg, key); });
    });
  }

  function on(silent) {
    if (S.busy) return;
    if (!S.name) {
      if (!silent) toast("이름으로 입장한 다음 알림을 켤 수 있어요");
      return;
    }
    if (!supported()) {
      if (silent) return;
      if (isIOS() && !standalone()) guideIOS();
      else guideUnsupported();
      return;
    }
    /* 아이폰 사파리 탭에서는 홈 화면 앱으로 열어야 한다 — 권한을 묻기 전에 안내 먼저 */
    if (isIOS() && !standalone()) { if (!silent) guideIOS(); return; }
    if (Notification.permission === "denied") {
      if (!silent) guideBlocked();
      return;
    }

    S.busy = true; paint();
    /* 서버에서 VAPID 공개키를 미리 받아 둔다 — 아이폰은 누른 직후에
       구독을 만들어야 해서, 권한 창 뒤에 네트워크를 기다리지 않게. */
    var keyReady = getKey().catch(function () { return null; });
    var ask = Notification.permission === "granted"
      ? Promise.resolve("granted")
      : Notification.requestPermission();

    ask.then(function (perm) {
      if (perm !== "granted") {
        S.busy = false; paint();
        if (silent) return null;                  /* 자동 시도는 조용히 넘어간다 */
        if (perm === "denied") guideBlocked();
        else toast("알림을 켜지 않았어요. 언제든 다시 켤 수 있어요.");
        return null;
      }
      return ensureReg()
        .then(function (reg) {
          return keyReady.then(function (key) { return key || getKey(); })
            .then(function (key) { return ensureSub(reg, key); });
        })
        .then(postSubscription)
        .then(function () {
          S.busy = false; paint();
          savePref(true);
          if (!silent) toast("알림을 켰어요! 파트너가 들어오면 알려 드릴게요.");
        });
    }).catch(function (err) {
      S.busy = false; paint();
      if (err && (err.status === 401 || err.name === "NotAllowedError")) {
        if (isIOS() && !standalone()) { if (!silent) guideIOS(); return; }
      }
      if (!silent) toast((err && err.message) || "알림을 켜지 못했어요. 잠시 뒤 다시 눌러 주세요.");
    });
  }

  function off() {
    if (S.busy) return;
    S.busy = true; paint();
    savePref(false);
    var endpoint = "";
    Promise.resolve()
      .then(function () {
        return navigator.serviceWorker.getRegistration
          ? navigator.serviceWorker.getRegistration() : null;
      })
      .then(function (reg) {
        if (!reg) return null;
        return reg.pushManager.getSubscription();
      })
      .then(function (sub) {
        if (!sub) return null;
        endpoint = sub.endpoint;
        return sub.unsubscribe().then(function () { return endpoint; });
      })
      .then(function (ep) {
        if (!ep) return null;
        return api("POST", "api/push/unsubscribe", { name: S.name, endpoint: ep });
      })
      .then(function (res) {
        S.on = false;
        S.devices = (res && res.devices) || 0;
        S.busy = false; paint();
        savePref(false);                       /* 직접 끄면 그 상태가 남는다 */
        toast("알림을 껐어요.");
      })
      .catch(function (err) {
        S.busy = false; paint();
        toast((err && err.message) || "알림을 끄지 못했어요");
      });
  }

  /* 시작할 때: 이미 켜 둔 기기인지 서버에 물어보고 버튼 모양을 맞춘다.
     (브라우저 구독은 남아 있는데 서버 기록이 비었으면 조용히 다시 알린다.) */
  function sync(force) {
    if (!supported() || !S.name) { paint(); return; }
    if (prefOff()) { paint(); return; }                    /* 직접 끈 사람은 건드리지 않는다 */
    if (Notification.permission !== "granted") { paint(); return; }
    var now = Date.now();
    if (!force && S.syncedAt && now - S.syncedAt < 10 * 60 * 1000) { paint(); return; }
    S.syncedAt = now;
    ensureReg()
      .then(function (reg) {
        return getKey()
          .then(function (key) { return ensureSub(reg, key); })
          .then(postSubscription)
          .catch(function () {
            /* 열쇠를 못 받아도, 이미 있는 구독은 서버에 다시 알려 둔다 */
            return reg.pushManager.getSubscription().then(function (sub) {
              if (sub) return postSubscription(sub).catch(function () {
                S.on = true; paint();          /* 잠깐 서버가 안 되면 버튼만 켜 둔다 */
              });
              paint();
            });
          });
      })
      .then(function () {
        return api("GET", "api/push/status?name=" + encodeURIComponent(S.name));
      })
      .then(function (res) {
        S.devices = (res && res.devices) || 0;
        if (S.devices > 0) S.on = true;
        paint();
      })
      .catch(function () { paint(); });
  }

  /* ------------------------------------------------- 자동으로 켜 두기(기본 켜짐)
     이름으로 입장한 상태면, 사용자가 직접 끈 적이 없는 한 알림을 켜 둔다.
     브라우저가 '불러오자마자 물어보기'를 막으면, 첫 터치 때 한 번 더 시도한다. */
  function firstTap(fn) {
    var done = false;
    function kick() {
      if (done) return;
      done = true;
      document.removeEventListener("pointerdown", kick, true);
      document.removeEventListener("touchstart", kick, true);
      document.removeEventListener("keydown", kick, true);
      fn();
    }
    document.addEventListener("pointerdown", kick, true);
    document.addEventListener("touchstart", kick, true);
    document.addEventListener("keydown", kick, true);
  }

  function autoEnable(tries) {
    if (S.autoDone || prefOff() || S.busy) return;
    if (!supported()) return;
    if (!S.name || loginOpen()) {                          /* 입장 전에는 조용히 기다린다 */
      if ((tries || 0) < 24) setTimeout(function () { autoEnable((tries || 0) + 1); }, 700);
      return;
    }
    if (Notification.permission === "denied") return;      /* 브라우저가 막은 건 건드리지 않는다 */
    if (Notification.permission === "granted") { sync(true); return; }
    S.autoDone = true;
    if (isIOS() && !standalone()) {
      /* 아이폰 사파리 탭: 홈 화면 앱으로 열어야 해서, 첫 터치 때 한 번만 안내 */
      firstTap(function () {
        if (!prefOff() && Notification.permission === "default") guideIOS();
      });
      return;
    }
    on(true);
    /* 권한 창이 자동으로 뜨지 않았다면 첫 터치 때 다시 (사람이 만진 뒤엔 브라우저도 허락한다) */
    setTimeout(function () {
      if (Notification.permission === "default" && !prefOff()) {
        firstTap(function () {
          if (!prefOff() && Notification.permission === "default") on();
        });
      }
    }, 1200);
  }

  /* ------------------------------------------------------------------ 시작 */
  function start() {
    installCSS();
    var b = $("pushBtn");
    if (!b) return;
    S.name = savedName();
    S.on = supported() && Notification.permission === "granted" && !prefOff();
    paint();
    b.addEventListener("click", function () {
      if (S.on) { if (Notification.permission === "granted") panel(); else on(); return; }
      on();
    });
    if (!supported()) return;              /* 버튼은 보이되, 누르면 안내가 나오게 */
    ensureReg().catch(function () {});      /* 서비스 워커는 미리 등록해 둔다 */
    sync();
    autoEnable(0);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState !== "visible" || S.busy || !S.name) return;
      sync();
    });
  }

  /* index.html 이 입장할 때 부른다 — 그때부터 이 이름으로 구독을 묶는다. */
  function identify(name) {
    var n = String(name || "").trim();
    if (!n || n === "게스트") { S.name = ""; paint(); return; }
    var changed = !!S.name && S.name !== n;
    S.name = n;
    if (supported() && !prefOff()) {
      if (Notification.permission === "granted") sync(true);
      else if (!S.autoDone) { S.autoDone = false; autoEnable(0); }
    }
    if (changed) toast("🔔 이 기기 알림을 " + n + "님 이름으로 맞췄어요");
  }

  window.WezestPush = { on: on, off: off, sync: sync, identify: identify, guide: guideIOS };

  ready(function () {
    try { start(); } catch (e) { /* 알림이 안 되어도 앱은 그대로 쓴다 */ }
  });
})();
