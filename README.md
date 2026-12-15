# JobPilot — Dokumentasi Teknis Proyek

**JobPilot** adalah platform intelijen pencarian kerja personal yang mengotomatiskan penyerapan data lowongan dari kotak masuk email, mengevaluasi tingkat kecocokan kandidat menggunakan kecerdasan buatan (LLM & *vector embeddings*), menyusun berkas lamaran terkustomisasi dengan kontrol persetujuan pengguna, serta mengelola siklus lamaran secara terstruktur.

---

## 1. Ide Rancangan & Batasan Arsitektur

* **Efisiensi Sumber Daya VPS:** Seluruh layanan dirancang agar berjalan stabil pada spesifikasi target VPS **2 vCPU dan RAM 4 GB** (disimulasikan secara lokal di Windows 11 WSL2 dengan batas RAM 3 GB).
* **Isolasi Kontainer & Jaringan Docker:** Sistem dipisahkan menjadi dua direktori rilis (`/opt/jobpilot/` untuk layanan inti dan `/opt/website/jobpilot/` untuk frontend) yang berkomunikasi melalui jaringan internal terisolasi (`jobpilot_internal`), jaringan reverse proxy (`docker_web_network`), dan jaringan server email (`klopi-mail`).
* **Arsitektur AI Modular (Tanpa Model Lokal Berat):** Pemrosesan LLM dialihkan melalui API eksternal (**OpenRouter** dengan *fallback* **Gemini API**) agar memori RAM kontainer tetap terjaga di bawah batas alokasi.
* **Kesiapan Multi-Tenant:** Skema database menggunakan UUID dan isolasi kolom `tenant_id` sejak hari pertama, dengan *seed data* bawaan `Personal Workspace` (`00000000-0000-0000-0000-000000000001`).

### Alokasi Memori Kontainer

| Kontainer | Layanan | Batas Memori | Reservasi |
| :--- | :--- | :---: | :---: |
| `jobpilot-db` | PostgreSQL 16 + `pgvector` | 512 MB | 256 MB |
| `jobpilot-api` | FastAPI Backend (`/api/v1`) | 512 MB | 256 MB |
| `jobpilot-worker` | Pemroses Latar Belakang Python | 512 MB | 256 MB |
| `jobpilot-n8n` | Mesin Otomasi Alur Kerja | 512 MB | 256 MB |
| `jobpilot-web` | Frontend Next.js (*Standalone Mode*) | 350 MB | 192 MB |

---

## 2. Peta Jalan & Dokumentasi Fase Pengembangan

Pengembangan JobPilot dibagi menjadi lima fase sistematis:

* **Fase 1 :** [Fase 1 — Fondasi Infrastruktur dan Arsitektur Dasar](docs/phase1-infrastructure-architect.md) — Penyediaan lingkungan Docker terisolasi, skema migrasi PostgreSQL + `pgvector`, serta kerangka dasar FastAPI dan Next.js.
* **Fase 2 :** [Fase 2 — Intelijen Email dan Manajemen Sumber Lowongan](docs/phase2-email-intelligence.md) — Arsitektur *Job Board-First & Inbox Opt-In*, konektor direktori modular (`Arbeitnow`, RSS, *Single URL Parser*), login Google OAuth2 bertingkat, konektor Gmail & IMAP terisolasi per `tenant_id` dengan *two-stage consent audit*, deduplikasi (`dedup_hash`), serta otomasi jadwal n8n.
* **Fase 3 :** [Fase 3 — Engine Evaluasi AI dan Pemrosesan LLM](docs/phase3-ai-evaluation-engine.md) — Ekstraksi CV (PDF/DOCX), pencarian semantik `vector(768)`, serta 3 mekanisme utama LLM (ekstraksi entitas, *matching* berbasis bukti visa, dan generasi dokumen).
* **Fase 4 :** [Fase 4 — Asisten Pengajuan Lamaran dan Otomasi Alur Kerja](docs/phase4-application-assistant.md) — Pembuatan CV & *Cover Letter* terkustomisasi, alur persetujuan manual (`user_approved`), pelacakan status lamaran, dan notifikasi SMTP/Telegram.
* **Fase 5 :** [Fase 5 — Peluncuran Private Beta dan Sistem Multi-Tenant](docs/phase5-multi-tenant-beta.md) — Isolasi penuh lintas penyewa (`tenant_id`), kuota penggunaan bulanan, alur *onboarding* pengguna baru, dan uji coba *pilot beta* 5–10 pengguna.

---

## 3. Inisiasi Teknis Proyek

### A. Prasyarat Lingkungan
* Docker Engine & Docker Compose v2
* Reverse proxy **Caddy** yang terhubung ke jaringan eksternal `docker_web_network`
* Kredensial Google Cloud Console (OAuth2 Client ID & Secret) dan API Key OpenRouter

### B. Langkah Inisiasi Awal

1. **Konfigurasi Environment Backend & Frontend:**
   Salin template `.env.example` menjadi `.env` pada masing-masing direktori dan isi kunci rahasia (`SECRET_KEY`, `ENCRYPTION_KEY`, kredensial database, dan API key).
   ```bash
   # Generate kunci Fernet 32-byte untuk enkripsi token di database
   python3 -c "import os, base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
   ```

2. **Jalankan Kontainer Layanan Inti (`/opt/jobpilot/`):**
   ```bash
   cd /opt/jobpilot
   docker compose up -d --build
   ```

3. **Jalankan Kontainer Frontend (`/opt/website/jobpilot/`):**
   ```bash
   cd /opt/website/jobpilot
   docker compose up -d --build jobpilot-web
   ```

4. **Verifikasi Awal:**
   * **Frontend:** `https://jobpilot.nys.localhost`
   * **Backend Swagger Docs:** `https://api.jobpilot.nys.localhost/api/v1/docs`
   * **Health Check API:** `GET /api/v1/health` mengembalikan `{"status": "healthy", "database": "connected"}`.
