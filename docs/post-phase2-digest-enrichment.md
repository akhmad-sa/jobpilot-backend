# Post-Phase 2 (Pra-Fase 3) — Digest Email Splitter, Lazy URL Enricher & Tier-Aware Matching

## Ringkasan & Temuan Teknis

Berdasarkan hasil analisis sampel email *job alert* generik, terdapat beberapa pola penting yang mendasari desain pipeline ini:

* **Volume bervariasi:** Satu email *job alert* dapat berisi 1, 5, hingga 20+ lowongan (termasuk bagian rekomendasi tambahan di bawah daftar utama).

* **Prioritas `text/plain` vs `text/html`:** Pada `text/html`, tautan umumnya dibungkus *redirect tracking* dari layanan pengiriman email (contoh: `email.<tracking-domain>/redirect/...`), sedangkan pada `text/plain` tautan sering kali langsung berupa URL tujuan (contoh: `https://jobs.example.com/job/<job_id>?<tracking_params>`).

* **Pemisahan beban (*Global Cache* vs *Per-User*):** Proses pengambilan detail lowongan (*enrichment*) cukup dilakukan **satu kali per lowongan unik**, sedangkan analisis kecocokan CV (*matching*) dijalankan **per pengguna** di `n8n` mengikuti paket langganan (*freemium* & pilihan model LLM per *tier*).

## Peta Tahapan Implementasi

| Tahap | Fokus Utama | Komponen | Target Verifikasi |
| :--- | :--- | :--- | :--- |
| **1** | Split digest email → N entri `PENDING` | `jobpilot-worker` (parser) | Test file `.eml` sampel → seluruh entri job terpisah bersih |
| **2** | Scrape detail lengkap sekali per job unik | `jobpilot-worker` + `httpx`/`BS4` | Batch 5 URL → field JSON lengkap & stabil |
| **3** | Matching CV sesuai tier LLM | `n8n` + FastAPI endpoints | Simulasi 2 tier user → skor tersimpan di `job_scores` |
| **4** | Retry, prioritas tier & monitoring | `worker` + `n8n` | Uji beban batch & cek rasio sukses/token |

## Tahap 1 — Digest Email Splitter & URL Normalizer (`jobpilot-worker`)

**Tujuan:** Memecah 1 email menjadi N baris `job_listings` yang bersih tanpa melakukan HTTP scraping terlebih dahulu.

/opt/jobpilot/backend/app/services/ingestion/digest/
├── __init__.py          # DigestSplitterService (router & registry provider)
├── base.py              # Kontrak BaseDigestProvider + helper URL canonicalizer
├── generic.py           # Fallback DOM card grouping untuk provider umum
└── providers/
    ├── __init__.py
    └── linkedin.py      # Parser khusus HTML email LinkedIn Job Alerts

### Langkah Teknis

1. **Prioritaskan `text/plain`:** Gunakan bagian `text/plain` jika tersedia, dan *fallback* ke `text/html` hanya untuk penyedia email yang tidak menyediakannya.

2. **Filter *noise*:** Buang blok non-lowongan seperti banner promosi, *footer*, tautan aplikasi, tombol *View all matching jobs*, dan tautan *unsubscribe*.

3. **Kanonisasi URL:** Hapus parameter *query tracking* (seperti `utm_*`, `searchId`, `tracking`, dll.) agar URL menjadi kanonik (contoh: `https://jobs.example.com/job/<job_id>`).

4. **Simpan *snippet* awal:** Masukkan `title`, `company`, `location`, `salary_raw` (jika ada di email), `external_id`, dan `source_url` ke tabel `job_listings` dengan status awal `DISCOVERED` serta penanda `enrichment_status = 'PENDING'` (kolom baru atau di dalam `normalized_data` JSONB).

5. **Pola *adapter* per domain:** Pisahkan parser di dalam `parsers/` berdasarkan domain pengirim (contoh: `provider_a_parser.py` untuk `alerts.example.com`), sehingga mudah menambah penyedia lowongan lain tanpa mengubah inti worker.

### Cara Verifikasi

* Jalankan *dry-run* pada file `.eml` sampel yang telah disanitasi.

* Pastikan jumlah entri hasil *split* sesuai dengan jumlah lowongan pada email dengan URL kanonik bersih, tanpa tautan sampah.

