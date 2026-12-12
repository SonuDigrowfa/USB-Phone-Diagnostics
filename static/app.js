const state = {
  selectedDevice: null,
  devices: [],
  lastReport: null,
  rawLogs: [],
  currentUser: null,
  autoScanTimer: null,
  bridgeUrl: null,
};

const BRIDGE_BASE = "http://127.0.0.1:8766";

function usbEndpoint(path) {
  return state.bridgeUrl ? `${state.bridgeUrl}${path}` : `/api${path}`;
}

const PHYSICAL_TESTS = [
  "Touchscreen",
  "Display / LCD",
  "Loudspeaker",
  "Earpiece",
  "Microphone",
  "Front / Rear Camera",
  "Charging Port",
  "Volume / Power Keys",
];

const adbStatusEl = document.getElementById("adb-status");
const fastbootStatusEl = document.getElementById("fastboot-status");
const iosStatusEl = document.getElementById("ios-status");
const shopBadgeEl = document.getElementById("shop-badge");
const adminLinkEl = document.getElementById("admin-link");
const logoutBtn = document.getElementById("logout-btn");
const autoscanToggle = document.getElementById("autoscan-toggle");
const copySummaryBtn = document.getElementById("copy-summary-btn");
const refreshBtn = document.getElementById("refresh-btn");
const deviceListEl = document.getElementById("device-list");
const deviceCountEl = document.getElementById("device-count");
const welcomeStateEl = document.getElementById("welcome-state");
const reportViewEl = document.getElementById("report-view");
const rescanBtn = document.getElementById("rescan-btn");
const printBtn = document.getElementById("print-btn");
const exportJsonBtn = document.getElementById("export-json-btn");
const screenshotBtn = document.getElementById("screenshot-btn");
const downloadShotEl = document.getElementById("download-shot");
const screenshotBoxEl = document.getElementById("screenshot-box");
const logFilterEl = document.getElementById("log-filter");
const toastEl = document.getElementById("toast");

function showToast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => toastEl.classList.add("hidden"), 3200);
}

function setKvList(containerId, items) {
  const el = document.getElementById(containerId);
  el.innerHTML = "";
  for (const [label, value] of items) {
    const dt = document.createElement("dt");
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.textContent = value !== null && value !== undefined && value !== "" ? String(value) : "N/A";
    el.appendChild(dt);
    el.appendChild(dd);
  }
}

function setBar(prefix, pct, subText, invertColors = false) {
  const labelEl = document.getElementById(`bar-${prefix}-label`);
  const fillEl = document.getElementById(`bar-${prefix}-fill`);
  const subEl = document.getElementById(`bar-${prefix}-sub`);

  if (pct === null || pct === undefined) {
    labelEl.textContent = "N/A";
    fillEl.style.width = "0%";
    subEl.textContent = subText || "N/A";
    return;
  }

  const clamped = Math.max(0, Math.min(100, Number(pct)));
  labelEl.textContent = `${clamped}%`;
  fillEl.style.width = `${clamped}%`;
  subEl.textContent = subText;

  let color = "var(--ok)";
  if (invertColors) {
    color = clamped <= 15 ? "var(--crit)" : clamped <= 30 ? "var(--warn)" : "var(--ok)";
  } else {
    color = clamped >= 90 ? "var(--crit)" : clamped >= 75 ? "var(--warn)" : "var(--ok)";
  }
  fillEl.style.background = color;
}

function initChecklist() {
  const grid = document.getElementById("checklist-grid");
  grid.innerHTML = "";
  for (const name of PHYSICAL_TESTS) {
    const row = document.createElement("div");
    row.className = "check-item";
    const span = document.createElement("span");
    span.textContent = name;
    const select = document.createElement("select");
    select.className = "check-select";
    for (const optVal of ["Untested", "Pass", "Fail"]) {
      const opt = document.createElement("option");
      opt.value = optVal;
      opt.textContent = optVal;
      select.appendChild(opt);
    }
    row.appendChild(span);
    row.appendChild(select);
    grid.appendChild(row);
  }
}

const connectorBannerEl = document.getElementById("connector-banner");
const retryBridgeBtn = document.getElementById("retry-bridge-btn");

