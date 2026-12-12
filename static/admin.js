const state = {
  shops: [],
};

const toastEl = document.getElementById("toast");
const searchEl = document.getElementById("shop-search");

function showToast(msg) {
  toastEl.textContent = msg;
  toastEl.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => toastEl.classList.add("hidden"), 3200);
}

async function ensureAdmin() {
  const res = await fetch("/api/auth/me");
  if (!res.ok) {
    window.location.href = "/login.html";
    return false;
  }
  const data = await res.json();
  if (!data.user || data.user.role !== "admin") {
    window.location.href = "/";
    return false;
  }
  return true;
}

async function loadShops() {
  const res = await fetch("/api/admin/shops");
  if (!res.ok) return;
  const data = await res.json();
  state.shops = data.shops || [];
  updateKPIs();
  renderShops();
}

function updateKPIs() {
  const total = state.shops.length;
  const active = state.shops.filter((s) => s.can_access).length;
  const inactive = total - active;
  const scans = state.shops.reduce((acc, s) => acc + (s.scan_count || 0), 0);

  document.getElementById("kpi-total").textContent = String(total);
  document.getElementById("kpi-active").textContent = String(active);
  document.getElementById("kpi-inactive").textContent = String(inactive);
  document.getElementById("kpi-scans").textContent = String(scans);
}

function renderShops() {
  const q = (searchEl.value || "").trim().toLowerCase();
  const list = q
    ? state.shops.filter((s) =>
        [s.username, s.shop_name, s.owner_name, s.phone]
          .join(" ")
          .toLowerCase()
          .includes(q)
      )
    : state.shops;

  const tbody = document.getElementById("shops-tbody");
  tbody.innerHTML = "";

  if (list.length === 0) {
    const tr = document.createElement("tr");
    tr.innerHTML = '<td colspan="8" class="muted" style="text-align:center;padding:1.5rem;">No mobile shops registered yet.</td>';
    tbody.appendChild(tr);
    return;
  }

  for (const s of list) {
    const tr = document.createElement("tr");

    const tdId = document.createElement("td");
    tdId.style.fontFamily = "Consolas, monospace";
    tdId.style.fontWeight = "600";
    tdId.textContent = s.username;

    const tdShop = document.createElement("td");
    tdShop.innerHTML = `<strong></strong><br><span class="muted"></span>`;
    tdShop.querySelector("strong").textContent = s.shop_name;
    tdShop.querySelector("span").textContent = s.owner_name || "-";

    const tdPhone = document.createElement("td");
    tdPhone.textContent = s.phone || "-";

    const tdPlan = document.createElement("td");
    const planTag = document.createElement("span");
    planTag.className = "mode-tag";
    planTag.textContent = s.plan;
    tdPlan.appendChild(planTag);

    const tdStatus = document.createElement("td");
    const stPill = document.createElement("span");
    if (s.status !== "active") {
      stPill.className = "status-pill status-suspended";
      stPill.textContent = "Suspended";
    } else if (s.is_expired) {
      stPill.className = "status-pill status-expired";
      stPill.textContent = "Expired";
    } else {
      stPill.className = "status-pill status-active";
      stPill.textContent = "Active";
    }
    tdStatus.appendChild(stPill);

    const tdExp = document.createElement("td");
    tdExp.textContent = s.expires_at ? s.expires_at.split(" ")[0] : "Never";

    const tdScans = document.createElement("td");
    tdScans.textContent = String(s.scan_count || 0);

    const tdAct = document.createElement("td");
    const btnRow = document.createElement("div");
    btnRow.className = "btn-row";

    const toggleBtn = document.createElement("button");
    toggleBtn.className = "btn btn-secondary btn-xs";
    toggleBtn.textContent = s.status === "active" ? "Suspend" : "Activate";
    toggleBtn.addEventListener("click", () =>
      updateShop(s.id, { status: s.status === "active" ? "suspended" : "active" })
    );

    const extBtn = document.createElement("button");
    extBtn.className = "btn btn-secondary btn-xs";
    extBtn.textContent = "+30d";
    extBtn.title = "Extend subscription by 30 days";
    extBtn.addEventListener("click", () => updateShop(s.id, { extend_days: 30 }));

    const pwdBtn = document.createElement("button");
    pwdBtn.className = "btn btn-secondary btn-xs";
    pwdBtn.textContent = "Reset Pass";
    pwdBtn.addEventListener("click", () => {
      const np = prompt(`Enter new password for ${s.username}:`);
      if (np && np.trim()) updateShop(s.id, { new_password: np.trim() });
    });

    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-secondary btn-xs";
    delBtn.style.color = "#fca5a5";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", () => deleteShop(s.id, s.username));

    btnRow.append(toggleBtn, extBtn, pwdBtn, delBtn);
    tdAct.appendChild(btnRow);

    tr.append(tdId, tdShop, tdPhone, tdPlan, tdStatus, tdExp, tdScans, tdAct);
    tbody.appendChild(tr);
  }
}

