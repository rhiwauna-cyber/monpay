from functools import wraps
import os
import random
import base64
import threading
import urllib.request
from datetime import datetime, timedelta

from flask import Flask, render_template, request, redirect, url_for, session, jsonify, g
import mysql.connector
from mysql.connector import Error
from werkzeug.security import generate_password_hash, check_password_hash
import cv2
import numpy as np
import requests
import jwt
import secrets

app = Flask(__name__, template_folder='templates', static_folder='static')
app.secret_key = 'monpay_super_secret_key_yang_sangat_aman_dan_panjang'
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=bool(os.environ.get('RAILWAY_ENVIRONMENT') or os.environ.get('PORT'))
)

# Penyimpanan tab dashboard aktif per user_id di MySQL (Single Active Tab lintas worker)
ACTIVE_TABS_TABLE_READY = False
ACTIVE_TABS_LOCK = threading.Lock()


def ensure_active_tabs_table(cursor):
    global ACTIVE_TABS_TABLE_READY
    if ACTIVE_TABS_TABLE_READY:
        return
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS active_dashboard_tabs (
            user_id INT PRIMARY KEY,
            tab_id VARCHAR(128) NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        )
        """
    )
    ACTIVE_TABS_TABLE_READY = True


def set_active_dashboard_tab(user_id, tab_id):
    if not user_id or not tab_id:
        return
    conn = get_db_connection()
    if not conn:
        return
    try:
        with ACTIVE_TABS_LOCK:
            cursor = conn.cursor()
            ensure_active_tabs_table(cursor)
            cursor.execute(
                """
                INSERT INTO active_dashboard_tabs (user_id, tab_id)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE tab_id = VALUES(tab_id)
                """,
                (int(user_id), str(tab_id))
            )
            conn.commit()
            cursor.close()
    except Error as e:
        print(f"Error menyimpan active_dashboard_tabs: {e}")
    finally:
        conn.close()


def get_active_dashboard_tab(user_id):
    if not user_id:
        return None
    conn = get_db_connection()
    if not conn:
        return None
    try:
        with ACTIVE_TABS_LOCK:
            cursor = conn.cursor(dictionary=True)
            ensure_active_tabs_table(cursor)
            cursor.execute(
                "SELECT tab_id FROM active_dashboard_tabs WHERE user_id = %s LIMIT 1",
                (int(user_id),)
            )
            row = cursor.fetchone()
            cursor.close()
            return row['tab_id'] if row else None
    except Error as e:
        print(f"Error membaca active_dashboard_tabs: {e}")
        return None
    finally:
        conn.close()


def clear_active_dashboard_tab(user_id):
    if not user_id:
        return
    conn = get_db_connection()
    if not conn:
        return
    try:
        with ACTIVE_TABS_LOCK:
            cursor = conn.cursor()
            ensure_active_tabs_table(cursor)
            cursor.execute(
                "DELETE FROM active_dashboard_tabs WHERE user_id = %s",
                (int(user_id),)
            )
            conn.commit()
            cursor.close()
    except Error as e:
        print(f"Error menghapus active_dashboard_tabs: {e}")
    finally:
        conn.close()


@app.before_request
def set_csp_nonce():
    g.csp_nonce = secrets.token_urlsafe(16)


@app.context_processor
def inject_csp_nonce():
    return {'csp_nonce': getattr(g, 'csp_nonce', '')}


@app.after_request
def apply_security_headers(response):
    nonce = getattr(g, 'csp_nonce', '')
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    if request.is_secure or os.environ.get('RAILWAY_ENVIRONMENT') or os.environ.get('PORT'):
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "form-action 'self'; "
        "object-src 'none'; "
        "frame-ancestors 'self'; "
        "base-uri 'self'"
    )
    return response


# Konfigurasi Brevo Transactional Email API via Environment Variables Railway
BREVO_API_KEY = os.environ.get('BREVO_API_KEY')
SENDER_EMAIL = os.environ.get('SENDER_EMAIL', 'rhiwauna@gmail.com')

# Konfigurasi Database MySQL (Otomatis deteksi Railway atau Local Laragon)
db_config = {
    'host': os.environ.get('MYSQLHOST', 'shuttle.proxy.rlwy.net'),
    'user': os.environ.get('MYSQLUSER', 'root'),
    'password': os.environ.get('MYSQLPASSWORD') or os.environ.get('MYSQL_ROOT_PASSWORD', ''),
    'database': os.environ.get('MYSQLDATABASE') or os.environ.get('MYSQL_DATABASE', 'monpay_db'),
    'port': int(os.environ.get('MYSQLPORT', 38481))
}

SSO_SECRET_KEY = os.environ.get('SSO_SECRET_KEY', 'SSO_KELOMPOK_7_KUNCI_RAHASIA_2026')


def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host=os.environ.get('MYSQLHOST', 'shuttle.proxy.rlwy.net'),
            user=os.environ.get('MYSQLUSER', 'root'),
            password=os.environ.get('MYSQLPASSWORD') or os.environ.get('MYSQL_ROOT_PASSWORD', ''),
            database=os.environ.get('MYSQLDATABASE') or os.environ.get('MYSQL_DATABASE', 'monpay_db'),
            port=int(os.environ.get('MYSQLPORT', 38481)),
            ssl_disabled=True,
            connection_timeout=5
        )
        return connection
    except Error as e:
        print(f"Error connecting to MySQL: {e}")
        return None


def get_system_settings(cursor):
    try:
        cursor.execute(
            "SELECT maintenance_mode, maintenance_message, allow_registration FROM system_settings WHERE id = 1"
        )
        row = cursor.fetchone()
        if not row:
            return {
                'maintenance_mode': 0,
                'maintenance_message': 'Sistem sedang dalam pemeliharaan. Silakan coba beberapa saat lagi.',
                'allow_registration': 1
            }
        return {
            'maintenance_mode': int(row.get('maintenance_mode', 0)),
            'maintenance_message': row.get('maintenance_message') or 'Sistem sedang dalam pemeliharaan. Silakan coba beberapa saat lagi.',
            'allow_registration': int(row.get('allow_registration', 1))
        }
    except Error as e:
        print(f"Error membaca system_settings: {e}")
        return {
            'maintenance_mode': 0,
            'maintenance_message': 'Sistem sedang dalam pemeliharaan. Silakan coba beberapa saat lagi.',
            'allow_registration': 1
        }


def log_security_event(username, event_type, description):
    conn = get_db_connection()
    if not conn:
        return
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO security_logs (username, event_type, description) VALUES (%s, %s, %s)",
            (username, event_type, description)
        )
        conn.commit()
        cursor.close()
    except Error as e:
        print(f"Error mencatat security_logs: {e}")
    finally:
        conn.close()


@app.before_request
def configure_session_behavior():
    session.permanent = False
    g.csp_nonce = secrets.token_urlsafe(16)


@app.before_request
def check_maintenance_mode():
    exempt_endpoints = {
        'static',
        'configure_session_behavior',
        'set_csp_nonce',
        'maintenance_page',
        'index',
        'face_id_page',
        'login',
        'verify_otp',
        'api_send_otp',
        'process_face_id',
        'logout',
        'api_logout',
        'session_tab_ping',
        'session_takeover',
        'session_lock_tab',
        'sso_callback',
        'superadmin_dashboard',
        'superadmin_unlock_user',
        'superadmin_update_settings'
    }
    if request.endpoint in exempt_endpoints or request.endpoint is None:
        return None
    if session.get('role') == 'superadmin':
        return None

    conn = get_db_connection()
    if not conn:
        return None

    cursor = conn.cursor(dictionary=True)
    settings = get_system_settings(cursor)
    cursor.close()
    conn.close()

    if settings['maintenance_mode']:
        if request.path.startswith('/api/') or request.is_json:
            return jsonify({'status': 'error', 'message': settings['maintenance_message']}), 503
        return render_template('maintenance.html', message=settings['maintenance_message']), 503
    return None


@app.route('/maintenance')
def maintenance_page():
    conn = get_db_connection()
    message = 'Sistem sedang dalam pemeliharaan. Silakan coba beberapa saat lagi.'
    if conn:
        cursor = conn.cursor(dictionary=True)
        settings = get_system_settings(cursor)
        message = settings['maintenance_message']
        cursor.close()
        conn.close()
    return render_template('maintenance.html', message=message)


def get_dashboard_redirect_url():
    return url_for('index')


def superadmin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session or not session.get('face_verified'):
            return redirect(url_for('index'))
        if session.get('role') != 'superadmin':
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated


def render_superadmin_view():
    conn = get_db_connection()
    if not conn:
        return "Koneksi database gagal.", 500

    tab_token = secrets.token_urlsafe(24)
    session['admin_tab_token'] = tab_token

    cursor = conn.cursor(dictionary=True)
    settings = get_system_settings(cursor)

    cursor.execute("SELECT id, username, email, role, failed_login_attempts, is_locked FROM users ORDER BY id ASC")
    users = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) AS total_users, COALESCE(SUM(is_locked), 0) AS locked_users FROM users")
    user_stats = cursor.fetchone()

    cursor.execute("SELECT COUNT(*) AS total_transactions FROM transactions")
    tx_stats = cursor.fetchone()

    cursor.execute("SELECT username, event_type, description, created_at FROM security_logs ORDER BY id DESC LIMIT 15")
    logs = cursor.fetchall()

    cursor.close()
    conn.close()

    stats = {
        'total_users': user_stats['total_users'] if user_stats else 0,
        'locked_users': int(user_stats['locked_users']) if user_stats else 0,
        'total_transactions': tx_stats['total_transactions'] if tx_stats else 0
    }
    return render_template(
        'admin.html',
        stats=stats,
        settings=settings,
        users=users,
        logs=logs,
        admin_tab_token=tab_token
    )


@app.route('/api/superadmin/tab-check', methods=['POST'])
@superadmin_required
def superadmin_tab_check():
    data = request.get_json(silent=True) or {}
    client_token = data.get('tab_token')
    server_token = session.get('admin_tab_token')
    if not client_token or client_token != server_token:
        return jsonify({'valid': False}), 401
    return jsonify({'valid': True})


@app.route('/api/superadmin/lock-session', methods=['POST'])
def superadmin_lock_session():
    session.clear()
    return jsonify({'status': 'locked'})


def send_otp_brevo_sync(receiver_email, otp, full_name='User'):
    api_key = os.environ.get('BREVO_API_KEY') or BREVO_API_KEY
    sender = os.environ.get('SENDER_EMAIL') or SENDER_EMAIL

    if not api_key:
        print("[INFO 2FA] BREVO_API_KEY belum diset di environment.", flush=True)
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": api_key,
        "content-type": "application/json"
    }
    payload = {
        "sender": {
            "name": "MonPay Security",
            "email": sender
        },
        "to": [
            {
                "email": receiver_email
            }
        ],
        "subject": f"Kode Verifikasi 2FA MonPay Ledger: {otp}",
        "textContent": (
            f"Halo {full_name},\n\n"
            f"Kode verifikasi Two-Factor Authentication (2FA) MonPay Anda adalah: {otp}\n\n"
            f"Kode ini berlaku selama 5 menit.\n\n"
            f"Salam,\nMonPay Security Team"
        )
    }

    try:
        res = requests.post(url, json=payload, headers=headers, timeout=10)
        if res.status_code in (200, 201, 202):
            print(f"[INFO 2FA] Email OTP berhasil dikirim ke {receiver_email} via Brevo.", flush=True)
            return True
        else:
            print(f"[INFO 2FA] Brevo API gagal ({res.status_code}): {res.text}", flush=True)
            return False
    except Exception as e:
        print(f"[INFO 2FA] Gagal kirim email via Brevo ({e}), gunakan OTP di Deploy Logs.", flush=True)
        return False


def send_otp_email(receiver_email, otp, full_name='User'):
    try:
        threading.Thread(
            target=send_otp_brevo_sync,
            args=(receiver_email, otp, full_name),
            daemon=True
        ).start()
        return True
    except Exception as e:
        print(f"Gagal kirim email: {e}")
        return False


@app.route('/')
def index():
    if 'user_id' in session and session.get('face_verified'):
        if session.get('role') == 'superadmin':
            return render_superadmin_view()
        return render_template('index.html')
    elif 'user_id' in session:
        return redirect(url_for('face_id_page'))
    return render_template('login.html')


# --- RUTE HALAMAN FACE ID ---
@app.route('/face-id')
def face_id_page():
    if 'user_id' not in session:
        return redirect(url_for('index'))
    return render_template('face_id.html')


# RUTE LOGIN (TAHAP 1) - BERSIH TOTAL TANPA BLOKING EKSTERNAL
@app.route('/api/login', methods=['POST'])
def login():
    data = request.json or {}
    username = data.get('username')
    password = data.get('password')

    conn = get_db_connection()
    if not conn:
        return jsonify({'status': 'error', 'message': 'Koneksi database gagal!'}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute('SELECT * FROM users WHERE username = %s', (username,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        log_security_event(username, 'LOGIN_FAILED', 'Percobaan login dengan username tidak terdaftar')
        return jsonify({'status': 'error', 'message': 'Username atau password salah!'}), 401

    if user.get('is_locked', 0) == 1:
        cursor.close()
        conn.close()
        log_security_event(user['username'], 'LOGIN_BLOCKED', 'Percobaan login pada akun yang terkunci')
        return jsonify({'status': 'error', 'message': 'Akun terkunci karena 3x salah sandi!'}), 403

    password_matched = False
    try:
        if check_password_hash(user['password'], password):
            password_matched = True
    except ValueError:
        pass

    if not password_matched and user['password'] == password:
        password_matched = True

    if password_matched:
        otp = str(random.randint(100000, 999999))
        expiry = datetime.now() + timedelta(minutes=5)

        cursor.execute(
            'UPDATE users SET failed_login_attempts = 0, otp_code = %s, otp_expiry = %s WHERE id = %s',
            (otp, expiry, user['id'])
        )
        conn.commit()
        cursor.close()
        conn.close()

        print(f"\n[KODE OTP 2FA DARI TERMINAL]: {otp}\n", flush=True)

        email_tujuan = user.get('email') or SENDER_EMAIL
        send_otp_email(email_tujuan, otp, user.get('full_name', 'User'))

        return jsonify({
            'status': 'require_otp',
            'message': 'Password benar! Masukkan kode OTP.',
            'username': username
        })
    else:
        attempts = int(user.get('failed_login_attempts', 0)) + 1
        if attempts >= 3:
            cursor.execute('UPDATE users SET failed_login_attempts = %s, is_locked = 1 WHERE id = %s', (attempts, user['id']))
            conn.commit()
            cursor.close()
            conn.close()
            log_security_event(user['username'], 'AUTO_BLOCK', 'Akun otomatis dikunci setelah 3x gagal login')
            return jsonify({'status': 'error', 'message': 'Akun terkunci karena 3x salah sandi.'}), 403
        else:
            cursor.execute('UPDATE users SET failed_login_attempts = %s WHERE id = %s', (attempts, user['id']))
            conn.commit()
            cursor.close()
            conn.close()
            sisa = 3 - attempts
            log_security_event(user['username'], 'LOGIN_FAILED', f'Password salah (percobaan ke-{attempts})')
            return jsonify({'status': 'error', 'message': f'Password salah! Sisa kesempatan {sisa} kali.'}), 401


@app.route('/register')
def register_page():
    if 'user_id' in session and session.get('face_verified'):
        return redirect(url_for('index'))

    conn = get_db_connection()
    allow_reg = 1
    if conn:
        cursor = conn.cursor(dictionary=True)
        settings = get_system_settings(cursor)
        allow_reg = settings.get('allow_registration', 1)
        cursor.close()
        conn.close()

    return render_template('register.html', allow_registration=allow_reg)


@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.get_json(silent=True) or {}
    full_name = (data.get('full_name') or '').strip()
    username = (data.get('username') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    confirm_password = data.get('confirm_password') or ''

    conn = get_db_connection()
    if not conn:
        return jsonify({'status': 'error', 'message': 'Koneksi database gagal!'}), 500

    cursor = conn.cursor(dictionary=True)
    settings = get_system_settings(cursor)

    if int(settings.get('allow_registration', 1)) != 1:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Pendaftaran akun baru sedang ditutup oleh Superadmin.'}), 403

    if not full_name or not username or not email or not password:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Semua kolom wajib diisi!'}), 400

    if len(password) < 6:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Password minimal 6 karakter!'}), 400

    if password != confirm_password:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Konfirmasi password tidak cocok!'}), 400

    cursor.execute('SELECT id FROM users WHERE username = %s OR email = %s LIMIT 1', (username, email))
    if cursor.fetchone():
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Username atau email sudah terdaftar!'}), 409

    hashed_password = generate_password_hash(password)
    account_number = f"88{random.randint(10000000, 99999999)}"

    cursor.execute(
        '''
        INSERT INTO users (username, email, password, full_name, account_number, balance, role, is_locked, failed_login_attempts)
        VALUES (%s, %s, %s, %s, %s, %s, 'user', 0, 0)
        ''',
        (username, email, hashed_password, full_name, account_number, 0.00)
    )
    conn.commit()
    cursor.close()
    conn.close()

    log_security_event(username, 'USER_REGISTER', f'Registrasi akun baru dengan email {email}')

    return jsonify({
        'status': 'success',
        'message': 'Registrasi berhasil! Silakan login menggunakan akun baru Anda.'
    })


# RUTE VERIFIKASI OTP (TAHAP 2)
@app.route('/api/verify-otp', methods=['POST'])
def verify_otp():
    data = request.json or {}
    username = data.get('username')
    entered_otp = data.get('otp')

    conn = get_db_connection()
    if not conn:
        return jsonify({'status': 'error', 'message': 'Koneksi database gagal!'}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute('SELECT * FROM users WHERE username = %s', (username,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'User tidak ditemukan'}), 404

    if user.get('otp_code') and user['otp_code'] == entered_otp:
        if user.get('otp_expiry') and datetime.now() <= user['otp_expiry']:
            cursor.execute('UPDATE users SET otp_code = NULL, otp_expiry = NULL WHERE id = %s', (user['id'],))
            conn.commit()
            cursor.close()
            conn.close()

            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user.get('role') or 'user'
            session['face_verified'] = False

            return jsonify({'status': 'success', 'message': 'OTP Berhasil! Lanjutkan ke Face ID.'})
        else:
            cursor.close()
            conn.close()
            return jsonify({'status': 'error', 'message': 'Kode OTP kedaluwarsa!'}), 400
    else:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Kode OTP salah!'}), 400


@app.route('/api/user-data', methods=['GET'])
def get_user_data():
    if 'user_id' not in session or not session.get('face_verified'):
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('SELECT full_name, account_number, balance FROM users WHERE id = %s', (session['user_id'],))
    user = cursor.fetchone()

    cursor.execute('SELECT type, title, recipient, amount, category, date FROM transactions WHERE user_id = %s ORDER BY id DESC', (session['user_id'],))
    transactions = cursor.fetchall()

    cursor.close()
    conn.close()

    for t in transactions:
        t['amount'] = float(t['amount'])
        t['date'] = t['date'].strftime('%Y-%m-%d %H:%M:%S') if isinstance(t['date'], datetime) else str(t['date'])

    return jsonify({
        'status': 'success',
        'user': {
            'full_name': user['full_name'],
            'account_number': user['account_number'],
            'balance': float(user['balance'])
        },
        'transactions': transactions
    })


@app.route('/api/transaction', methods=['POST'])
def process_transaction():
    if 'user_id' not in session or not session.get('face_verified'):
        return jsonify({'status': 'error', 'message': 'Unauthorized'}), 401

    data = request.json or {}
    tx_type = data.get('type')
    title = data.get('title')
    recipient = data.get('recipient')
    amount = float(data.get('amount', 0))
    category = data.get('category')

    if amount <= 0:
        return jsonify({'status': 'error', 'message': 'Nominal tidak valid!'}), 400

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute('SELECT balance FROM users WHERE id = %s', (session['user_id'],))
    user = cursor.fetchone()
    current_balance = float(user['balance'])

    if tx_type == 'OUT' and current_balance < amount:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'Saldo tidak mencukupi!'}), 400

    new_balance = current_balance + amount if tx_type == 'IN' else current_balance - amount

    cursor.execute('UPDATE users SET balance = %s WHERE id = %s', (new_balance, session['user_id']))
    cursor.execute('''
        INSERT INTO transactions (user_id, type, title, recipient, amount, category)
        VALUES (%s, %s, %s, %s, %s, %s)
    ''', (session['user_id'], tx_type, title, recipient, amount, category))

    conn.commit()
    cursor.close()
    conn.close()

    return jsonify({
        'status': 'success',
        'message': 'Transaksi berhasil diproses',
        'new_balance': new_balance
    })


# --- AUTO-DOWNLOAD & LOAD CASCADE DETECTOR ---
FACE_DIR = 'face_data'
if not os.path.exists(FACE_DIR):
    os.makedirs(FACE_DIR)

cascade_path = os.path.join(FACE_DIR, 'haarcascade_frontalface_default.xml')
if not os.path.exists(cascade_path):
    url = "https://raw.githubusercontent.com/opencv/opencv/master/data/haarcascades/haarcascade_frontalface_default.xml"
    try:
        urllib.request.urlretrieve(url, cascade_path)
    except Exception as e:
        print("Gagal download cascade:", e)

face_cascade = cv2.CascadeClassifier(cascade_path)


def decode_base64_image(data_url):
    header, encoded = data_url.split(",", 1)
    img_bytes = base64.b64decode(encoded)
    np_arr = np.frombuffer(img_bytes, np.uint8)
    return cv2.imdecode(np_arr, cv2.IMREAD_GRAYSCALE)


@app.route('/process-face-id', methods=['POST'])
def process_face_id():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Sesi login habis, silakan login ulang.'}), 401

    user_id = str(session['user_id'])
    model_path = os.path.join(FACE_DIR, f'model_{user_id}.yml')

    data = request.get_json() or {}
    action = data.get('action')
    image_data = data.get('image')

    if not image_data:
        return jsonify({'success': False, 'message': 'Gambar tidak diterima.'})

    gray_img = decode_base64_image(image_data)
    faces = face_cascade.detectMultiScale(gray_img, scaleFactor=1.2, minNeighbors=5, minSize=(80, 80))

    if len(faces) == 0:
        return jsonify({'success': False, 'message': 'Wajah tidak terdeteksi! Posisikan wajah jelas di depan kamera.'})

    (x, y, w, h) = faces[0]
    face_roi = cv2.resize(gray_img[y:y+h, x:x+w], (200, 200))

    recognizer = cv2.face.LBPHFaceRecognizer_create()

    if action == 'register' or not os.path.exists(model_path):
        recognizer.train([face_roi], np.array([int(user_id)]))
        recognizer.save(model_path)
        clear_active_dashboard_tab(session.get('user_id'))
        session['face_verified'] = True
        log_security_event(session.get('username'), 'FACE_ID_REGISTER', 'Mendaftarkan data biometrik Face ID')
        return jsonify({
            'success': True,
            'message': 'Wajah berhasil didaftarkan sebagai kunci biometrik!',
            'redirect': get_dashboard_redirect_url()
        })

    recognizer.read(model_path)
    label, confidence = recognizer.predict(face_roi)

    print(f"[DEBUG FACE ID] User: {user_id} | Confidence Score: {confidence}")

    if confidence < 85:
        clear_active_dashboard_tab(session.get('user_id'))
        session['face_verified'] = True
        log_security_event(session.get('username'), 'LOGIN_SUCCESS', f'Login penuh berhasil via OTP & Face ID (role={session.get("role", "user")})')
        return jsonify({
            'success': True,
            'message': f'Wajah dikenali! (Skor kemiripan: {round(100 - confidence, 1)}%)',
            'redirect': get_dashboard_redirect_url()
        })
    else:
        log_security_event(session.get('username'), 'FACE_ID_FAILED', f'Verifikasi wajah gagal (confidence={round(confidence, 1)})')
        return jsonify({
            'success': False,
            'message': 'AKSES DITOLAK! Wajah tidak cocok dengan pemilik akun ini.'
        })


# --- RUTE KIRIM OTP KE EMAIL ---
@app.route('/api/send-otp', methods=['POST'])
def api_send_otp():
    data = request.json or {}
    username = data.get('username')

    conn = get_db_connection()
    if not conn:
        return jsonify({'status': 'error', 'message': 'Koneksi database gagal!'}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute('SELECT * FROM users WHERE username = %s', (username,))
    user = cursor.fetchone()

    if not user:
        cursor.close()
        conn.close()
        return jsonify({'status': 'error', 'message': 'User tidak ditemukan'}), 404

    otp = str(random.randint(100000, 999999))
    expiry = datetime.now() + timedelta(minutes=5)

    cursor.execute('UPDATE users SET otp_code = %s, otp_expiry = %s WHERE id = %s', (otp, expiry, user['id']))
    conn.commit()
    cursor.close()
    conn.close()

    receiver_email = user.get('email') or SENDER_EMAIL

    try:
        send_otp_email(receiver_email, otp, user.get('full_name', 'User'))
        return jsonify({'status': 'success', 'message': 'Kode OTP sedang dikirim ke email!'})
    except Exception as e:
        print(f"Gagal kirim email: {e}")
        return jsonify({'status': 'error', 'message': f'Gagal mengirim email: {str(e)}'}), 500


@app.route('/sso-callback')
def sso_callback():
    token = request.args.get('token')
    if not token:
        return "Token SSO tidak ditemukan.", 400

    try:
        payload = jwt.decode(token, SSO_SECRET_KEY, algorithms=['HS256'], leeway=15)
    except jwt.ExpiredSignatureError:
        return "Token SSO sudah kedaluwarsa. Silakan ulangi dari portal SSO.", 401
    except jwt.InvalidTokenError as e:
        return f"Token SSO tidak valid: {e}", 401

    conn = get_db_connection()
    matched_user = None

    if conn:
        try:
            cursor = conn.cursor(dictionary=True)
            sso_email = payload.get('email')
            sso_username = payload.get('username')

            if sso_email:
                cursor.execute("SELECT id, username, role FROM users WHERE email = %s LIMIT 1", (sso_email,))
                matched_user = cursor.fetchone()

            if not matched_user and sso_username:
                cursor.execute("SELECT id, username, role FROM users WHERE username = %s LIMIT 1", (sso_username,))
                matched_user = cursor.fetchone()

            if not matched_user:
                cursor.execute("SELECT id, username, role FROM users ORDER BY id ASC LIMIT 1")
                matched_user = cursor.fetchone()

            cursor.close()
        except Error as e:
            print(f"Error mencocokkan user SSO di Monpay: {e}")
        finally:
            conn.close()

    session.clear()
    matched_user_id = matched_user['id'] if matched_user else payload.get('userId')
    clear_active_dashboard_tab(matched_user_id)
    session['user_id'] = matched_user_id
    session['username'] = matched_user['username'] if matched_user else (payload.get('username') or payload.get('displayName'))
    session['role'] = (matched_user.get('role') if matched_user else None) or 'user'
    session['face_verified'] = True
    session['sso_user'] = payload.get('username') or payload.get('displayName')

    return redirect(get_dashboard_redirect_url())


# --- RUTE SUPERADMIN DASHBOARD & KONTROL SISTEM ---
@app.route('/superadmin')
@superadmin_required
def superadmin_dashboard():
    return redirect(url_for('index'))


@app.route('/superadmin/users/<int:user_id>/unlock', methods=['POST'])
@superadmin_required
def superadmin_unlock_user(user_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({'ok': False, 'message': 'Koneksi database gagal.'}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT username FROM users WHERE id = %s", (user_id,))
    target = cursor.fetchone()
    if not target:
        cursor.close()
        conn.close()
        return jsonify({'ok': False, 'message': 'User tidak ditemukan.'}), 404

    cursor.execute(
        "UPDATE users SET is_locked = 0, failed_login_attempts = 0 WHERE id = %s",
        (user_id,)
    )
    conn.commit()
    cursor.close()
    conn.close()

    log_security_event(
        session.get('username'),
        'UNLOCK_USER',
        f"Membuka blokir dan mereset gagal login akun {target['username']}"
    )
    return jsonify({'ok': True})


@app.route('/superadmin/users/<int:user_id>/lock', methods=['POST'])
@superadmin_required
def superadmin_lock_user(user_id):
    if int(user_id) == int(session.get('user_id', 0)):
        return jsonify({'ok': False, 'message': 'Tidak dapat mengunci akun Superadmin yang sedang aktif.'}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({'ok': False, 'message': 'Koneksi database gagal.'}), 500

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT username, role FROM users WHERE id = %s", (user_id,))
    target = cursor.fetchone()
    if not target:
        cursor.close()
        conn.close()
        return jsonify({'ok': False, 'message': 'User tidak ditemukan.'}), 404

    if target.get('role') == 'superadmin':
        cursor.close()
        conn.close()
        return jsonify({'ok': False, 'message': 'Akun superadmin tidak boleh dikunci.'}), 400

    cursor.execute("UPDATE users SET is_locked = 1 WHERE id = %s", (user_id,))
    conn.commit()
    cursor.close()
    conn.close()

    log_security_event(
        session.get('username'),
        'LOCK_USER',
        f"Menonaktifkan/mengunci akun {target['username']}"
    )
    return jsonify({'ok': True})


@app.route('/superadmin/settings', methods=['POST'])
@superadmin_required
def superadmin_update_settings():
    payload = request.get_json(silent=True) or {}
    maintenance_mode = 1 if int(payload.get('maintenance_mode', 0)) == 1 else 0
    allow_registration = 1 if int(payload.get('allow_registration', 1)) == 1 else 0
    maintenance_message = (payload.get('maintenance_message') or '').strip()

    if not maintenance_message:
        return jsonify({'ok': False, 'message': 'Pesan maintenance tidak boleh kosong.'}), 400

    conn = get_db_connection()
    if not conn:
        return jsonify({'ok': False, 'message': 'Koneksi database gagal.'}), 500

    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO system_settings (id, maintenance_mode, maintenance_message, allow_registration)
        VALUES (1, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            maintenance_mode = VALUES(maintenance_mode),
            maintenance_message = VALUES(maintenance_message),
            allow_registration = VALUES(allow_registration)
        """,
        (maintenance_mode, maintenance_message, allow_registration)
    )
    conn.commit()
    cursor.close()
    conn.close()

    log_security_event(
        session.get('username'),
        'SYSTEM_SETTINGS',
        f"Update maintenance_mode={maintenance_mode}, allow_registration={allow_registration}"
    )
    return jsonify({'ok': True})