async function checkEnvironment() {
  state.bridgeUrl = null;
  connectorBannerEl.classList.add("hidden");
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1200);
    const bRes = await fetch(`${BRIDGE_BASE}/status`, { signal: ctrl.signal });
    clearTimeout(timer);
    if (bRes.ok) {
      const bData = await bRes.json();
      if (bData.ok && bData.bridge) {
        state.bridgeUrl = BRIDGE_BASE;
        const env = bData.environment || {};
        const adbOk = env.adb_working !== undefined ? env.adb_working : env.adb_available;
        const fbOk = env.fastboot_working !== undefined ? env.fastboot_working : env.fastboot_available;
        adbStatusEl.innerHTML = `<span class="dot"></span>${adbOk ? "ADB Ready" : "ADB Not Working"}`;
        adbStatusEl.className = adbOk ? "pill pill-ok" : "pill pill-warn";
        adbStatusEl.title = env.adb_version || env.adb_path || "";
        fastbootStatusEl.innerHTML = `<span class="dot"></span>${fbOk ? "Fastboot Ready" : "Fastboot N/A"}`;
        fastbootStatusEl.className = fbOk ? "pill pill-ok" : "pill pill-muted";
        fastbootStatusEl.title = env.fastboot_version || env.fastboot_path || "";
        if (iosStatusEl) {
          iosStatusEl.innerHTML = `<span class="dot"></span>${env.ios_available ? "iOS Ready" : "iOS N/A"}`;
          iosStatusEl.className = env.ios_available ? "pill pill-ok" : "pill pill-muted";
        }
        return;
      }
    }
  } catch {}

  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    const env = data.environment || {};
    const adbOk = env.adb_working !== undefined ? env.adb_working : env.adb_available;
    const fbOk = env.fastboot_working !== undefined ? env.fastboot_working : env.fastboot_available;

    if (!adbOk) {
      connectorBannerEl.classList.remove("hidden");
    }

    adbStatusEl.innerHTML = `<span class="dot"></span>${adbOk ? "ADB Ready" : "ADB Not Working"}`;
    adbStatusEl.className = adbOk ? "pill pill-ok" : "pill pill-warn";
    adbStatusEl.title = env.adb_version || env.adb_path || "";

    fastbootStatusEl.innerHTML = `<span class="dot"></span>${fbOk ? "Fastboot Ready" : "Fastboot N/A"}`;
    fastbootStatusEl.className = fbOk ? "pill pill-ok" : "pill pill-muted";
    fastbootStatusEl.title = env.fastboot_version || env.fastboot_path || "";
    if (iosStatusEl) {
      iosStatusEl.innerHTML = `<span class="dot"></span>${env.ios_available ? "iOS Ready" : "iOS N/A"}`;
      iosStatusEl.className = env.ios_available ? "pill pill-ok" : "pill pill-muted";
    }
  } catch {
    adbStatusEl.textContent = "Server Error";
    adbStatusEl.className = "pill pill-warn";
  }
}

async function loadDevices() {
  deviceListEl.innerHTML = '<div class="empty-state">Scanning USB devices...</div>';
  try {
    const res = await fetch(usbEndpoint("/devices"));
    const data = await res.json();
    state.devices = data.devices || [];
    deviceCountEl.textContent = String(state.devices.length);
    renderDeviceList();
  } catch {
    deviceListEl.innerHTML = '<div class="empty-state">Failed to scan USB devices.</div>';
  }
}

function renderDeviceList() {
  deviceListEl.innerHTML = "";
  if (state.devices.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Koi USB device nahi mila. Phone connect karke USB Debugging allow karein aur Scan USB dabayein.";
    deviceListEl.appendChild(empty);
    return;
  }

  for (const dev of state.devices) {
    const item = document.createElement("div");
    item.className = "device-item";
    if (state.selectedDevice && state.selectedDevice.serial === dev.serial) {
      item.classList.add("active");
    }

    const top = document.createElement("div");
    top.className = "device-item-top";

    const name = document.createElement("span");
    name.className = "device-name";
    name.textContent = dev.model || "Android Device";

    const tag = document.createElement("span");
    tag.className = "mode-tag";
    tag.textContent = dev.mode;

    top.appendChild(name);
    top.appendChild(tag);

    const serial = document.createElement("div");
    serial.className = "device-serial";
    serial.textContent = `${dev.serial} (${dev.state})`;

    item.appendChild(top);
    item.appendChild(serial);
    item.addEventListener("click", () => {
      state.selectedDevice = dev;
      renderDeviceList();
      runDiagnosis(dev);
    });

    deviceListEl.appendChild(item);
  }
}