async function updateShop(id, payload) {
  const res = await fetch("/api/admin/shops", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, ...payload }),
  });
  const data = await res.json();
  if (!data.ok) {
    showToast(data.error || "Update failed");
    return;
  }
  showToast("Shop subscription updated");
  loadShops();
}

async function deleteShop(id, username) {
  if (!confirm(`Delete shop '${username}' and all its reports?`)) return;
  const res = await fetch(`/api/admin/shops?id=${id}`, { method: "DELETE" });
  const data = await res.json();
  if (!data.ok) {
    showToast(data.error || "Delete failed");
    return;
  }
  showToast(`Deleted ${username}`);
  loadShops();
}

document.getElementById("create-shop-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    shop_name: document.getElementById("shop-name").value,
    owner_name: document.getElementById("owner-name").value,
    phone: document.getElementById("shop-phone").value,
    username: document.getElementById("shop-username").value,
    password: document.getElementById("shop-password").value,
    plan: document.getElementById("shop-plan").value,
    duration_days: Number(document.getElementById("shop-days").value || 30),
  };

  const res = await fetch("/api/admin/shops", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!data.ok) {
    showToast(data.error || "Failed to create shop");
    return;
  }
  e.target.reset();
  document.getElementById("shop-days").value = "30";
  showToast(`Shop ID '${data.shop.username}' created!`);
  loadShops();
});

searchEl.addEventListener("input", renderShops);

document.getElementById("logout-btn").addEventListener("click", async () => {
  await fetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login.html";
});

(async function init() {
  if (await ensureAdmin()) {
    await loadShops();
    await loadFirmwares();
  }
})();

// Firmware Catalog Management
const fwTbody = document.getElementById("fw-tbody");
const fwSearchEl = document.getElementById("fw-search");
const fwForm = document.getElementById("create-fw-form");
const fwSubmitBtn = document.getElementById("fw-submit-btn");
const fwCancelEditBtn = document.getElementById("fw-cancel-edit-btn");
let allFirmwares = [];
let editingFwId = null;

function resetFirmwareForm() {
  editingFwId = null;
  fwForm.reset();
  fwSubmitBtn.textContent = "+ Add Firmware";
  fwCancelEditBtn.classList.add("hidden");
}

fwCancelEditBtn.addEventListener("click", resetFirmwareForm);

async function loadFirmwares() {
  const res = await fetch("/api/firmwares");
  const data = await res.json();
  if (!data.ok) return;
  allFirmwares = data.firmwares || [];
  renderFirmwares();
}

