# Fase 4 — Asisten Pengajuan Lamaran dan Otomasi Alur Kerja

## Deskripsi Singkat
Fase keempat mengubah hasil evaluasi skor kecocokan menjadi draf dokumen lamaran siap pakai (CV terkustomisasi dan *Cover Letter*), lengkap dengan gerbang persetujuan manual kandidat, pelacakan tahapan lamaran, serta notifikasi multi-saluran.

---

## Langkah Teknis

1. **Generasi CV Terkustomisasi & Cover Letter (`workers/`):**
   * Memicu **Mekanisme 3 LLM** secara otomatis pada `jobpilot-worker` untuk lowongan berkategori `high_priority` (`>= 85`).
   * Menyusun ulang urutan poin pengalaman pada CV dan menghasilkan *Cover Letter* yang disesuaikan dengan standar negara tujuan.

2. **Manajemen Penyimpanan Berkas (`storage/generated_documents/`):**
   * Menyimpan berkas hasil generasi dalam format Markdown/DOCX/PDF ke direktori penyimpanan terisolasi.
   * Mencatat versi dokumen, tipe berkas (`tailored_cv`, `cover_letter`), dan model AI yang digunakan pada tabel `generated_documents`.

3. **Alur Persetujuan Kandidat (*Human-in-the-Loop*):**
   * Menyediakan antarmuka peninjauan draf dokumen dan rincian skor di Dashboard Next.js.
   * Mewajibkan konfirmasi eksplisit pengguna sebelum lamaran diajukan dengan memperbarui kolom `user_approved = TRUE` dan stempel waktu `approved_at` pada tabel `applications`.

4. **Application Tracker & Notifikasi Multi-Saluran (`integrations/smtp/` & `workflows/notifications/`):**
   * Mengelola perpindahan status lamaran secara berurutan: `DISCOVERED` $\rightarrow$ `APPROVED` $\rightarrow$ `APPLIED` $\rightarrow$ `INTERVIEW`.
   * Mengirimkan peringatan instan saat lowongan prioritas tinggi ditemukan melalui server SMTP internal (`<SMTP_NETWORK>`) dan webhook bot pesan instan via mesin otomasi.