async function runDiagnosis(device) {
  welcomeStateEl.classList.add("hidden");
  reportViewEl.classList.remove("hidden");
  document.getElementById("report-model").textContent = `Scanning ${device.model}...`;
  document.getElementById("score-value").textContent = "..";

  try {
    const res = await fetch(usbEndpoint("/diagnose"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ serial: device.serial, mode: device.mode }),
    });
    const data = await res.json();
    if (!data.ok) {
      showToast(data.error || "Diagnosis failed");
      return;
    }
    if (state.bridgeUrl) {
      fetch("/api/reports", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report: data.report }),
      }).then(() => loadHistory()).catch(() => {});
    }
    state.lastReport = data.report;
    renderReport(data.report);
    loadHistory();
    showToast(`Scan complete for ${data.report.device.model}`);
  } catch (err) {
    showToast("Error running diagnostics: " + err.message);
  }
}

function renderLogs() {
  const q = (logFilterEl.value || "").trim().toLowerCase();
  const filtered = q
    ? state.rawLogs.filter((line) => line.toLowerCase().includes(q))
    : state.rawLogs;

  document.getElementById("log-summary").textContent = `${filtered.length} / ${state.rawLogs.length} lines`;
  document.getElementById("log-viewer").textContent =
    filtered.length > 0 ? filtered.join("\n") : "No matching error logs found.";
}

