# Fase 5 — Peluncuran Private Beta dan Sistem Multi-Tenant

## Deskripsi Singkat
Fase kelima mempersiapkan transisi JobPilot dari alat bantu personal menjadi platform multi-pengguna yang siap diuji oleh sekelompok pengguna terbatas (*private beta* 5–10 pengguna), mencakup isolasi data antar-penyewa, pembatasan kuota penggunaan, dan evaluasi sistem akhir.

---

## Langkah Teknis

1. **Isolasi Penyewa Ketat (`tenant_id`) & Manajemen Peran:**
   * Mewajibkan pemfilteran `tenant_id` pada seluruh kueri database (`candidate_profiles`, `job_sources`, `job_scores`, `applications`, `generated_documents`, dan `audit_logs`) untuk mencegah kebocoran data lintas pengguna.
   * Mengaktifkan manajemen peran pengguna (`owner`) dan pencatatan aktivitas ke tabel `audit_logs`.

2. **Paket Langganan & Pembatasan Kuota Bulanan:**
   * Mengaktifkan pembedaan paket pada tabel `tenants` (`personal` dan `pilot_beta`).
   * Menerapkan pembatasan kuota eksekusi pemrosesan LLM dan generasi dokumen per penyewa per bulan agar beban komputasi tetap aman di dalam batas VPS 2 vCPU / RAM 4 GB.

3. **Alur *Onboarding* Pengguna Baru:**
   * Membangun halaman panduan penyiapan awal di frontend untuk pengguna baru: unggah CV pertama, pilih negara target dan otorisasi kerja, serta hubungkan akun Gmail/IMAP beserta label pantauannya.

4. **Uji Coba Pilot Beta (5–10 Pengguna) & Evaluasi Akhir:**
   * Memantau stabilitas RAM dan CPU kontainer Docker saat 5–10 pengguna aktif melakukan sinkronisasi email dan evaluasi AI secara bersamaan.
   * Mengkalibrasi bobot penilaian skor kecocokan, akurasi deteksi bukti sponsorship visa, serta menerapkan penguatan keamanan tahap akhir (*rate limiting*, audit log penuh, dan validasi *state* OAuth2) berdasarkan hasil uji coba.
