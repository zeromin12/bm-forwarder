# BM Forwarder

1. Supabase: jalankan `schema.sql` di SQL Editor.
2. Ambil API ID dan API Hash di https://my.telegram.org
3. Deploy: ekstrak zip, lalu di folder `bm-forwarder` jalankan `npx vercel --prod`
   (atau unggah isinya ke GitHub, lalu Import di Vercel).
4. Vercel > Settings > Environment Variables: isi semua variabel di `.env.example`, lalu Redeploy.
   SESSION_KEY: `python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`
5. Di cron-job.org buat tugas tiap 1 menit ke
   `https://NAMA-PROYEK.vercel.app/api/cron?key=CRON_SECRET_ANDA`
6. Segera daftarkan email Anda sendiri: pendaftaran langsung aktif tanpa verifikasi email.

Catatan: pesan terkirim dengan jeda sampai sekitar 1 menit. Tidak ada kuota di aplikasi,
tetapi batas Telegram tetap berlaku. Chat terproteksi tidak bisa diteruskan.