function renderReport(report) {
  const dev = report.device || {};
  const hw = report.hardware || {};
  const bat = report.battery || {};
  const sto = report.storage || {};
  const mem = report.memory || {};
  const conn = report.connectivity || {};
  const logs = report.software_logs || {};

  const score = report.health_score ?? 0;
  const scoreCircle = document.getElementById("score-circle");
  const verdictEl = document.getElementById("verdict-badge");
  document.getElementById("score-value").textContent = String(score);
  scoreCircle.style.borderColor =
    score >= 80 ? "var(--ok)" : score >= 50 ? "var(--warn)" : "var(--crit)";

  if (score >= 80) {
    verdictEl.textContent = "EXCELLENT - HEALTHY";
    verdictEl.className = "verdict-pill verdict-ok";
  } else if (score >= 50) {
    verdictEl.textContent = "ATTENTION NEEDED";
    verdictEl.className = "verdict-pill verdict-warn";
  } else {
    verdictEl.textContent = "CRITICAL - REPAIR NEEDED";
    verdictEl.className = "verdict-pill verdict-crit";
  }

  document.getElementById("report-model").textContent = `${dev.brand || ""} ${dev.model || "Device"}`.trim();
  document.getElementById("report-mode-badge").textContent = (dev.mode || "adb").toUpperCase();
  document.getElementById("report-meta").textContent =
    `Serial: ${dev.serial} | Uptime: ${dev.uptime || "N/A"} | Scanned: ${report.timestamp}`;

  setBar("bat", bat.level, `Health: ${bat.health || "N/A"} | Temp: ${bat.temperature_c ?? "N/A"}°C`, true);
  setBar("sto", sto.used_percent, sto.free_gb != null ? `${sto.free_gb} GB free of ${sto.total_gb} GB` : "N/A");
  setBar("ram", mem.used_percent, mem.available_gb != null ? `${mem.available_gb} GB free of ${mem.total_gb} GB` : "N/A");

  // Hardware Subsystem Status Grid
  const hwGridEl = document.getElementById("hw-health-grid");
  hwGridEl.innerHTML = "";
  for (const item of report.hardware_health || []) {
    const tile = document.createElement("div");
    tile.className = `hw-tile hw-${item.status || "info"}`;

    const top = document.createElement("div");
    top.className = "hw-tile-top";
    const part = document.createElement("span");
    part.className = "hw-part";
    part.textContent = item.part;
    const badge = document.createElement("span");
    const sevClass = item.status === "fault" ? "critical" : item.status;
    badge.className = `sev-badge sev-${sevClass}`;
    badge.textContent = item.status === "ok" ? "PASS" : item.status.toUpperCase();
    top.appendChild(part);
    top.appendChild(badge);

    const lbl = document.createElement("div");
    lbl.className = "hw-label";
    lbl.textContent = item.label;

    tile.appendChild(top);
    tile.appendChild(lbl);
    hwGridEl.appendChild(tile);
  }

  // Issues
  const issuesEl = document.getElementById("issues-list");
  issuesEl.innerHTML = "";
  for (const issue of report.issues || []) {
    const card = document.createElement("div");
    card.className = `issue-card ${issue.severity || "info"}`;

    const header = document.createElement("div");
    header.className = "issue-header";
    const title = document.createElement("span");
    title.className = "issue-title";
    title.textContent = issue.title;

    const rightWrap = document.createElement("div");
    rightWrap.className = "btn-row";
    const sev = document.createElement("span");
    sev.className = `sev-badge sev-${issue.severity || "info"}`;
    sev.textContent = (issue.severity || "info").toUpperCase();
    const cat = document.createElement("span");
    cat.className = "issue-cat";
    cat.textContent = issue.category;
    rightWrap.appendChild(sev);
    rightWrap.appendChild(cat);

    header.appendChild(title);
    header.appendChild(rightWrap);

    const detail = document.createElement("div");
    detail.className = "issue-detail";
    detail.textContent = issue.detail;

    const rec = document.createElement("div");
    rec.className = "issue-rec";
    rec.textContent = "Fix / Action: " + issue.recommendation;

    card.appendChild(header);
    card.appendChild(detail);
    card.appendChild(rec);
    issuesEl.appendChild(card);
  }

  setKvList("device-info", [
    ["Brand", dev.brand],
    ["Model", dev.model],
    ["Android", dev.android_version],
    ["Security Patch", dev.security_patch],
    ["Bootloader", dev.bootloader_unlocked],
  ]);

  setKvList("battery-info", [
    ["Level", bat.level != null ? `${bat.level}%` : null],
    ["Health", bat.health],
    ["Status", bat.status],
    ["Temp", bat.temperature_c != null ? `${bat.temperature_c} °C` : null],
    ["Voltage", bat.voltage_mv != null ? `${bat.voltage_mv} mV` : null],
  ]);

  setKvList("storage-info", [
    ["Storage Total", sto.total_gb != null ? `${sto.total_gb} GB` : null],
    ["Storage Free", sto.free_gb != null ? `${sto.free_gb} GB` : null],
    ["Storage Used", sto.used_percent != null ? `${sto.used_percent}%` : null],
    ["RAM Total", mem.total_gb != null ? `${mem.total_gb} GB` : null],
    ["RAM Used", mem.used_percent != null ? `${mem.used_percent}%` : null],
  ]);

  setKvList("conn-info", [
    ["Wi-Fi", conn.wifi_enabled === true ? "Enabled" : conn.wifi_enabled === false ? "Disabled" : null],
    ["Bluetooth", conn.bluetooth_enabled === true ? "Enabled" : conn.bluetooth_enabled === false ? "Disabled" : null],
    ["SIM State", conn.sim_state],
    ["Fatal Crashes", logs.fatal_errors ?? 0],
    ["ANR Freezes", logs.anr_count ?? 0],
  ]);

  setKvList("hardware-info", [
    ["SoC / Platform", hw.soc],
    ["CPU ABI", hw.cpu_abi],
    ["CPU Cores", hw.cpu_cores],
    ["Resolution", hw.screen_resolution],
    ["Density", hw.screen_density],
    ["3rd-Party Apps", hw.user_apps_count],
  ]);

  const sensors = report.sensors || [];
  document.getElementById("sensor-count").textContent = String(sensors.length);
  const sensorChipsEl = document.getElementById("sensor-chips");
  sensorChipsEl.innerHTML = "";
  if (sensors.length === 0) {
    sensorChipsEl.innerHTML = '<span class="muted">No sensor details available.</span>';
  } else {
    for (const s of sensors) {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.textContent = s;
      sensorChipsEl.appendChild(chip);
    }
  }

  const tbody = document.getElementById("proc-tbody");
  tbody.innerHTML = "";
  const procs = report.top_processes || [];
  if (procs.length === 0) {
    const tr = document.createElement("tr");
    tr.innerHTML = '<td colspan="5" class="muted">No process data available.</td>';
    tbody.appendChild(tr);
  } else {
    for (const p of procs) {
      const tr = document.createElement("tr");
      for (const val of [p.pid, p.user, p.cpu, p.mem, p.name]) {
        const td = document.createElement("td");
        td.textContent = val;
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
  }

  state.rawLogs = logs.recent_errors || [];
  renderLogs();
}

// Tabs
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// Device Actions
document.querySelectorAll(".action-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (!state.selectedDevice) return;
    const action = btn.dataset.action;
    const destructive = action.startsWith("reboot_") || action === "frp_factory_reset" || action === "frp_remove_lock";
    if (destructive && !confirm(`Confirm ${action.replace(/_/g, " ")} on ${state.selectedDevice.model}?`)) {
      return;
    }
    // FRP Remove Lock: ask for the current screen-lock PIN (optional — leave
    // empty when the PIN is unknown; a no-password fallback method is used).
    let oldPin = "";
    if (action === "frp_remove_lock") {
      const entered = prompt(
        "Current screen-lock PIN? (Leave EMPTY if unknown — lock will be removed without it)",
        ""
      );
      if (entered === null) return; // user cancelled
      oldPin = entered.trim();
    }
    try {
      const res = await fetch(usbEndpoint("/action"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          serial: state.selectedDevice.serial,
          mode: state.selectedDevice.mode,
          action,
          old_pin: oldPin,
        }),
      });
      const data = await res.json();
      if (!data.ok) {
        showToast(data.error || "Action failed");
        return;
      }
      showToast(data.message);
      if (action === "clear_logcat") {
        runDiagnosis(state.selectedDevice);
      }
    } catch (err) {
      showToast("Error: " + err.message);
    }
  });
});

