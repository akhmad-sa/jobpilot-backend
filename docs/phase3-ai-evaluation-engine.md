# Fase 3 — Engine Evaluasi AI dan Pemrosesan LLM

## Deskripsi Singkat
Fase ketiga mengembangkan inti kecerdasan JobPilot untuk mengevaluasi kecocokan antara profil kandidat dengan lowongan yang telah diserap. Sistem memadukan pencarian semantik berbasis vektor (`pgvector`) dengan tiga mekanisme pemrosesan LLM yang dirutekan secara dinamis melalui OpenRouter.

---

## Langkah Teknis

1. **Ekstraktor Resume & Profil Kandidat (`backend/app/` & `workers/`):**
   * Membangun endpoint unggah CV (PDF/DOCX) yang mengekstrak teks mentah menggunakan `pypdf` dan `python-docx` ke tabel `resumes`.
   * Menormalisasi daftar keterampilan kandidat (`normalized_name`) ke tabel `candidate_skills` dan menyimpan preferensi negara tujuan (Jerman, Finlandia, Estonia, Selandia Baru) beserta status otorisasi kerja pada `candidate_profiles`.

2. **Pencarian Semantik Vector (`pgvector`):**
   * Menghasilkan vektor *embeddings* berdimensi `vector(768)` untuk profil kandidat (`profile_embedding`) dan deskripsi lowongan (`job_embedding`).
   * Melakukan penyaringan awal berbasis kemiripan kosinus (*cosine similarity*) sebelum menjalankan evaluasi LLM mendalam.

3. **Routing Provider AI & 3 Mekanisme Pemrosesan LLM (`integrations/gemini/` atau OpenRouter adapter):**
   * Menggunakan klien HTTP asinkron (`httpx`) yang membaca konfigurasi model per tugas dari `.env` (`LLM_MODEL_EXTRACTION`, `LLM_MODEL_MATCHING`, `LLM_MODEL_DOCUMENT`).
   * **Mekanisme 1 — Ekstraksi Data Terstruktur:** Mengubah teks mentah lowongan menjadi JSON terstandar (keterampilan wajib, estimasi gaji, status *remote/onsite*, dan indikator visa).
   * **Mekanisme 2 — Evaluasi & Matching Berbasis Bukti:** Menghitung skor kecocokan (`0–100`), menentukan tingkatan prioritas (`high_priority >= 85`, `good_match 70–84`, `manual_review 50–69`, `low_priority < 50`), serta memverifikasi status sponsorship visa (`VERIFIED`, `UNKNOWN`, `UNAVAILABLE`) secara ketat berdasarkan bukti tekstual di tabel `job_scores`.
   * **Mekanisme 3 — Sintesis Konteks Dokumen:** Menyusun pemetaan narasi pengalaman kandidat yang paling relevan dengan kriteria lowongan sasaran tanpa mengarang fakta baru.
