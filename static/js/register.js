document.querySelectorAll(".toggle-eye").forEach((btn) => {
  btn.addEventListener("click", () => {
    const inputId = btn.getAttribute("data-target");
    const inputEl = document.getElementById(inputId);
    if (!inputEl) return;

    const isHidden = inputEl.type === "password";
    inputEl.type = isHidden ? "text" : "password";

    const eyeOpen = btn.querySelector(".eye-open");
    const eyeClosed = btn.querySelector(".eye-closed");
    if (eyeOpen && eyeClosed) {
      eyeOpen.classList.toggle("is-hidden", isHidden);
      eyeClosed.classList.toggle("is-hidden", !isHidden);
    }
  });
});

const form = document.getElementById("registerForm");
if (form) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msgEl = document.getElementById("regMsg");
    const btn = document.getElementById("btnSubmit");
    msgEl.className = "reg-msg";
    msgEl.textContent = "";

    const payload = {
      full_name: document.getElementById("full_name").value,
      username: document.getElementById("username").value,
      email: document.getElementById("email").value,
      password: document.getElementById("password").value,
      confirm_password: document.getElementById("confirm_password").value,
    };

    btn.disabled = true;
    btn.textContent = "Mendaftarkan...";

    try {
      const res = await fetch("/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (res.ok && data.status === "success") {
        msgEl.className = "reg-msg ok";
        msgEl.textContent = data.message;
        setTimeout(() => {
          window.location.href = "/";
        }, 1400);
      } else {
        msgEl.className = "reg-msg err";
        msgEl.textContent = data.message || "Gagal mendaftar.";
        btn.disabled = false;
        btn.textContent = "Daftar Sekarang";
      }
    } catch (err) {
      msgEl.className = "reg-msg err";
      msgEl.textContent = "Terjadi kesalahan jaringan.";
      btn.disabled = false;
      btn.textContent = "Daftar Sekarang";
    }
  });
}