screenshotBtn.addEventListener("click", async () => {
  if (!state.selectedDevice || state.selectedDevice.mode !== "adb") {
    showToast("Screenshot requires an active ADB device.");
    return;
  }
  screenshotBoxEl.innerHTML = '<span class="muted">Capturing live screen...</span>';
  try {
    const url = `${usbEndpoint("/screenshot")}?serial=${encodeURIComponent(state.selectedDevice.serial)}&t=${Date.now()}`;
    const res = await fetch(url);
    if (!res.ok) throw new Error("Failed to capture screenshot");
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    screenshotBoxEl.innerHTML = "";
    const img = document.createElement("img");
    img.src = objUrl;
    img.alt = "Phone Screenshot";
    screenshotBoxEl.appendChild(img);
    downloadShotEl.href = objUrl;
    downloadShotEl.classList.remove("hidden");
    showToast("Screenshot captured!");
  } catch (err) {
    screenshotBoxEl.innerHTML = '<span class="muted">Screenshot failed.</span>';
    showToast(err.message);
  }
});

exportJsonBtn.addEventListener("click", () => {
  if (!state.lastReport) return;
  const blob = new Blob([JSON.stringify(state.lastReport, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `diagnostic_${state.lastReport.device.serial}.json`;
  a.click();
});

logFilterEl.addEventListener("input", renderLogs);
refreshBtn.addEventListener("click", loadDevices);
retryBridgeBtn.addEventListener("click", async () => {
  await checkEnvironment();
  await loadDevices();
});
rescanBtn.addEventListener("click", () => {
  if (state.selectedDevice) runDiagnosis(state.selectedDevice);
});
printBtn.addEventListener("click", () => {
  const shopName = state.currentUser ? state.currentUser.shop_name : "Mobile Diagnostic Center";
  const shopPhone = state.currentUser && state.currentUser.phone ? ` | Ph: ${state.currentUser.phone}` : "";
  const custName = document.getElementById("cust-name").value.trim() || "Walk-in Customer";
  const custPhone = document.getElementById("cust-phone").value.trim();
  document.getElementById("print-shop-name").textContent = `${shopName}${shopPhone}`;
  document.getElementById("print-customer-line").textContent =
    `Customer: ${custName}${custPhone ? " (" + custPhone + ")" : ""} | Date: ${new Date().toLocaleString()}`;
  window.print();
});

copySummaryBtn.addEventListener("click", async () => {
  if (!state.lastReport) return;
  const r = state.lastReport;
  const d = r.device || {};
  const b = r.battery || {};
  const s = r.storage || {};
  const shop = state.currentUser ? state.currentUser.shop_name : "Diagnostic Report";
  const issuesText = (r.issues || []).map((i) => `- [${i.severity.toUpperCase()}] ${i.title}`).join("\n");
  const summary = [
    `*${shop} - Phone Diagnostic Report*`,
    `Device: ${d.brand || ""} ${d.model || ""} (Android ${d.android_version || "N/A"})`,
    `Health Score: ${r.health_score}/100`,
    `Battery: ${b.level ?? "N/A"}% (${b.health || "N/A"}, ${b.temperature_c ?? "N/A"}°C)`,
    `Storage Free: ${s.free_gb ?? "N/A"} GB / ${s.total_gb ?? "N/A"} GB`,
    `Findings:\n${issuesText}`,
  ].join("\n");
  try {
    await navigator.clipboard.writeText(summary);
    showToast("Summary copied! Ready to paste in WhatsApp.");
  } catch {
    showToast("Could not copy to clipboard.");
  }
});

autoscanToggle.addEventListener("change", () => {
  if (autoscanToggle.checked) {
    loadDevices();
    state.autoScanTimer = setInterval(loadDevices, 4000);
    showToast("Auto-Scan USB enabled (every 4s)");
  } else {
    clearInterval(state.autoScanTimer);
    state.autoScanTimer = null;
    showToast("Auto-Scan disabled");
  }
});
logoutBtn.addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login.html";
});

async function ensureAuth() {
  const res = await fetch("/api/auth/me");
  if (!res.ok) {
    window.location.href = "/login.html";
    return false;
  }
  const data = await res.json();
  const user = data.user;
  if (!user || !user.can_access) {
    window.location.href = "/login.html";
    return false;
  }
  state.currentUser = user;
  shopBadgeEl.innerHTML = `<span class="dot"></span>${user.shop_name} (${user.plan.toUpperCase()})`;
  shopBadgeEl.className = "pill pill-ok";
  if (user.role === "admin") {
    adminLinkEl.classList.remove("hidden");
  }
  return true;
}

async function loadHistory() {
  try {
    const res = await fetch("/api/reports");
    if (!res.ok) return;
    const data = await res.json();
    const listEl = document.getElementById("history-list");
    listEl.innerHTML = "";
    const reports = data.reports || [];
    if (reports.length === 0) {
      listEl.innerHTML = '<div class="muted">No scans yet.</div>';
      return;
    }
    for (const r of reports.slice(0, 6)) {
      const div = document.createElement("div");
      div.className = "device-item";
      div.style.padding = "0.5rem 0.65rem";
      div.innerHTML = `<div class="device-item-top"><span class="device-name" style="font-size:0.8rem"></span><span class="badge"></span></div><div class="device-serial" style="font-size:0.7rem"></div>`;
      div.querySelector(".device-name").textContent = `${r.brand} ${r.model}`;
      div.querySelector(".badge").textContent = `${r.health_score}/100`;
      div.querySelector(".device-serial").textContent = r.created_at;
      listEl.appendChild(div);
    }
  } catch {}
}

let remoteCode = null;
let remotePollTimer = null;
let remoteReportRendered = false;

const createRemoteBtn = document.getElementById("create-remote-btn");
const remoteLinkBox = document.getElementById("remote-link-box");
const remoteUrlInput = document.getElementById("remote-url-input");
const remoteStatusText = document.getElementById("remote-status-text");

createRemoteBtn.addEventListener("click", async () => {
  const res = await fetch("/api/remote/create", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  const data = await res.json();
  if (!data.ok) {
    showToast(data.error || "Failed to create remote link");
    return;
  }
  remoteCode = data.session.code;
  remoteReportRendered = false;
  const fullUrl = `${window.location.origin}/remote.html?code=${remoteCode}`;
  remoteUrlInput.value = fullUrl;
  remoteStatusText.textContent = "Waiting for customer to connect...";
  remoteLinkBox.classList.remove("hidden");
  showToast("Remote link created! Copy & send to customer.");

  clearInterval(remotePollTimer);
  remotePollTimer = setInterval(async () => {
    if (!remoteCode) return;
    try {
      const r = await fetch(`/api/remote/status?code=${encodeURIComponent(remoteCode)}`);
      if (!r.ok) return;
      const d = await r.json();
      const s = d.session;
      if (s.status === "connected" && s.report) {
        remoteStatusText.textContent = `Connected: ${s.report.device.model}`;
        if (!remoteReportRendered) {
          remoteReportRendered = true;
          welcomeStateEl.classList.add("hidden");
          reportViewEl.classList.remove("hidden");
          state.lastReport = s.report;
          renderReport(s.report);
          loadHistory();
          showToast(`Received remote diagnostics from ${s.report.device.model}!`);
        }
      } else if (s.status === "closed" || s.status === "expired") {
        remoteStatusText.textContent = `Session ${s.status}`;
        clearInterval(remotePollTimer);
      }
    } catch {}
  }, 3000);
});

document.getElementById("copy-remote-btn").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(remoteUrlInput.value);
    showToast("Remote link copied!");
  } catch {
    showToast("Copy failed");
  }
});

