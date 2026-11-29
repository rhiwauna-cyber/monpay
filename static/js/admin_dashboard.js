(() => {
  const alertBox = document.getElementById("admin-alert");
  const settingsForm = document.getElementById("system-settings-form");

  function showAlert(message, type = "success") {
    if (!alertBox) return;
    alertBox.textContent = message;
    alertBox.className = `admin-alert ${type === "error" ? "is-error" : "is-success"} admin-fade-in`;
  }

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
