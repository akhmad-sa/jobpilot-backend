# JobPilot — Dokumentasi Teknis Proyek

**JobPilot** adalah platform intelijen pencarian kerja modular yang mengotomatiskan penyerapan data lowongan dari kotak masuk email maupun direktori lowongan, mengevaluasi tingkat kecocokan kandidat menggunakan kecerdasan buatan (LLM & *vector embeddings*), menyusun berkas lamaran terkustomisasi dengan kontrol persetujuan pengguna, serta mengelola siklus lamaran secara terstruktur.

---

## 1. Ide Rancangan & Batasan Arsitektur

* **Efisiensi Sumber Daya Server:** Seluruh layanan dirancang agar berjalan stabil pada spesifikasi target server **4 vCPU dan RAM 8 GB (7.76 GiB, Swap 2 GB)** (dapat disimulasikan secara lokal dengan batas RAM 3–4 GB).
* **Isolasi Kontainer & Jaringan Docker:** Sistem dipisahkan menjadi dua direktori rilis (`<BACKEND_ROOT>/` untuk layanan inti dan `<FRONTEND_ROOT>/` untuk frontend) yang berkomunikasi melalui jaringan internal terisolasi (`<INTERNAL_NETWORK>`), jaringan *reverse proxy* (`<WEB_PROXY_NETWORK>`), dan jaringan server email (`<SMTP_NETWORK>`).
* **Arsitektur AI Modular (Tanpa Model Lokal Berat):** Pemrosesan LLM dialihkan melalui API eksternal (gateway LLM yang dapat dikonfigurasi) agar memori RAM kontainer tetap terjaga di bawah batas alokasi.
* **Kesiapan Multi-Tenant:** Skema database menggunakan UUID dan isolasi kolom `tenant_id` sejak hari pertama, dengan *seed data* bawaan `Personal Workspace` (`00000000-0000-0000-0000-000000000001`).

### Alokasi Memori Kontainer

| Kontainer | Layanan | Batas Memori | Reservasi |
| :--- | :--- | :---: | :---: |
| `jobpilot-db` | PostgreSQL 16 + `pgvector` | 1 G | 512 MB |
| `jobpilot-api` | FastAPI Backend (`/api/v1`) | 1 G | 256 MB |
| `jobpilot-worker` | Pemroses Latar Belakang Python | 1 G | 256 MB |
| `jobpilot-n8n` | Mesin Otomasi Alur Kerja | 768 MB | 256 MB |
| `jobpilot-web` | Frontend Next.js (*Standalone Mode*) | 512 MB | 128 MB |

---

## 2. Peta Jalan & Dokumentasi Fase Pengembangan

Pengembangan JobPilot dibagi menjadi lima fase utama ditambah satu tahap transisi (*Post-Phase 2*):

* **Fase 1 :** [Fase 1 — Fondasi Infrastruktur dan Arsitektur Dasar](docs/phase1-infrastructure-architect.md) — Penyediaan lingkungan Docker terisolasi, skema migrasi PostgreSQL + `pgvector`, serta kerangka dasar FastAPI dan Next.js.
* **Fase 2 :** [Fase 2 — Intelijen Email dan Manajemen Sumber Lowongan](docs/phase2-email-intelligence.md) — Integrasi login OAuth2/Email, konektor email & IMAP dengan dukungan label kustom pengguna, adapter direktori lowongan modular, deduplikasi (`dedup_hash`), serta otomasi jadwal alur kerja.
* **Post-Phase 2 :** [Post-Phase 2 — Digest Email Splitter, Lazy URL Enricher & Tier-Aware Matching](docs/post-phase2-digest-enrichment.md) — Pemecahan email *digest* menjadi entri lowongan individual, *enrichment* URL satu kali (*global cache*), dan integrasi *tier-aware LLM matching*.
* **Fase 3 :** [Fase 3 — Engine Evaluasi AI dan Pemrosesan LLM](docs/phase3-ai-evaluation-engine.md) — Ekstraksi CV (PDF/DOCX), pencarian semantik `vector(768)`, serta 3 mekanisme utama LLM (ekstraksi entitas, *matching* berbasis bukti visa, dan generasi dokumen).
* **Fase 4 :** [Fase 4 — Asisten Pengajuan Lamaran dan Otomasi Alur Kerja](docs/phase4-application-assistant.md) — Pembuatan CV & *Cover Letter* terkustomisasi, alur persetujuan manual (`user_approved`), pelacakan status lamaran, dan notifikasi multi-saluran.
* **Fase 5 :** [Fase 5 — Peluncuran Private Beta dan Sistem Multi-Tenant](docs/phase5-multi-tenant-beta.md) — Isolasi penuh lintas penyewa (`tenant_id`), kuota penggunaan bulanan, alur *onboarding* pengguna baru, dan uji coba *pilot beta*.

---

## 3. Inisiasi Teknis Proyek

### A. Prasyarat Lingkungan
* Docker Engine & Docker Compose v2
* *Reverse proxy* yang terhubung ke jaringan eksternal `<WEB_PROXY_NETWORK>`
* Kredensial OAuth2 dari penyedia identitas pilihan dan API Key penyedia LLM

### B. Langkah Inisiasi Awal

1. **Konfigurasi Environment Backend & Frontend:**
   Salin template `.env.example` menjadi `.env` pada masing-masing direktori dan isi kunci rahasia (`SECRET_KEY`, `ENCRYPTION_KEY`, kredensial database, dan API key).
   ```bash
   # Generate kunci Fernet 32-byte untuk enkripsi token di database
   python3 -c "import os, base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
   ```

2. **Jalankan Kontainer Layanan Inti (`<BACKEND_ROOT>/`):**
   ```bash
   cd <BACKEND_ROOT>
   docker compose up -d --build
   ```

3. **Jalankan Kontainer Frontend (`<FRONTEND_ROOT>/`):**
   ```bash
   cd <FRONTEND_ROOT>
   docker compose up -d --build jobpilot-web
   ```

4. **Verifikasi Awal:**
   * **Frontend:** `https://<APP_DOMAIN>`
   * **Backend Swagger Docs:** `https://<API_DOMAIN>/api/v1/docs`
   * **Health Check API:** `GET /api/v1/health` mengembalikan `{"status": "healthy", "database": "connected"}`.