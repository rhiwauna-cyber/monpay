let chartInstance = null;
let idleTimeoutDuration = 5 * 60 * 1000;
let idleTimer = null;
let tabHeartbeatInterval = null;
let isTabLockedByTakeover = false;
let tabChannel = null;

const TAB_STORAGE_KEY = "monpay_dashboard_tab_id";
const TAB_CHANNEL_NAME = "monpay_single_active_tab_channel";

function isDashboardActivePage() {
  return Boolean(document.getElementById("history-rows"));
}

function getOrCreateDashboardTabId() {
  let tabId = sessionStorage.getItem(TAB_STORAGE_KEY);
  if (!tabId) {
    tabId =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `tab_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
    sessionStorage.setItem(TAB_STORAGE_KEY, tabId);
  }
  return tabId;
}

function applyDirectTabLock(message) {
  if (!isDashboardActivePage() || isTabLockedByTakeover) return;
  isTabLockedByTakeover = true;

  if (tabHeartbeatInterval) {
    clearInterval(tabHeartbeatInterval);
    tabHeartbeatInterval = null;
  }

  document.body.classList.add("dashboard-tab-locked");

  document
    .querySelectorAll("button, input, select, textarea, fieldset")
    .forEach((el) => {
      el.setAttribute("disabled", "disabled");
    });

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener(
      "submit",
      (e) => {
        e.preventDefault();
        e.stopImmediatePropagation();
      },
      true,
    );
  });

  const welcomeEl = document.getElementById("welcome-text");
  if (welcomeEl) {
    welcomeEl.textContent =
      message || "Tab Terkunci — Sesi Aktif Berada di Tab Baru";
  }
}

function broadcastTabTakeover(activeTabId) {
  if (typeof BroadcastChannel === "undefined" || !isDashboardActivePage()) {
    return;
  }
  if (!tabChannel) {
    tabChannel = new BroadcastChannel(TAB_CHANNEL_NAME);
  }
  tabChannel.postMessage({
    type: "TAB_TAKEOVER",
    activeTabId,
  });
}

function initTabChannelListener() {
  if (typeof BroadcastChannel === "undefined" || !isDashboardActivePage()) {
    return;
  }
  if (!tabChannel) {
    tabChannel = new BroadcastChannel(TAB_CHANNEL_NAME);
  }

  tabChannel.onmessage = (event) => {
    if (!isDashboardActivePage() || isTabLockedByTakeover) return;
    const payload = event.data || {};
    if (payload.type !== "TAB_TAKEOVER") return;

    const myTabId = getOrCreateDashboardTabId();
    if (payload.activeTabId && payload.activeTabId !== myTabId) {
      applyDirectTabLock("Tab Terkunci — Sesi Aktif Berada di Tab Baru");
    }
  };
}

async function syncSingleActiveTab(forceTakeover = false) {
  if (!isDashboardActivePage() || isTabLockedByTakeover) return;

  const tabId = getOrCreateDashboardTabId();
  const endpoint = forceTakeover
    ? "/api/session/takeover"
    : "/api/session/tab-ping";

  try {
    const res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tab_id: tabId }),
    });

    if (res.status === 401) {
      return;
    }

    const data = await res.json();

    if (forceTakeover && res.ok && data && data.active) {
      broadcastTabTakeover(tabId);
      return;
    }

    if (data && data.active === false && data.reason === "taken_over") {
      applyDirectTabLock(data.message);
    }
  } catch (err) {
    console.error("Gagal sinkronisasi tab aktif:", err);
  }
}

function triggerAutoLogout(reason) {
  console.log("Sesi berakhir karena: " + reason);
  fetch("/api/logout", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  })
    .then(() => {
      sessionStorage.removeItem(TAB_STORAGE_KEY);
      window.location.href = "/";
    })
    .catch(() => {
      sessionStorage.removeItem(TAB_STORAGE_KEY);
      window.location.href = "/";
    });
}

function resetIdleTimer() {
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => {
    triggerAutoLogout("Tidak ada aktivitas (Idle timeout)");
  }, idleTimeoutDuration);
}

// === FETCH USER DATA & RENDER ===
async function loadUserData() {
  try {
    const res = await fetch("/api/user-data");
    const data = await res.json();

    if (data.status === "success") {
      const welcomeEl = document.getElementById("welcome-text");
      const accEl = document.getElementById("acc-number");
      const balanceEl = document.getElementById("total-balance");

      if (welcomeEl && !isTabLockedByTakeover) {
        welcomeEl.innerText = `Selamat Datang, ${data.user.full_name}`;
      }
      if (accEl) accEl.innerText = data.user.account_number;
      if (balanceEl) {
        balanceEl.innerText = `Rp ${data.user.balance.toLocaleString("id-ID")}`;
      }

      renderTransactions(data.transactions || []);
      renderAnalyticsChart(data.transactions || []);
    }
  } catch (err) {
    console.error("Gagal memuat data user:", err);
  }
}

// RENDER TABEL RIWAYAT
function renderTransactions(txs) {
  const tbody = document.getElementById("history-rows");
  if (!tbody) return;

  tbody.innerHTML = "";
  let totalOut = 0;
  let totalIn = 0;

  txs.forEach((tx) => {
    if (tx.type === "OUT") totalOut += tx.amount;
    if (tx.type === "IN") totalIn += tx.amount;

    const tr = document.createElement("tr");
    const isOut = tx.type === "OUT";

    const tdDate = document.createElement("td");
    tdDate.textContent = tx.date;

    const tdCategory = document.createElement("td");
    const spanBadge = document.createElement("span");
    spanBadge.className = "user-badge";
    spanBadge.textContent = tx.category;
    tdCategory.appendChild(spanBadge);

    const tdTitle = document.createElement("td");
    const strongTitle = document.createElement("strong");
    strongTitle.textContent = tx.title;
    tdTitle.appendChild(strongTitle);

    const tdRecipient = document.createElement("td");
    tdRecipient.textContent = tx.recipient;

    const tdAmount = document.createElement("td");
    tdAmount.className = isOut ? "text-danger" : "text-success";
    tdAmount.textContent = `${isOut ? "-" : "+"} Rp ${tx.amount.toLocaleString("id-ID")}`;

    tr.appendChild(tdDate);
    tr.appendChild(tdCategory);
    tr.appendChild(tdTitle);
    tr.appendChild(tdRecipient);
    tr.appendChild(tdAmount);

    tbody.appendChild(tr);
  });

  const outEl = document.getElementById("total-out");
  const inEl = document.getElementById("total-in");

  if (outEl) outEl.innerText = `Rp ${totalOut.toLocaleString("id-ID")}`;
  if (inEl) inEl.innerText = `Rp ${totalIn.toLocaleString("id-ID")}`;
}

// RENDER MONITORING CHART
function renderAnalyticsChart(txs) {
  const chartEl = document.getElementById("analyticsChart");
  if (!chartEl) return;

  const ctx = chartEl.getContext("2d");
  if (chartInstance) chartInstance.destroy();

  const labels = txs
    .slice(0, 5)
    .map((t) => String(t.date).split(" ")[0])
    .reverse();
  const amounts = txs
    .slice(0, 5)
    .map((t) => t.amount)
    .reverse();

  chartInstance = new Chart(ctx, {
    type: "line",
    data: {
      labels: labels.length ? labels : ["Day 1", "Day 2", "Day 3"],
      datasets: [
        {
          label: "Volume Transaksi (Rp)",
          data: amounts.length ? amounts : [0, 0, 0],
          borderColor: "#00c6ff",
          backgroundColor: "rgba(0, 198, 255, 0.1)",
          fill: true,
          tension: 0.4,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: "#202e46" }, ticks: { color: "#8a99ad" } },
        y: { grid: { color: "#202e46" }, ticks: { color: "#8a99ad" } },
      },
    },
  });
}

// SWITCH TAB NAVIGATION
function switchTab(tabName, clickedBtn = null) {
  if (isTabLockedByTakeover) return;

  document
    .querySelectorAll(".tab-page")
    .forEach((el) => el.classList.add("hidden"));
  document
    .querySelectorAll(".menu-item")
    .forEach((el) => el.classList.remove("active"));

  const targetTab = document.getElementById(`tab-${tabName}`);
  if (targetTab) targetTab.classList.remove("hidden");

  if (clickedBtn) {
    clickedBtn.classList.add("active");
  }
}

// HANDLER LOGOUT
async function handleLogout() {
  try {
    await fetch("/api/logout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
  } catch (err) {
    console.error("Error saat logout:", err);
  } finally {
    sessionStorage.removeItem(TAB_STORAGE_KEY);
    window.location.href = "/";
  }
}

// HANDLER TRANSACTIONS
async function sendTransaction(payload) {
  if (isTabLockedByTakeover) return;
  try {
    const res = await fetch("/api/transaction", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    alert(data.message);
    if (data.status === "success") {
      loadUserData();
      switchTab("dashboard");
    }
  } catch (err) {
    alert("Gagal melakukan transaksi!");
  }
}

// INITIALIZE TRANSACTION FORMS SAFELY
function initTransactionForms() {
  const formTf = document.getElementById("form-transfer");
  if (formTf) {
    formTf.addEventListener("submit", (e) => {
      e.preventDefault();
      if (isTabLockedByTakeover) return;
      sendTransaction({
        type: "OUT",
        title: `Transfer ${document.getElementById("tf-type")?.value || ""}`,
        recipient: document.getElementById("tf-target")?.value || "",
        amount: parseFloat(document.getElementById("tf-amount")?.value || 0),
        category: "Transfer",
      });
    });
  }

  const formBills = document.getElementById("form-bills");
  if (formBills) {
    formBills.addEventListener("submit", (e) => {
      e.preventDefault();
      if (isTabLockedByTakeover) return;
      sendTransaction({
        type: "OUT",
        title: document.getElementById("bill-type")?.value || "",
        recipient: document.getElementById("bill-target")?.value || "",
        amount: parseFloat(document.getElementById("bill-amount")?.value || 0),
        category: "Utility",
      });
    });
  }

  const formEwallet = document.getElementById("form-ewallet");
  if (formEwallet) {
    formEwallet.addEventListener("submit", (e) => {
      e.preventDefault();
      if (isTabLockedByTakeover) return;
      const provider = document.getElementById("ewallet-provider")?.value || "";
      const target = document.getElementById("ewallet-target")?.value || "";
      sendTransaction({
        type: "OUT",
        title: `Top Up ${provider}`,
        recipient: `${provider} (${target})`,
        amount: parseFloat(
          document.getElementById("ewallet-amount")?.value || 0,
        ),
        category: "Top Up",
      });
    });
  }

  const formQris = document.getElementById("form-qris");
  if (formQris) {
    formQris.addEventListener("submit", (e) => {
      e.preventDefault();
      if (isTabLockedByTakeover) return;
      sendTransaction({
        type: "OUT",
        title: "Pembayaran QRIS",
        recipient: document.getElementById("qris-merchant")?.value || "",
        amount: parseFloat(document.getElementById("qris-amount")?.value || 0),
        category: "QRIS",
      });
    });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const loginForm = document.getElementById("loginForm");

  if (isDashboardActivePage()) {
    initTabChannelListener();
    loadUserData();
    initTransactionForms();
    syncSingleActiveTab(true);

    tabHeartbeatInterval = setInterval(() => {
      if (!isTabLockedByTakeover) {
        syncSingleActiveTab(false);
      }
    }, 3000);
  }

  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const usernameInput = document.getElementById("username").value;
      const passwordInput = document.getElementById("password").value;

      try {
        const res = await fetch("/api/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username: usernameInput,
            password: passwordInput,
          }),
        });

        const data = await res.json();

        if (data.status === "success") {
          window.location.href = "/";
        } else {
          alert(data.message || "Login gagal!");
        }
      } catch (err) {
        console.error("Error login:", err);
        alert("Terjadi kesalahan koneksi server.");
      }
    });
  }

  document.querySelectorAll(".menu-item[data-tab]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      if (isTabLockedByTakeover) return;
      const tabName = btn.getAttribute("data-tab");
      switchTab(tabName, e.currentTarget);
    });
  });

  const logoutBtn = document.getElementById("logoutBtn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", (e) => {
      e.preventDefault();
      handleLogout();
    });
  }
});

window.addEventListener("mousemove", resetIdleTimer);
window.addEventListener("keypress", resetIdleTimer);
window.addEventListener("click", resetIdleTimer);
window.addEventListener("scroll", resetIdleTimer);

document.addEventListener("visibilitychange", function () {
  if (!document.hidden && !isTabLockedByTakeover && isDashboardActivePage()) {
    syncSingleActiveTab(true);
  }
});

resetIdleTimer();