document.getElementById("close-remote-btn").addEventListener("click", async () => {
  if (remoteCode) {
    await fetch("/api/remote/close", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: remoteCode }),
    });
  }
  clearInterval(remotePollTimer);
  remoteCode = null;
  remoteLinkBox.classList.add("hidden");
  showToast("Remote session closed");
});

// Firmware Flasher
const flashModeEl = document.getElementById("flash-mode");
const flashPartWrapEl = document.getElementById("flash-partition-wrap");
const flashPartEl = document.getElementById("flash-partition");
const flashPathEl = document.getElementById("flash-file-path");
const browseFirmwareBtn = document.getElementById("browse-firmware-btn");
const startFlashBtn = document.getElementById("start-flash-btn");
const flashStatusBadge = document.getElementById("flash-status-badge");
const flashLogEl = document.getElementById("flash-log");
let flashPollTimer = null;

flashModeEl.addEventListener("change", () => {
  flashPartWrapEl.classList.toggle("hidden", flashModeEl.value !== "fastboot_img");
});

browseFirmwareBtn.addEventListener("click", async () => {
  if (!state.bridgeUrl) {
    showToast("Browse button ke liye Local USB Connector (PhoneDiagConnector.exe) chalayein, ya path paste karein.");
    return;
  }
  browseFirmwareBtn.disabled = true;
  try {
    const res = await fetch(usbEndpoint("/pick-firmware"));
    const data = await res.json();
    if (data.ok && data.path) {
      flashPathEl.value = data.path;
    } else if (!data.ok) {
      showToast(data.error || "Could not open file picker");
    }
  } catch {
    showToast("USB Connector se file picker nahi khul saka.");
  } finally {
    browseFirmwareBtn.disabled = false;
  }
});

