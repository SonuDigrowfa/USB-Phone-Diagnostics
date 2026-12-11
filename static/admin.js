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
  }
})();
