// Optional browser capabilities are isolated so the live feed works without them.
(() => {
  const byId = id => document.getElementById(id);
  const notice = text => { byId("notice").textContent = text; };
  const listen = byId("voice");
  const button = byId("alerts");
  const install = byId("install");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition;
  listen.onclick = () => {
    if (!Recognition) {
      byId("answer").textContent = "Voice input is unavailable in this browser. Type your question instead.";
      return;
    }
    if (recognition) return recognition.stop();
    const service = recognition = new Recognition();
    service.lang = "en-IN";
    service.interimResults = false;
    let heard = false;
    service.onstart = () => {
      listen.setAttribute("aria-pressed","true");
      byId("answer").textContent = "Listening… Ask a question about this match.";
    };
    service.onresult = event => {
      const words = event.results[0][0].transcript.trim().slice(0,240);
      if (!words) return;
      heard = true;
      byId("question").value = words;
      byId("askForm").requestSubmit();
    };
    const fail = () => {
      heard = true;
      byId("answer").textContent = "Voice input failed. Check microphone permission or type your question.";
    };
    service.onerror = fail;
    service.onend = () => {
      if (!heard) byId("answer").textContent = "No speech heard. Try again or type your question.";
      recognition = null;
      listen.setAttribute("aria-pressed","false");
    };
    try { service.start(); } catch { fail(); service.onend(); }
  };

  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    install.hidden = false;
    install.onclick = async () => {
      install.hidden = true;
      await event.prompt();
    };
  });

  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  let registration;
  function showSubscription(enabled) {
    button.setAttribute("aria-pressed", String(enabled));
    button.querySelector("span").textContent = enabled ? "Alerts on" : "Wicket alerts";
  }
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready).then(async ready => {
      registration = ready;
      if (supported) showSubscription(!!(await ready.pushManager.getSubscription()));
    }).catch(() => notice("Offline setup unavailable. Live scores still work."));
  }
  button.onclick = async () => {
    if (!supported) return notice("Push is unavailable here. Try a supported browser or an installed home screen app.");
    if (!registration) return notice("Notification setup is still loading. Try again shortly.");
    button.disabled = true;
    try {
      if (Notification.permission === "default") await Notification.requestPermission();
      const manager = registration.pushManager;
      const current = await manager.getSubscription();
      if (current) {
        await request("matches/demo/push/remove", {
          method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({endpoint:current.endpoint})
        });
        await current.unsubscribe();
        showSubscription(false);
        return notice("Wicket alerts turned off.");
      }
      if (Notification.permission !== "granted") return notice("Notifications are off. Allow them in browser settings to receive alerts.");
      const {publicKey} = await request("matches/demo/push/key");
      const sub = await manager.subscribe({userVisibleOnly:true, applicationServerKey:publicKey});
      try {
        const {endpoint, keys} = sub.toJSON();
        await request("matches/demo/push", {
          method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({endpoint,keys})
        });
      } catch (error) {
        await sub.unsubscribe();
        throw error;
      }
      showSubscription(true);
      notice("Wicket alerts are on for the demo match. Tap again to stop.");
    } catch {
      notice("Unable to change alerts. Check your connection and notification settings.");
    } finally {
      button.disabled = false;
    }
  };
})();