startFlashBtn.addEventListener("click", async () => {
  if (!state.selectedDevice) {
    showToast("Pehle left panel se USB device select karein.");
    return;
  }
  const mode = flashModeEl.value;
  const partition = mode === "fastboot_img" ? flashPartEl.value : "";
  const filePath = flashPathEl.value.trim();
  if (!filePath) {
    showToast("Firmware file path select ya paste karein.");
    return;
  }
  const confirmMsg = `Device: ${state.selectedDevice.serial}\nMode: ${mode}${partition ? ` (${partition})` : ""}\nFile: ${filePath}\n\nGalat firmware flash karne se phone brick ho sakta hai. Continue karein?`;
  if (!window.confirm(confirmMsg)) return;

  clearInterval(flashPollTimer);
  startFlashBtn.disabled = true;
  flashStatusBadge.textContent = "Starting...";
  flashStatusBadge.className = "badge";
  flashLogEl.textContent = "Starting firmware flash job...\n";

  try {
    const res = await fetch(usbEndpoint("/flash"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        serial: state.selectedDevice.serial,
        mode,
        partition,
        file_path: filePath,
      }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      throw new Error(data.error || "Failed to start flash");
    }

    flashStatusBadge.textContent = "Flashing...";
    const jobId = data.job_id;
    flashPollTimer = setInterval(async () => {
      try {
        const sRes = await fetch(usbEndpoint(`/flash-status?job_id=${encodeURIComponent(jobId)}`));
        const sData = await sRes.json();
        if (!sRes.ok || !sData.ok) return;
        const job = sData.job;
        flashLogEl.textContent = (job.logs || []).join("\n") || "Running...";
        flashLogEl.scrollTop = flashLogEl.scrollHeight;
        if (job.status === "success" || job.status === "failed") {
          clearInterval(flashPollTimer);
          startFlashBtn.disabled = false;
          flashStatusBadge.textContent = job.status === "success" ? "Success" : "Failed";
          showToast(job.status === "success" ? "Firmware flash complete!" : "Firmware flash failed!");
        }
      } catch {}
    }, 1200);
  } catch (err) {
    startFlashBtn.disabled = false;
    flashStatusBadge.textContent = "Error";
    flashLogEl.textContent = `Error: ${err.message}`;
    showToast(err.message);
  }
});

