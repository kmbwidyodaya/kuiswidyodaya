# Live Quiz Multiplayer

Aplikasi kuis multiplayer berbasis Django untuk 200 pemain aktif.

## Persiapan lokal

1. Aktifkan virtual environment yang sudah tersedia:
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
2. Salin `.env.example` menjadi `.env`, lalu sesuaikan `SECRET_KEY` dan `DATABASE_URL`.
3. Pasang dependensi:
   ```powershell
   pip install -r requirements.txt
   ```
4. Jalankan migrasi dan isi 10 soal demo:
   ```powershell
   python manage.py migrate
   python manage.py seed_quiz
   python manage.py createsuperuser
   ```
5. Jalankan server untuk komputer ini:
   ```powershell
   python manage.py runserver
   ```

Buka `http://127.0.0.1:8000/`. Kelola jadwal, soal, urutan soal, hadiah, dan peserta di `http://127.0.0.1:8000/admin/`. Total hadiah dan koin yang diterima peserta disimpan sebagai bilangan bulat; pembagian hadiah utama yang menghasilkan pecahan dibulatkan ke bawah. Peserta yang gugur karena salah menjawab mendapat 10 koin untuk tiap soal yang dijawab benar, dan jumlahnya dicatat bersama pada `Prize earned`. Daftar soal sesi tidak menampilkan baris kosong otomatis—klik `Add another Session question` untuk menambah soal. Nomor `Order` terisi otomatis berurutan saat baris ditambahkan. Kolom `Phase` pada sesi berupa dropdown: Lobby (menunggu mulai), Question (menjawab), Reveal (pembahasan), dan Finished (selesai); fase tetap diperbarui otomatis oleh jadwal. Di pengaturan sesi, `Durasi tampil opsi (detik)` menentukan kapan opsi dibuka sebelum waktu menjawab habis (default 5 detik); isi `0` untuk menampilkan opsi sejak awal.

Jika tidak ada sesi yang sedang berlangsung atau dijadwalkan, halaman utama langsung menampilkan informasi bahwa kuis telah berakhir beserta maskot, tanpa meminta nama pemain.

## Main dari perangkat lain di jaringan yang sama

1. Sambungkan komputer server dan perangkat pemain ke Wi-Fi/router yang sama.
2. Jalankan dari PowerShell di folder proyek:
   ```powershell
   .\run_lan.ps1
   ```
   Script memilih alamat IPv4 privat, mengizinkan host tersebut untuk sesi ini, lalu menjalankan Django pada jaringan lokal.
3. Jika Windows Firewall bertanya, izinkan Python pada jaringan **Private**.
4. Buka URL yang ditampilkan script dari ponsel/perangkat lain. Biarkan terminal server tetap berjalan.

Jika PowerShell memblokir script lokal, jalankan:

```powershell
powershell -ExecutionPolicy Bypass -File .\run_lan.ps1
```

Cara LAN ini hanya bisa diakses dari jaringan yang sama dan menggunakan database komputer server. Untuk akses dari jaringan berbeda/internet, deploy ke Vercel dan gunakan PostgreSQL sesuai langkah di bawah.

Untuk PostgreSQL lokal atau Vercel, set:

```text
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE
SECRET_KEY=secret-random-production
DEBUG=False
ALLOWED_HOSTS=localhost,domain-vercel-anda.vercel.app
```

## Deploy Vercel

1. Tambahkan environment variable `DATABASE_URL`, `SECRET_KEY`, `DEBUG=False`, dan `ALLOWED_HOSTS`.
2. Gunakan Neon/Supabase atau PostgreSQL lain dengan connection pooling.
3. Import repository ke Vercel. Vercel mendeteksi Django dari `manage.py`, menjalankan `collectstatic`, dan menyajikan aset statis melalui CDN. Jangan tambahkan catch-all route yang mengarahkan `/static/` ke fungsi Django.
4. Jalankan migrasi dari shell lokal terhadap database produksi atau tambahkan proses migrasi deployment yang tersedia.
5. Aplikasi menyinkronkan fase berdasarkan waktu server; browser hanya menampilkan dan mengirim jawaban. Status dibaca dari cache ringan, sedangkan jawaban dan eliminasi disimpan atomik di database.