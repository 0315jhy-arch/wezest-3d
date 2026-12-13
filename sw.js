/* WEZEST 3D 라운지 — 웹푸시 서비스 워커
 *
 * 앱이 닫혀 있어도 알림을 받아 띄우고, 알림을 누르면 앱을 연다.
 * 캐시·오프라인 기능은 일부러 넣지 않는다 (앱 화면은 늘 서버에서 새로 받는다).
 */

self.addEventListener("install", function (event) {
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(self.clients.claim());
});

function readData(event) {
  if (!event.data) return {};
  try {
    var parsed = event.data.json();
    return parsed && typeof parsed === "object" ? parsed : { body: String(parsed) };
  } catch (e) {
    try {
      return { body: event.data.text() };
    } catch (e2) {
      return {};
    }
  }
}

self.addEventListener("push", function (event) {
  var data = readData(event);
  var title = data.title || "WEZEST 3D 라운지";
  var kind = data.kind || "notice";
  var options = {
    body: data.body || "새 소식이 있어요",
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    lang: "ko",
    /* tag: 같은 종류의 알림은 미리 쌓지 않고 하나로 교체한다.
       renotify: 교체할 때도 소리·진동으로 다시 알린다(조용히 바뀌는 일이 없다). */
    tag: data.tag || ("w3d-" + kind),
    renotify: true,
    silent: false,
    vibrate: [110, 60, 110],
    requireInteraction: false,
    timestamp: Date.now(),
    data: { url: data.url || "./", kind: kind }
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

/* 알림을 누르면 앱을 열고, 그 알림에 맞는 자리(것모닝 카페 / 10코어 도장판)를 연다.
   이미 앱이 떠 있으면 그 화면에 알려서 새로 고침 없이 그 자리를 펼치게 한다. */
function placeOf(data) {
  if (!data) return {};
  if (data.kind === "morning_08") return { zone: "cafe" };
  if (data.kind === "night_22") return { open: "stamp" };
  return {};
}

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  var data = event.notification.data || {};
  var target = data.url || "./";
  var place = placeOf(data);
  var message = { type: "w3d-open", kind: data.kind || "" };
  if (place.zone) message.zone = place.zone;
  if (place.open) message.open = place.open;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
      for (var i = 0; i < list.length; i++) {
        var client = list[i];
        if (client.url.indexOf(self.registration.scope) === 0 && "focus" in client) {
          try { if (client.postMessage) client.postMessage(message); } catch (e) {}
          return client.focus();
        }
      }
      if (self.clients.openWindow) return self.clients.openWindow(target);
    })
  );
});

/* 브라우저가 구독을 새로 발급하면 서버에도 새 주소를 알려 준다.
   (이름은 서버가 예전 구독 주소로 찾아 이어 붙인다.) */
function b64url(buffer) {
  var bytes = new Uint8Array(buffer);
  var text = "";
  for (var i = 0; i < bytes.length; i++) text += String.fromCharCode(bytes[i]);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

self.addEventListener("pushsubscriptionchange", function (event) {
  var old = event.oldSubscription;
  var key = old && old.options && old.options.applicationServerKey;
  event.waitUntil(
    self.registration.pushManager
      .subscribe({ userVisibleOnly: true, applicationServerKey: key })
      .then(function (sub) {
        return fetch("api/push/subscribe", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            old_endpoint: old ? old.endpoint : "",
            endpoint: sub.endpoint,
            keys: {
              p256dh: b64url(sub.getKey("p256dh")),
              auth: b64url(sub.getKey("auth"))
            }
          })
        });
      })
      .catch(function () {})
  );
});
