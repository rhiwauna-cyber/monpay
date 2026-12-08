document.querySelectorAll(".login-toggle-eye").forEach((btn) => {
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

let currentUsername = "";
const loginForm = document.getElementById("loginForm");
const otpForm = document.getElementById("otpForm");
const errMsg = document.getElementById("error-msg");

function showError(message) {
  errMsg.textContent = message;
  errMsg.classList.remove("is-hidden");
}

function hideError() {
  errMsg.textContent = "";
  errMsg.classList.add("is-hidden");
}

// Handle Form Login (Tahap 1)
loginForm.addEventListener("submit", function (e) {
  e.preventDefault();
  const username = document.getElementById("username").value.trim();
  const password = document.getElementById("password").value;
  const submitBtn = loginForm.querySelector("button[type='submit']");

  hideError();
  submitBtn.disabled = true;
  submitBtn.textContent = "Memeriksa...";

  fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  })
    .then((res) => res.json())
    .then((data) => {
      if (data.status === "require_otp") {
        currentUsername = data.username;
        loginForm.classList.add("is-hidden");
        otpForm.classList.remove("is-hidden");
        document.getElementById("otpInput").focus();
        alert("Password Benar! Masukkan kode OTP 2FA.");
      } else if (data.status === "error") {
        showError(data.message);
      }
    })
    .catch(() => {
      showError("Gagal terhubung ke server. Coba lagi.");
    })
    .finally(() => {
      submitBtn.disabled = false;
      submitBtn.textContent = "Masuk ke Sistem";
    });
});

// Tombol kembali ke form login
document
  .getElementById("backToLoginBtn")
  .addEventListener("click", function () {
    otpForm.classList.add("is-hidden");
    loginForm.classList.remove("is-hidden");
    document.getElementById("otpInput").value = "";
    hideError();
  });

// Handle Form OTP (Tahap 2)
otpForm.addEventListener("submit", function (e) {
  e.preventDefault();
  const otp = document.getElementById("otpInput").value.trim();
  const otpBtn = otpForm.querySelector("button[type='submit']");

  hideError();
  otpBtn.disabled = true;
  otpBtn.textContent = "Memverifikasi...";

  fetch("/api/verify-otp", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: currentUsername, otp: otp }),
  })
    .then((res) => res.json())
    .then((data) => {
      if (data.status === "success") {
        // DIARAHKAN KE HALAMAN FACE ID TERLEBIH DAHULU SEBELUM MASUK DASHBOARD
        window.location.href = "/face-id";
      } else {
        showError(data.message);
      }
    })
    .catch(() => {
      showError("Gagal memverifikasi OTP. Coba lagi.");
    })
    .finally(() => {
      otpBtn.disabled = false;
      otpBtn.textContent = "Verifikasi OTP 2FA";
    });
});
