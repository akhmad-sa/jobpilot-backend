# Fase 2 — Intelijen Email dan Manajemen Sumber Lowongan

## Deskripsi Singkat
Fase kedua membangun mekanisme otentikasi pengguna serta penyerapan otomatis lowongan pekerjaan dari kotak masuk email (OAuth2/IMAP) dan direktori lowongan publik/RSS. Sistem mendukung penyaringan berbasis label/folder kustom, deteksi duplikasi berbasis *hashing*, dan penjadwalan berkala melalui mesin otomasi.

---

## Langkah Teknis

1. **Lapisan Enkripsi Otomatis & Otentikasi Dasar (`backend/app/core/security.py`):**
   * Mengimplementasikan *custom SQLAlchemy TypeDecorator* (`EncryptedJSON`) berbasis kunci simetris **Fernet 32-byte** (`ENCRYPTION_KEY`) untuk mengenkripsi otomatis `access_token`, `refresh_token`, dan kata sandi IMAP sebelum disimpan ke kolom JSONB `job_sources.config`.
   * Menyediakan fungsi *hashing* kata sandi (`bcrypt`) dan pembuatan sesi token JWT (`HS256`).

2. **Konektor Email OAuth2 & IMAP (`integrations/`):**
   * **`integrations/email_oauth/client.py`:** Mengelola alur OAuth2 (*scope* baca-saja), pertukaran kode otorisasi, pembaruan otomatis `refresh_token`, pembacaan daftar label kustom pengguna (`list_user_labels`), serta penarikan email lowongan.
   * **`integrations/imap/client.py`:** Konektor cadangan berbasis `imaplib` + TLS untuk menarik pesan dari server email standar.

3. **Adapter Direktori Lowongan Modular (`integrations/directories/`):**
   * Memisahkan setiap penyedia *job board* ke dalam sub-paket mandiri (`directories/<provider>/adapter.py`) agar perilaku *parsing* terisolasi dan mudah diperluas.
   * Menyediakan kontrak data standar `NormalizedJobItem` (`schema.py`), adapter umum RSS/Atom (`rss_board.py`), dan parser halaman tunggal manual (`url_parser.py`).

4. **Model Database & Endpoint API (`backend/app/models/` & `endpoints/`):**
   * **`auth.py`:** Menyediakan `POST /api/v1/auth/login`, `GET /api/v1/auth/oauth/login`, dan `GET /api/v1/auth/me`.
   * **`integrations.py`:** Menyediakan callback OAuth2, registrasi IMAP, registrasi direktori/RSS (`POST /api/v1/integrations/directories`), manajemen label pantauan, serta uji sinkronisasi.
   * **`ingestion.py`:** Menyediakan `POST /api/v1/ingestion/sync-all`, `POST /api/v1/ingestion/parse-url`, dan `GET /api/v1/ingestion/jobs`.

5. **Penyerapan, Filter Label & Deduplikasi:**
   * Mendukung pemetaan label/folder kustom pengguna yang disimpan di `job_sources.config["watch_labels"]`.
   * Membersihkan tag HTML email dengan `BeautifulSoup` dan menghasilkan `dedup_hash` (SHA-256 dari kombinasi perusahaan, judul posisi, dan cuplikan deskripsi) agar tidak terjadi duplikasi saat disimpan ke `job_listings` dengan status `DISCOVERED`.

6. **Antarmuka Login & Routing Guard Frontend (`<FRONTEND_ROOT>/`):**
   * Membuat halaman `/login` (mendukung OAuth2 dan form email/kata sandi) serta `/auth/callback` untuk menyimpan JWT dan cookie sesi.
   * Menerapkan `middleware.ts` (pengalihan sisi server) dan komponen `AuthGuard.tsx` (verifikasi sesi ke `/api/v1/auth/me`).

7. **Otomasi Alur Kerja (`workflows/email/email_ingestion_sync.json`):**
   * Membuat *workflow* terjadwal setiap 2 jam yang memanggil `POST http://jobpilot-api:8000/api/v1/ingestion/sync-all`.
   * Mengaktifkan pemangkasan log otomatis (`N8N_EXECUTIONS_DATA_PRUNE=true`, `MAX_AGE=72` jam) untuk menjaga kapasitas penyimpanan server.