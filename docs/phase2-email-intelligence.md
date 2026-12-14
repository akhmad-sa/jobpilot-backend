# Fase 2 — Intelijen Email dan Manajemen Sumber Lowongan

## Deskripsi Singkat
Fase kedua membangun mekanisme otentikasi pengguna serta penyerapan otomatis lowongan pekerjaan dari kotak masuk Gmail dan server email IMAP. Sistem mendukung penyaringan berbasis label/folder kustom milik pengguna, deteksi duplikasi berbasis *hashing*, dan penjadwalan berkala melalui n8n.

---

## Pembagian Peran Struktur Resmi Proyek

Untuk mencegah duplikasi direktori dan menjaga batas tanggung jawab yang konsisten hingga Fase 5, struktur proyek diatur sebagai berikut:

* **`/opt/jobpilot/integrations/` (Adapter Layanan Eksternal):** Pusat seluruh kode klien eksternal (`gmail/`, `imap/`, `gemini/`, `smtp/`) yang dipakai bersama (*shared*) oleh layanan `jobpilot-api` dan `jobpilot-worker` tanpa menyentuh model database secara langsung[cite: 3, 10].
* **`/opt/jobpilot/backend/app/api/v1/` (HTTP Routers Modular):** Berisi endpoint REST API yang dipecah per domain (`auth/`, `integrations/`, `ingestion/`, `health.py`) dan diagregasi pada `router.py`.
* **`/opt/jobpilot/backend/app/services/` (Business Logic & DB Orchestration):** Tempat orkestrasi logika bisnis internal seperti pembersihan HTML, filter label/keyword, perhitungan `dedup_hash`, dan pemrosesan evaluasi AI[cite: 3].

---

## Langkah Teknis

1. **Lapisan Enkripsi Otomatis & Otentikasi Dasar (`backend/app/core/security.py`):**
   * Mengimplementasikan *custom SQLAlchemy TypeDecorator* (`EncryptedJSON`) berbasis kunci simetris **Fernet 32-byte** (`ENCRYPTION_KEY`) untuk mengenkripsi otomatis `access_token`, `refresh_token`, dan kata sandi IMAP sebelum disimpan ke kolom JSONB `job_sources.config`.
   * Menyediakan fungsi *hashing* kata sandi (`bcrypt`) dan pembuatan sesi token JWT (`HS256`).

2. **Konektor Gmail OAuth2 & IMAP (`integrations/`):**
   * **`integrations/gmail/client.py`:** Mengelola alur Google OAuth2 (`openid`, `email`, `profile`, `gmail.readonly`), pertukaran kode otorisasi, pembaruan otomatis `refresh_token`, pembacaan daftar label kustom pengguna (`list_user_labels`), serta penarikan email lowongan.
   * **`integrations/imap/client.py`:** Konektor cadangan berbasis `imaplib` + TLS untuk menarik pesan dari akun email non-Gmail.

3. **Model Database & Endpoint API (`backend/app/models/` & `endpoints/`):**
   * Membuat model ORM untuk `Tenant`, `User`, `JobSource`, dan `JobListing`.
   * **`auth.py`:** Menyediakan `POST /api/v1/auth/login`, `GET /api/v1/auth/google/login`, dan `GET /api/v1/auth/me`.
   * **`integrations.py`:** Menyediakan callback OAuth2 (`/integrations/gmail/callback`), registrasi IMAP (`/integrations/imap`), manajemen label pantauan (`/integrations/sources/{id}/available-labels` & `/labels`), serta uji sinkronisasi (`/test-sync`).

4. **Penyerapan, Filter Label & Deduplikasi (`endpoints/ingestion.py`):**
   * Mendukung pemetaan label/folder kustom pengguna (misalnya: `Overseas Job`, `AI remote job`, `Job Indonesia`) yang disimpan di `job_sources.config["watch_labels"]`.
   * Membersihkan tag HTML email dengan `BeautifulSoup` dan menghasilkan `dedup_hash` (SHA-256 dari kombinasi perusahaan, judul posisi, dan cuplikan deskripsi) agar tidak terjadi duplikasi saat disimpan ke `job_listings` dengan status `DISCOVERED`.

5. **Antarmuka Login & Routing Guard Frontend (`/opt/website/jobpilot/`):**
   * Membuat halaman `/login` (mendukung *Continue with Google* dan form email/kata sandi) serta `/auth/callback` untuk menyimpan JWT ke `localStorage` dan cookie `jobpilot_session`.
   * Menerapkan `middleware.ts` (pengalihan sisi server jika belum login) dan komponen `AuthGuard.tsx` (verifikasi sesi ke `/api/v1/auth/me`) untuk melindungi rute Dashboard.

6. **Otomasi Alur Kerja n8n (`workflows/email/email_ingestion_sync.json`):**
   * Membuat *workflow* terjadwal setiap 2 jam yang memanggil `POST http://jobpilot-api:8000/api/v1/ingestion/sync-all`.
   * Mengaktifkan pemangkasan log otomatis (`N8N_EXECUTIONS_DATA_PRUNE=true`, `MAX_AGE=72` jam) untuk menjaga kapasitas penyimpanan VPS.