* Pastikan deduplikasi (`dedup_hash`) bekerja saat email yang sama diproses ulang.

## Tahap 2 — Lazy URL Enricher & Penyimpanan Terstruktur (Global Cache)

**Tujuan:** Mengambil informasi lengkap lowongan (*job overview*, *description*, *location*, *work type*: `onsite` / `remote` / `hybrid`, *salary*, dan *benefits*) **satu kali saja per lowongan unik**.

### Langkah Teknis

1. **Gunakan ulang `SingleJobUrlParser`:** Manfaatkan `httpx` + `BeautifulSoup` + ekstraksi Schema.org JSON-LD (`JobPosting`).

2. **Rate limiting & batching ringan:** Di `jobpilot-worker` (batas RAM 512 MB), ambil maksimal **5–10 URL `PENDING` per siklus** dengan jeda **1–2 detik** per *request* agar aman dari blokir anti-bot dan lonjakan memori.

3. **Struktur penyimpanan di `job_listings`:**

   * `raw_description`: Teks bersih lengkap halaman lowongan untuk konteks analisis LLM.

   * `normalized_data` (JSONB):

     ```json
     {
       "overview": "...",
       "work_type": "onsite | remote | hybrid",
       "salary": "...",
       "benefits": ["..."],
       "enrichment_status": "ENRICHED"
     }
     ```

   * Status *enrichment*: `ENRICHED` (berhasil), `FAILED` (timeout/error sementara), atau `EXPIRED` (404/lowongan ditutup).

4. **Shared Enrichment:** Jika banyak pengguna menerima lowongan dengan `dedup_hash` / `external_id` kanonik yang sama, *enrichment* hanya dieksekusi sekali dan hasilnya dipakai bersama.

### Cara Verifikasi

* Uji *batch* kecil (3–5 URL dari hasil Tahap 1).

* Evaluasi tingkat keberhasilan *scraping*, kelengkapan field (`work_type`, `salary`, `benefits`), waktu rata-rata per URL, dan penggunaan RAM kontainer.

## Tahap 3 — Integrasi `n8n` untuk Resume Matching (Tier-Aware LLM)

**Tujuan:** Menghubungkan data lowongan yang sudah `ENRICHED` ke *workflow* `n8n` tanpa membebani `jobpilot-worker` dengan logika *billing/tier*.

### Langkah Teknis

1. **Endpoint internal FastAPI untuk `n8n`:**

   * `GET /api/v1/jobs/ready-for-match`: Mengambil lowongan `ENRICHED` yang belum memiliki skor untuk `user_id` tertentu, sekaligus menyertakan `plan`/`tier` user dan profil/CV.

   * `POST /api/v1/jobs/{job_id}/score`: Menerima hasil JSON evaluasi kecocokan dari `n8n` untuk disimpan ke tabel `job_scores`.

2. **Dynamic LLM Routing di `n8n`:** Gunakan node *Switch* berdasarkan `tier` pengguna (misalnya Free vs Pro) untuk menentukan model LLM (via penyedia API LLM pilihan) dan membatasi kuota eksekusi bulanan.

3. **Manajemen penyimpanan `n8n`:** Pastikan `N8N_EXECUTIONS_DATA_PRUNE=true` (maksimal 72 jam) tetap aktif karena *payload* deskripsi lengkap berukuran besar.

### Cara Verifikasi

* Jalankan simulasi untuk 1 akun *Free* dan 1 akun *Pro* terhadap 3 lowongan hasil Tahap 2.

* Bandingkan latensi, pemakaian token/biaya per *tier*, dan validitas JSON yang masuk ke `job_scores`.

## Tahap 4 — Observability, Retry & Skala Lanjut

**Tujuan:** Menjaga *pipeline* tetap tahan banting saat volume email dan pengguna bertambah.

### Langkah Teknis

1. **Retry & backoff:** Lowongan berstatus `FAILED` dicoba ulang maksimal 3 kali dengan jeda bertahap sebelum ditandai gagal permanen.

2. **Prioritas antrean berbasis *tier*:** Saat antrean `PENDING` padat, prioritaskan *enrichment* untuk URL yang terhubung dengan pengguna berbayar.

3. **Metrik ringkas:** Catat jumlah email yang di-split, rasio `ENRICHED` vs `FAILED`, dan rata-rata token per analisis ke log atau tabel audit.