// Firmware Library (Admin Catalog Search & Download)
const fwLibSearchEl = document.getElementById("fw-lib-search");
const fwLibRefreshBtn = document.getElementById("fw-lib-refresh-btn");
const fwMatchPhoneBtn = document.getElementById("fw-match-phone-btn");
const fwLibListEl = document.getElementById("fw-lib-list");

async function loadFirmwareLibrary(query = "") {
  const cleanQuery = query.trim();
  if (!cleanQuery) {
    fwLibListEl.innerHTML = `<div class="empty-state" style="padding:1rem;">Brand ya model search karein (e.g. Vivo, Infinix, Redmi), ya <strong>Match Connected Phone</strong> dabayein.</div>`;
    return;
  }
  try {
    const res = await fetch(`/api/firmwares?q=${encodeURIComponent(cleanQuery)}`);
    const data = await res.json();
    if (!res.ok || !data.ok) {
      fwLibListEl.innerHTML = `<div class="empty-state" style="padding:1rem;">Could not load firmware catalog.</div>`;
      return;
    }
    const items = data.firmwares || [];
    fwLibListEl.innerHTML = "";
    if (items.length === 0) {
      fwLibListEl.innerHTML = `<div class="empty-state" style="padding:1rem;">No matching firmware found. Admin can add links in Admin Panel.</div>`;
      return;
    }
    items.forEach((fw) => {
      const row = document.createElement("div");
      row.className = "fw-lib-item";

      const meta = document.createElement("div");
      meta.className = "fw-lib-meta";
      const title = document.createElement("strong");
      title.textContent = `${fw.brand} ${fw.model}${fw.version ? " • " + fw.version : ""}`;
      const sub = document.createElement("span");
      const modeLabel = fw.partition ? `${fw.mode} (${fw.partition})` : fw.mode;
      sub.textContent = [modeLabel, fw.file_size, fw.notes].filter(Boolean).join(" · ");
      meta.append(title, sub);

      const actions = document.createElement("div");
      actions.className = "btn-row";

      const useBtn = document.createElement("button");
      useBtn.type = "button";
      useBtn.className = "btn btn-secondary btn-xs";
      useBtn.textContent = "Select Mode";
      useBtn.addEventListener("click", () => {
        flashModeEl.value = fw.mode || "sideload";
        flashPartWrapEl.classList.toggle("hidden", flashModeEl.value !== "fastboot_img");
        if (fw.partition) flashPartEl.value = fw.partition;
        showToast(`Mode set to ${flashModeEl.value}. Download file and click Browse PC.`);
      });

      const dlLink = document.createElement("a");
      dlLink.href = fw.download_url;
      dlLink.target = "_blank";
      dlLink.rel = "noopener noreferrer";
      dlLink.className = "btn btn-primary btn-xs";
      dlLink.textContent = "Download Firmware";

      actions.append(useBtn, dlLink);
      row.append(meta, actions);
      fwLibListEl.appendChild(row);
    });
  } catch {
    fwLibListEl.innerHTML = `<div class="empty-state" style="padding:1rem;">Error loading firmware catalog.</div>`;
  }
}

fwLibRefreshBtn.addEventListener("click", () => loadFirmwareLibrary(fwLibSearchEl.value));
fwLibSearchEl.addEventListener("input", () => loadFirmwareLibrary(fwLibSearchEl.value));
fwMatchPhoneBtn.addEventListener("click", () => {
  const model =
    (state.lastReport && state.lastReport.device && state.lastReport.device.model) ||
    (state.selectedDevice && state.selectedDevice.model) ||
    "";
  if (!model) {
    showToast("Pehle koi connected phone select karein.");
    return;
  }
  fwLibSearchEl.value = model;
  loadFirmwareLibrary(model);
});

(async function init() {
  if (!(await ensureAuth())) return;
  initChecklist();
  await checkEnvironment();
  await loadDevices();
  await loadHistory();
  await loadFirmwareLibrary();
})();