function renderFirmwares() {
  const q = (fwSearchEl.value || "").trim().toLowerCase();
  const filtered = allFirmwares.filter((fw) =>
    !q ||
    fw.brand.toLowerCase().includes(q) ||
    fw.model.toLowerCase().includes(q) ||
    (fw.version || "").toLowerCase().includes(q) ||
    (fw.notes || "").toLowerCase().includes(q)
  );
  fwTbody.innerHTML = "";
  if (filtered.length === 0) {
    fwTbody.innerHTML = '<tr><td colspan="6" class="muted" style="text-align:center;padding:1.25rem;">No firmware links added yet.</td></tr>';
    return;
  }
  filtered.forEach((fw) => {
    const tr = document.createElement("tr");

    const tdModel = document.createElement("td");
    tdModel.innerHTML = `<strong></strong><br><span class="muted"></span>`;
    tdModel.querySelector("strong").textContent = `${fw.brand} ${fw.model}`;
    tdModel.querySelector("span").textContent = fw.notes || "-";

    const tdVer = document.createElement("td");
    tdVer.textContent = fw.version || "-";

    const tdMode = document.createElement("td");
    const tag = document.createElement("span");
    tag.className = "mode-tag";
    tag.textContent = fw.partition ? `${fw.mode} (${fw.partition})` : fw.mode;
    tdMode.appendChild(tag);

    const tdSize = document.createElement("td");
    tdSize.textContent = fw.file_size || "-";

    const tdLink = document.createElement("td");
    const a = document.createElement("a");
    a.href = fw.download_url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.className = "btn btn-secondary btn-xs";
    a.textContent = "Open Link";
    tdLink.appendChild(a);

    const tdAct = document.createElement("td");
    const actRow = document.createElement("div");
    actRow.className = "btn-row";

    const editBtn = document.createElement("button");
    editBtn.className = "btn btn-secondary btn-xs";
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", () => {
      editingFwId = fw.id;
      document.getElementById("fw-brand").value = fw.brand || "";
      document.getElementById("fw-model").value = fw.model || "";
      document.getElementById("fw-version").value = fw.version || "";
      document.getElementById("fw-mode").value = fw.mode || "sideload";
      document.getElementById("fw-partition").value = fw.partition || "";
      document.getElementById("fw-size").value = fw.file_size || "";
      document.getElementById("fw-url").value = fw.download_url || "";
      document.getElementById("fw-notes").value = fw.notes || "";
      fwSubmitBtn.textContent = "Save Changes";
      fwCancelEditBtn.classList.remove("hidden");
      fwForm.scrollIntoView({ behavior: "smooth", block: "center" });
    });

    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-secondary btn-xs";
    delBtn.style.color = "#fca5a5";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async () => {
      if (!confirm(`Delete firmware '${fw.brand} ${fw.model}'?`)) return;
      const r = await fetch(`/api/admin/firmwares?id=${fw.id}`, { method: "DELETE" });
      const d = await r.json();
      if (d.ok) {
        if (editingFwId === fw.id) resetFirmwareForm();
        showToast("Firmware deleted");
        loadFirmwares();
      } else {
        showToast(d.error || "Delete failed");
      }
    });
    actRow.append(editBtn, delBtn);
    tdAct.appendChild(actRow);

    tr.append(tdModel, tdVer, tdMode, tdSize, tdLink, tdAct);
    fwTbody.appendChild(tr);
  });
}

fwForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    brand: document.getElementById("fw-brand").value,
    model: document.getElementById("fw-model").value,
    version: document.getElementById("fw-version").value,
    mode: document.getElementById("fw-mode").value,
    partition: document.getElementById("fw-partition").value,
    file_size: document.getElementById("fw-size").value,
    download_url: document.getElementById("fw-url").value,
    notes: document.getElementById("fw-notes").value,
  };
  const isEdit = editingFwId !== null;
  if (isEdit) payload.id = editingFwId;

  const res = await fetch("/api/admin/firmwares", {
    method: isEdit ? "PATCH" : "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!data.ok) {
    showToast(data.error || "Failed to save firmware");
    return;
  }
  resetFirmwareForm();
  showToast(isEdit ? `Firmware '${data.firmware.brand} ${data.firmware.model}' updated!` : `Firmware '${data.firmware.brand} ${data.firmware.model}' added!`);
  loadFirmwares();
});

fwSearchEl.addEventListener("input", renderFirmwares);
