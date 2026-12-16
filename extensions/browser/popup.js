const msg = (key, fallback = "") => chrome.i18n.getMessage(key) || fallback;

document.getElementById("connect").textContent = msg("connect", "Reconnect");
document.getElementById("disconnect").textContent = msg(
  "disconnect",
  "Disconnect & unpair",
);
document.getElementById("release-label").textContent = msg(
  "release",
  "Release current tab",
);
document.getElementById("release-hint").textContent = msg("releaseHint");
document.getElementById("show-tab-label").textContent = msg(
  "showTab",
  "Jump to tab",
);
document.getElementById("controlled-label").textContent = msg(
  "controlledTabLabel",
  "Controlled tab",
);
document.getElementById("help").textContent = msg("help");

function hostOf(raw) {
  if (!raw) return "";
  try {
    return new URL(raw).host;
  } catch {
    return raw;
  }
}

function update(result) {
  const connected = Boolean(result?.connected);
  const controlling = Boolean(connected && result?.controlling);
  const tab = result?.tab || null;

  const badge = document.getElementById("badge");
  const badgeLabel = document.getElementById("badge-label");
  const statusEl = document.getElementById("status");
  const card = document.querySelector(".status-card");
  const tabSection = document.getElementById("tab-section");
  const tabTitle = document.getElementById("tab-title");
  const tabHost = document.getElementById("tab-host");
  const showTabBtn = document.getElementById("show-tab");
  const releaseBox = document.getElementById("release-box");
  const connectBtn = document.getElementById("connect");

  badge.className = "badge";
  if (!connected) {
    badge.classList.add("badge-offline");
    badgeLabel.textContent = msg("badgeOffline", "OFFLINE");
    statusEl.textContent = msg("disconnected", "Disconnected");
  } else if (controlling) {
    badge.classList.add("badge-active");
    badgeLabel.textContent = msg("badgeActive", "LIVE");
    statusEl.textContent = msg("controllingStatus", "Controlling active tab");
  } else {
    badge.classList.add("badge-idle");
    badgeLabel.textContent = msg("badgeIdle", "IDLE");
    statusEl.textContent = msg("connected", "Connected to Suzent");
  }

  card.classList.toggle("card-controlling", controlling);
  tabSection.hidden = !connected;
  releaseBox.hidden = !controlling;
  showTabBtn.hidden = !controlling;
  connectBtn.disabled = connected;

  if (controlling && tab) {
    tabTitle.textContent = tab.title || tab.url || "";
    tabTitle.classList.remove("tab-title-muted");
    const host = hostOf(tab.url);
    tabHost.textContent = host;
    tabHost.hidden = !host;
  } else if (connected) {
    tabTitle.textContent = msg(
      "noControlledTab",
      "No tab attached — Suzent is idle.",
    );
    tabTitle.classList.add("tab-title-muted");
    tabHost.textContent = "";
    tabHost.hidden = true;
  }
}

chrome.runtime.sendMessage({ type: "status" }, update);

for (const [id, type] of [
  ["connect", "connect"],
  ["disconnect", "disconnect"],
  ["release", "release"],
  ["show-tab", "focus_tab"],
]) {
  document.getElementById(id).onclick = () =>
    chrome.runtime.sendMessage({ type }, update);
}
