# Fase 2 — Intelijen Email dan Manajemen Sumber Lowongan

## Deskripsi Singkat
Fase kedua membangun sistem autentikasi pengguna serta penyerapan lowongan pekerjaan dengan pendekatan **privasi-utama (*Job Board-First, Inbox Opt-In*)**. Pengguna dapat langsung menyerap lowongan dari direktori pekerjaan publik (*job board API*, RSS/Atom, dan tautan URL tunggal) tanpa memberikan akses email, atau mengaktifkan sinkronisasi kotak masuk Gmail/IMAP secara opsional melalui alur persetujuan eksplisit (*two-stage consent audit*) dengan isolasi data ketat per penyewa (`tenant_id`).

---

## Langkah Teknis

1. **Lapisan Enkripsi, Autentikasi & Isolasi Workspace (`backend/app/core/security.py` & `api/deps.py`):**
   * Mengimplementasikan *custom SQLAlchemy TypeDecorator* (`EncryptedJSON`) berbasis kunci simetris **Fernet 32-byte** (`ENCRYPTION_KEY`) untuk mengenkripsi otomatis `access_token`, `refresh_token`, dan kata sandi IMAP sebelum disimpan ke kolom JSONB `job_sources.config`.
   * Menyediakan *hashing* kata sandi (`bcrypt`), pembuatan sesi JWT (`HS256`), serta *dependency* `get_current_user`.
   * Setiap pengguna baru yang mendaftar melalui Google OAuth2 otomatis dibuatkan entitas `Tenant` terpisah agar data pribadi dan kotak masuknya tidak bercampur dengan pengguna lain.

2. **Konektor Job Directory Modular & Direct URL Parser (`integrations/directories/`):**
   * **`schema.py`:** Menyeragamkan keluaran seluruh sumber ke dalam kontrak data `NormalizedJobItem`.
   * **Sub-paket Adapter per Platform (mis. `arbeitnow/adapter.py`):** Mengisolasi logika *parsing* API tiap platform direktori (seperti **Arbeitnow** untuk pasar Jerman & Eropa) agar mudah diperluas tanpa memengaruhi adapter lain.
   * **`rss_board.py`:** Membaca *feed* RSS/Atom ringan menggunakan `httpx` dan `xml.etree.ElementTree` (mendukung preset *Work in Finland*, *We Work Remotely*, maupun URL RSS kustom).
   * **`url_parser.py`:** Mengekstrak metadata terstruktur (*Schema.org JSON-LD `JobPosting`*, *OpenGraph*, dan teks bersih) saat pengguna menempelkan satu tautan lowongan secara manual.

3. **Konektor Gmail OAuth2 Bertingkat & IMAP (`integrations/gmail/` & `integrations/imap/`):**
   * **OAuth2 Bertingkat (`integrations/gmail/auth.py`):** Memisahkan izin login dasar (`openid`, `userinfo.email`, `userinfo.profile`) dari izin baca email (`gmail.readonly`) yang hanya diminta ketika pengguna melakukan *opt-in* menghubungkan kotak masuk.
   * **Pembacaan Label & Pesan (`integrations/gmail/client.py`):** Mendukung pembaruan otomatis `refresh_token`, pembacaan daftar label kustom pengguna (`list_user_labels`), serta penyaringan email berbasis label pantauan.
   * **Konektor IMAP (`integrations/imap/client.py`):** Jalur integrasi cadangan berbasis `imaplib` + TLS untuk penyedia email non-Gmail.

4. **Alur Persetujuan Dua Tahap & Audit Log (`consent.py`, `gmail.py`, `imap.py`):**
   * **Tahap 1 — Permintaan Persetujuan (`POST /api/v1/integrations/inbox-consent`):** Mencatat `INBOX_SYNC_CONSENT_REQUESTED` ke tabel `audit_logs` saat pengguna mencentang poin privasi pada modal konfirmasi, lalu menyematkan `audit_id` ke parameter `state` OAuth2 (`connect:<tenant_id>:<user_id>:<audit_id>:<nonce>`).
   * **Tahap 2 — Verifikasi & Aktivasi (`GET /integrations/gmail/callback` & `POST /integrations/imap`):** Mencatat `INBOX_SYNC_CONSENT_GRANTED` ke `audit_logs` (tertaut ke `entity_id` sumber) **hanya setelah** verifikasi OAuth2 Google atau uji koneksi server IMAP berhasil.

5. **Manajemen Sumber, Katalog Bersama & Deduplikasi (`integrations/` & `ingestion/`):**
   * **Model Hibrida Visibilitas (`sources.py`, `directories.py`, `jobs.py`):** Sumber publik (`directory`, `rss`, dan impor URL manual) disimpan pada katalog bersama (`SHARED_CATALOG_TENANT_ID`) agar efisien dan terbuka bagi seluruh pengguna, sedangkan sumber kotak masuk (`gmail` & `imap`), aturan label (`rules.py`), serta hasil *parsing* email diisolasi ketat hanya untuk `tenant_id` pemilik yang telah memiliki status `INBOX_SYNC_CONSENT_GRANTED`.
   * **Deduplikasi Lintas Kanal (`sync.py` & `parse_url.py`):** Membersihkan tag HTML menggunakan `BeautifulSoup` dan menghitung `dedup_hash` (SHA-256 dari kombinasi perusahaan, judul posisi, dan cuplikan deskripsi) sebelum menyimpan lowongan ke `job_listings` dengan status `DISCOVERED`.

6. **Antarmuka Autentikasi, Consent Modal & Discovery Feed (`/opt/website/jobpilot/`):**
   * **Proteksi Rute Dua Lapis:** Halaman `/login` dan `/auth/callback` terintegrasi dengan `middleware.ts` (sisi server) dan `AuthGuard.tsx` (sisi klien).
   * **Manajemen Sumber & Persetujuan (`IntegrationStatus.tsx`):** Menyediakan modal persetujuan privasi (*opt-in*) sebelum otorisasi Gmail/IMAP, indikator dinamis **`Inbox Terhubung`** yang aktif hanya jika sumber inbox terverifikasi, pendaftaran preset *job directory*, serta pengaturan filter label/kata kunci.
   * **Feed Lowongan (`DiscoveredJobs.tsx`):** Menyediakan impor tautan lowongan instan, filter berdasarkan sumber dan tipe kerja (`remote`, `hybrid`, `onsite`), pengurutan relevansi kata kunci, serta *infinite scroll*.

7. **Otomasi Alur Kerja n8n (`workflows/email/email_ingestion_sync.json`):**
   * Menjalankan penjadwalan berkala yang memanggil `POST http://jobpilot-api:8000/api/v1/ingestion/sync-all` untuk menyinkronkan katalog direktori publik serta kotak masuk milik penyewa yang telah memberikan `INBOX_SYNC_CONSENT_GRANTED`.
   * Mengaktifkan pemangkasan log otomatis (`N8N_EXECUTIONS_DATA_PRUNE=true`, `MAX_AGE=72` jam) untuk menjaga kapasitas penyimpanan VPS.