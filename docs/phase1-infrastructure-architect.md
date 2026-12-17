# Fase 1 — Fondasi Infrastruktur dan Arsitektur Dasar

## Deskripsi Singkat
Fase pertama berfokus pada pembentukan fondasi infrastruktur yang terisolasi, hemat memori, dan siap untuk arsitektur multi-tenant. Seluruh layanan inti dijalankan di dalam kontainer Docker dengan pembatasan memori ketat dan dirutekan melalui *reverse proxy*.

---

## Langkah Teknis

1. **Pemisahan Struktur Direktori & Jaringan Docker:**
   * Menyiapkan direktori `<BACKEND_ROOT>/` (backend, worker, database, workflows, integrations) dan `<FRONTEND_ROOT>/` (frontend Next.js).
   * Menghubungkan kontainer ke tiga jaringan Docker: `<WEB_PROXY_NETWORK>` (eksternal *reverse proxy*), `<INTERNAL_NETWORK>` (komunikasi privat DB, API, Worker, mesin otomasi), dan `<SMTP_NETWORK>` (layanan SMTP internal).

2. **Inisialisasi PostgreSQL 16 + `pgvector` (`database/migrations/001_init.sql`):**
   * Mengaktifkan ekstensi `uuid-ossp` dan `vector`.
   * Membuat seluruh tabel inti (`tenants`, `users`, `candidate_profiles`, `resumes`, `candidate_skills`, `job_sources`, `job_listings`, `job_scores`, `applications`, `generated_documents`, `audit_logs`).
   * Menyuntikkan data awal entitas `Personal Workspace` dengan UUID `00000000-0000-0000-0000-000000000001`.

3. **Konfigurasi Backend FastAPI & Worker (`backend/app/`):**
   * Mengonfigurasi `config.py` menggunakan Pydantic `BaseSettings` dan `database.py` menggunakan mesin asinkron SQLAlchemy (`asyncpg`) dengan *connection pool* terukur (`pool_size=5`).
   * Menyediakan endpoint diagnostik `GET /api/v1/health` dan dokumentasi OpenAPI `/api/v1/docs`.

4. **Inisialisasi Frontend Next.js (`next.config.mjs`):**
   * Mengaktifkan `output: "standalone"` untuk menekan konsumsi memori saat *runtime* di kisaran 80–120 MB (di bawah batas 350 MB).
   * Mengonfigurasi domain aplikasi `<APP_DOMAIN>` dan domain API `<API_DOMAIN>` pada konfigurasi *reverse proxy*.