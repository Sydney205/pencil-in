/* PencilIn: service worker registration, install button, offline banner,
   and keyboard handling for the event popovers. No dependencies. */
(function () {
  "use strict";

  // ---- Light / dark theme ----
  // No saved choice: follow the system. The switch flips to the other theme; picking
  // the one the system already uses forgets the choice, so it follows the system again.
  var root = document.documentElement;
  var systemDark = window.matchMedia("(prefers-color-scheme: dark)");
  var themeMeta = document.querySelector('meta[name="theme-color"]');

  function currentTheme() {
    return root.getAttribute("data-theme") || (systemDark.matches ? "dark" : "light");
  }
  function syncThemeColor() {
    if (themeMeta) themeMeta.setAttribute("content", currentTheme() === "dark" ? "#0a1c1b" : "#dde3de");
  }
  function setTheme(theme) {
    var system = systemDark.matches ? "dark" : "light";
    try {
      if (theme === system) localStorage.removeItem("theme");
      else localStorage.setItem("theme", theme);
    } catch (e) {}
    if (theme === system) root.removeAttribute("data-theme");
    else root.setAttribute("data-theme", theme);
    syncThemeColor();
  }
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      setTheme(currentTheme() === "dark" ? "light" : "dark");
    });
  });
  if (systemDark.addEventListener) systemDark.addEventListener("change", syncThemeColor);
  syncThemeColor();

  // ---- Service worker (makes the app installable and usable offline) ----
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function (err) {
        console.warn("Service worker registration failed:", err);
      });
    });
  }

  // ---- Install button ----
  var installBtn = document.getElementById("install-btn");
  var dialog = document.getElementById("install-dialog");
  var deferredPrompt = null;

  var isStandalone =
    window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
  var isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

  function showInstall() {
    if (installBtn && !isStandalone) installBtn.hidden = false;
  }

  // Chrome, Edge, Samsung Internet, Android: the browser hands us an install prompt.
  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    showInstall();
  });

  // iPhone/iPad Safari has no prompt: show the "Add to Home Screen" steps instead.
  if (isIOS) showInstall();

  if (installBtn) {
    installBtn.addEventListener("click", function () {
      if (deferredPrompt) {
        deferredPrompt.prompt();
        deferredPrompt.userChoice.finally(function () {
          deferredPrompt = null;
          installBtn.hidden = true;
        });
      } else if (dialog && typeof dialog.showModal === "function") {
        dialog.showModal();
      }
    });
  }

  window.addEventListener("appinstalled", function () {
    if (installBtn) installBtn.hidden = true;
  });

  // ---- New-event notifications (web push) ----
  var notifyCard = document.getElementById("notify-card");
  var notifySwitch = document.getElementById("notify-switch");
  var notifyHint = document.getElementById("notify-hint");
  var notifyIcon = document.getElementById("notify-icon");
  var DEFAULT_HINT = notifyHint ? notifyHint.textContent : "";
  var pushKey = null;

  function b64ToBytes(b64) {
    var pad = "=".repeat((4 - (b64.length % 4)) % 4);
    var raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    var out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function sameKey(sub) {
    var k = sub && sub.options && sub.options.applicationServerKey;
    if (!k) return true;
    var a = new Uint8Array(k), b = b64ToBytes(pushKey);
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }
  function postJSON(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  }
  function showNotify(on, hint) {
    notifySwitch.classList.toggle("is-on", on);
    notifySwitch.setAttribute("aria-checked", on ? "true" : "false");
    notifyCard.classList.toggle("is-on", on);
    notifyIcon.classList.toggle("is-on", on);
    notifyIcon.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-' + (on ? "bell" : "bell-off") + '"></use></svg>';
    notifyHint.textContent = hint || (on ? "On. You'll get a notification here when a new event is added." : DEFAULT_HINT);
  }
  function pushRegistration() {
    return navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(function () {
      return navigator.serviceWorker.ready;
    });
  }

  if (notifyCard && notifySwitch) {
    fetch("/api/push/key").then(function (r) { return r.ok ? r.json() : null; }).then(function (cfg) {
      if (!cfg || !cfg.publicKey) return;
      pushKey = cfg.publicKey;
      notifyCard.hidden = false;
      var supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
      if (!supported) {
        notifySwitch.disabled = true;
        showNotify(false, isIOS && !isStandalone
          ? "On iPhone and iPad, install PencilIn first (Share, then Add to Home Screen), then open it from your Home Screen to turn alerts on."
          : "This browser can't show notifications. Try Chrome, Edge, Firefox or Safari.");
        return;
      }
      if (Notification.permission === "denied") {
        showNotify(false, "Notifications are blocked for this site. Allow them in your browser's site settings, then reload.");
      }
      pushRegistration().then(function (reg) { return reg.pushManager.getSubscription(); }).then(function (sub) {
        if (sub && !sameKey(sub)) { sub.unsubscribe(); sub = null; }  // server keys changed
        if (sub && Notification.permission === "granted") {
          showNotify(true);
          postJSON("/api/push/subscribe", sub.toJSON()).catch(function () {});  // keep the server's list fresh
        } else if (Notification.permission !== "denied") {
          showNotify(false);
        }
      }).catch(function () {});
    }).catch(function () {});

    notifySwitch.addEventListener("click", function () {
      if (notifySwitch.disabled || !pushKey) return;
      var turningOn = notifySwitch.getAttribute("aria-checked") !== "true";
      notifySwitch.disabled = true;
      var done = function () { notifySwitch.disabled = false; };
      if (turningOn) {
        Notification.requestPermission().then(function (perm) {
          if (perm !== "granted") {
            showNotify(false, perm === "denied"
              ? "Notifications are blocked for this site. Allow them in your browser's site settings, then reload."
              : DEFAULT_HINT);
            return;
          }
          return pushRegistration().then(function (reg) {
            return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(pushKey) });
          }).then(function (sub) {
            return postJSON("/api/push/subscribe", sub.toJSON()).then(function (r) {
              if (!r.ok) throw new Error("subscribe failed");
              showNotify(true);
            });
          });
        }).catch(function () {
          showNotify(false, "Couldn't turn on alerts. Check your connection and try again.");
        }).then(done);
      } else {
        pushRegistration().then(function (reg) { return reg.pushManager.getSubscription(); }).then(function (sub) {
          if (!sub) return;
          var endpoint = sub.endpoint;
          return sub.unsubscribe().then(function () {
            return postJSON("/api/push/unsubscribe", { endpoint: endpoint }).catch(function () {});
          });
        }).then(function () { showNotify(false); }).catch(function () {}).then(done);
      }
    });
  }

  // ---- Offline banner ----
  var offlineBar = document.getElementById("offline-bar");
  function updateOnline() {
    if (offlineBar) offlineBar.hidden = navigator.onLine;
  }
  window.addEventListener("online", updateOnline);
  window.addEventListener("offline", updateOnline);
  updateOnline();

  // ---- Event popovers: Escape closes, focus moves into the dialog ----
  function openPopover() {
    var id = decodeURIComponent(location.hash.slice(1));
    if (!id || id === "close") return null;
    var layer = document.getElementById(id);
    return layer && layer.classList.contains("popover-layer") ? layer : null;
  }

  function focusPopover() {
    var layer = openPopover();
    if (!layer) return;
    var target = layer.querySelector(".popover-tools .icon-btn:last-child") || layer.querySelector("a, button");
    if (target) target.focus({ preventScroll: true });
  }

  window.addEventListener("hashchange", focusPopover);
  focusPopover();

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && openPopover()) {
      event.preventDefault();
      location.hash = "close"; // no element has this id, so every popover closes
    }
  });
})();
