const video = document.getElementById("webcam");
const canvas = document.getElementById("canvas");
const statusText = document.getElementById("status-text");
const btnVerify = document.getElementById("btn-verify");
const btnRegister = document.getElementById("btn-register");

function setStatus(message, stateClass = "") {
  statusText.innerText = message;
  statusText.classList.remove("is-ready", "is-error", "is-info");
  if (stateClass) {
    statusText.classList.add(stateClass);
  }
}

async function startCamera() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 300, height: 225 },
    });
    video.srcObject = stream;
    setStatus("Kamera siap. Posisikan wajah di tengah.", "is-ready");
  } catch (err) {
    setStatus("Gagal mengakses kamera!", "is-error");
  }
}

function sendFaceData(actionType) {
  const ctx = canvas.getContext("2d");
  ctx.drawImage(video, 0, 0, 300, 225);
  const imageData = canvas.toDataURL("image/jpeg", 0.9);

  btnVerify.disabled = true;
  btnRegister.disabled = true;
  setStatus("Memproses biometrik di server...", "is-info");

  fetch("/process-face-id", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: actionType, image: imageData }),
  })
    .then((res) => res.json())
    .then((data) => {
      if (data.success) {
        setStatus(data.message, "is-ready");
        setTimeout(() => {
          window.location.href = data.redirect;
        }, 1000);
      } else {
        if (data.need_registration) {
          btnRegister.classList.remove("is-hidden");
        }
        setStatus(data.message, "is-error");
        btnVerify.disabled = false;
        btnRegister.disabled = false;
      }
    })
    .catch((err) => {
      console.error(err);
      setStatus("Terjadi kesalahan pada server.", "is-error");
      btnVerify.disabled = false;
      btnRegister.disabled = false;
    });
}

btnVerify.addEventListener("click", () => sendFaceData("verify"));
btnRegister.addEventListener("click", () => {
  if (confirm("Daftarkan wajah Anda sebagai pemilik akun ini?")) {
    sendFaceData("register");
  }
});

window.addEventListener("DOMContentLoaded", startCamera);
