const adminShell = document.querySelector(".admin-shell");
window.ADMIN_TAB_TOKEN = adminShell ? adminShell.dataset.adminTabToken || "" : "";

(() => {
  const alertBox = document.getElementById("admin-alert");
  const settingsForm = document.getElementById("system-settings-form");

  function showAlert(message, type = "success") {
    if (!alertBox) return;
    alertBox.textContent = message;
    alertBox.className = `admin-alert ${type === "error" ? "is-error" : "is-success"} admin-fade-in`;
  }

  // 1. Kunci akses jika URL Superadmin disalin & dibuka di tab baru
  async function verifySuperadminTab() {
    const tabKey = "monpay_superadmin_tab_active";
    const token = window.ADMIN_TAB_TOKEN || "";

    // Jika tab ini baru dibuka (bukan tab asli sesi login)
    if (!sessionStorage.getItem(tabKey) && !token) {
      window.location.replace("/");
      return;
    }

    try {
      const res = await fetch("/api/superadmin/tab-check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tab_token: token }),
      });
      const data = await res.json();

      if (!res.ok || !data.valid) {
        await fetch("/api/superadmin/lock-session", { method: "POST" });
        window.location.replace("/");
        return;
      }

      sessionStorage.setItem(tabKey, "1");
    } catch (err) {
      window.location.replace("/");
    }
  }

  verifySuperadminTab();

  // 2. Tombol Buka Blokir (Unlock) User
  document.querySelectorAll(".btn-unlock-user").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const userId = btn.dataset.userId;
      const username = btn.dataset.username;
      btn.disabled = true;

      try {
        const res = await fetch(`/superadmin/users/${userId}/unlock`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });
        const data = await res.json();

        if (!res.ok || !data.ok) {
          showAlert(data.message || "Gagal membuka blokir user.", "error");
          btn.disabled = false;
          return;
        }

        showAlert(
          `Akun ${username} berhasil di-unlock dan gagal login direset ke 0.`,
          "success",
        );
        setTimeout(() => window.location.reload(), 650);
      } catch (err) {
        showAlert("Terjadi kesalahan jaringan saat membuka blokir.", "error");
        btn.disabled = false;
      }
    });
  });

  // 3. Tombol Nonaktifkan / Kunci (Lock) User
  document.querySelectorAll(".btn-lock-user").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const userId = btn.dataset.userId;
      const username = btn.dataset.username;
      btn.disabled = true;

      try {
        const res = await fetch(`/superadmin/users/${userId}/lock`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });
        const data = await res.json();

        if (!res.ok || !data.ok) {
          showAlert(data.message || "Gagal menonaktifkan user.", "error");
          btn.disabled = false;
          return;
        }

        showAlert(`Akun ${username} berhasil dinonaktifkan (dikunci).`, "success");
        setTimeout(() => window.location.reload(), 650);
      } catch (err) {
        showAlert("Terjadi kesalahan jaringan saat menonaktifkan user.", "error");
        btn.disabled = false;
      }
    });
  });

  // 4. Form Pengaturan Sistem & Maintenance Mode
  if (settingsForm) {
    settingsForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const maintenanceMode = document.getElementById("maintenance-toggle")
        .checked
        ? 1
        : 0;
      const allowRegistration = document.getElementById("registration-toggle")
        .checked
        ? 1
        : 0;
      const maintenanceMessage = document
        .getElementById("maintenance-message")
        .value.trim();

      try {
        const res = await fetch("/superadmin/settings", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            maintenance_mode: maintenanceMode,
            allow_registration: allowRegistration,
            maintenance_message: maintenanceMessage,
          }),
        });
        const data = await res.json();

        if (!res.ok || !data.ok) {
          showAlert(
            data.message || "Gagal menyimpan pengaturan sistem.",
            "error",
          );
          return;
        }

        showAlert("Pengaturan sistem berhasil diperbarui.", "success");
        setTimeout(() => window.location.reload(), 650);
      } catch (err) {
        showAlert(
          "Terjadi kesalahan jaringan saat menyimpan pengaturan.",
          "error",
        );
      }
    });
  }
})();