@app.route('/api/session/tab-ping', methods=['POST'])
def session_tab_ping():
    if 'user_id' not in session or not session.get('face_verified'):
        return jsonify({'authenticated': False, 'active': False, 'reason': 'unauthenticated'}), 401

    data = request.get_json(silent=True) or {}
    tab_id = (data.get('tab_id') or '').strip()
    if not tab_id:
        return jsonify({'authenticated': True, 'active': False, 'reason': 'missing_tab_id'}), 400

    user_id = int(session['user_id'])
    current_active_tab = get_active_dashboard_tab(user_id)

    if not current_active_tab:
        set_active_dashboard_tab(user_id, tab_id)
        return jsonify({'authenticated': True, 'active': True})

    if current_active_tab != tab_id:
        return jsonify({
            'authenticated': True,
            'active': False,
            'reason': 'taken_over',
            'message': 'Tab Terkunci — Sesi Aktif Berada di Tab Baru'
        })

    return jsonify({'authenticated': True, 'active': True})


@app.route('/api/session/takeover', methods=['POST'])
def session_takeover():
    if 'user_id' not in session or not session.get('face_verified'):
        return jsonify({'authenticated': False, 'active': False}), 401

    data = request.get_json(silent=True) or {}
    tab_id = (data.get('tab_id') or '').strip()
    if not tab_id:
        return jsonify({'active': False, 'message': 'Tab ID tidak valid.'}), 400

    set_active_dashboard_tab(session['user_id'], tab_id)
    log_security_event(
        session.get('username'),
        'SESSION_TAB_TAKEOVER',
        'Mengambil alih sesi dashboard aktif ke tab baru'
    )
    return jsonify({'authenticated': True, 'active': True})


@app.route('/api/session/lock-tab', methods=['POST'])
def session_lock_tab():
    clear_active_dashboard_tab(session.get('user_id'))
    session.clear()
    return jsonify({'status': 'locked'})


@app.route('/logout')
def logout():
    clear_active_dashboard_tab(session.get('user_id'))
    session.clear()
    return redirect(url_for('index'))


@app.route('/api/logout', methods=['POST'])
def api_logout():
    clear_active_dashboard_tab(session.get('user_id'))
    session.clear()
    return jsonify({'status': 'success'})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
