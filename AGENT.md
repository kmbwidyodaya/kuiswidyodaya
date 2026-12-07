Bangun aplikasi web **Live Quiz Multiplayer** berbasis **Django** yang di-deploy ke **Vercel** dengan database **PostgreSQL** (menggunakan `DATABASE_URL` / connection pooling), dirancang untuk sekitar **200 pemain aktif** dengan arsitektur *serverless* (hindari bergantung pada *background worker* yang terus menyala atau penyimpanan file lokal *ephemeral*).

### 1. Alur Masuk & Identitas Pemain
- Buat halaman masuk/awal di mana peserta menginput **nama pemain** terlebih dahulu, lalu klik **"Main Sekarang"** untuk diarahkan ke halaman utama kuis (*homepage*).
- Simpan nama/identitas pemain secara aman (di backend dan `localStorage` di browser) serta cegah pengiriman ganda saat tombol diklik cepat.
- Jika peserta masuk saat sesi **sudah berjalan** (`LIVE` / melewati jam mulai), otomatis masukkan sebagai **Mode Penonton (`SPECTATOR`)** dengan penanda `joined_late = True`.

### 2. Multi-Sesi & Pengaturan Soal per Sesi
- Buat model relasi agar terdapat **banyak jadwal sesi kuis** (`QuizSession`), bank soal (`Question` dengan opsi A–D, kunci jawaban, dan penjelasan/informasi soal), serta tabel penghubung (`SessionQuestion`) yang memungkinkan satu soal dipakai ulang di banyak sesi namun **daftar soal dan urutan (`order`) diatur bebas per sesi** (termasuk dukungan durasi soal opsional per sesi bila diperlukan).
- Sediakan konfigurasi Django Admin (`TabularInline` untuk `SessionQuestion` di dalam `QuizSession`) agar admin mudah mengelola jadwal sesi dan menyusun soal per sesi.
- Pada *homepage* / *lobby*, tampilkan **sesi kuis terdekat** secara otomatis (prioritaskan sesi `LIVE` jika sedang berlangsung, lalu sesi `SCHEDULED` terdekat berikutnya).

### 3. Siklus Gameplay (10 Detik Jawab + 10 Detik Bahas) & Eliminasi
- Setiap sesi yang berjalan memiliki siklus per soal:
  1. **Fase `QUESTION` (default 10 detik):** Soal dan opsi A–D muncul di layar HP pemain. **Jangan kirim kunci jawaban (`correct_option`)** ke klien di fase ini. Hanya peserta berstatus `ACTIVE` yang boleh mengirim jawaban (`POST`), dengan toleransi latensi kecil (*grace period* server) dan pencegahan *submit* ganda.
  2. **Fase `REVEAL` (default 10 detik):** Waktu menjawab ditutup; peserta `ACTIVE` yang menjawab salah atau tidak menjawab sampai waktu habis langsung berubah menjadi `SPECTATOR` (catat `eliminated_on_question`). API membuka kunci jawaban, penjelasan/informasi soal, dan status pemain. Peserta `SPECTATOR` tetap melihat soal, jawaban benar, dan penjelasan, tetapi tombol jawab terkunci (*"Hanya pemain aktif yang bisa menjawab"*).
- Setelah fase `REVEAL` soal terakhir selesai, sesi berpindah ke **`FINISHED`**.
- **Sinkronisasi waktu:** Seluruh perpindahan fase dan *timer* hitung mundur di klien harus mengacu pada *timestamp* waktu server (`server_time`, `phase_ends_at`, `starts_at`) agar sinkron antar-HP dan tahan *refresh*/pindah *tab*. Gunakan *caching* ringan di *endpoint* pembacaan status agar ~200 pemain tidak membebani database secara berlebihan.

### 4. Pembagian Hadiah Rata & Layar Hasil Akhir (Tanpa Live Chat)
- Hitung `winners_count` = jumlah peserta yang masih berstatus `ACTIVE` saat sesi selesai.
- Jika `winners_count > 0`, bagi `total_prize` secara rata ke seluruh pemenang (pembulatan ke bawah ke bilangan bulat/`Decimal` agar tidak melebihi total hadiah).
- Jika `winners_count == 0`, hadiah ditulis **`0`** (`prize_earned = 0` untuk semua peserta).
- **Tanpa fitur live chat / komentar.**
- Sediakan dua tampilan hasil akhir:
  - **Layar Pemenang:** Ucapan selamat menang, nominal hadiah yang diperoleh (`prize_earned`), informasi total hadiah sesi, jumlah pemenang vs total pemain, serta info jadwal sesi berikutnya.
  - **Layar Non-Pemenang / Gugur / Penonton:** Informasi pembagian hadiah sesi (atau `0` jika `winners_count == 0`), status sejauh mana pemain bertahan (misalnya *"Kamu bertahan sampai soal X"* atau mode penonton jika terlambat), serta info jadwal sesi berikutnya.

### 5. Audio (Background Music & Efek Suara)
- Tambahkan **Background Music (BGM)** yang diputar *loop* (dengan *preload* yang ringan dan tombol *mute/unmute* agar aman di browser mobile dan tidak memicu *lag*).
- Tambahkan **efek suara (SFX) benar dan salah khusus untuk pemain aktif** saja (diputar sekali per soal saat masuk fase evaluasi/hasil soal tersebut, tidak diputar untuk mode penonton, dan menghormati status *mute*).

### Instruksi Kerja untuk Agent
1. Periksa struktur folder dan file yang sudah ada di *repository* saat ini terlebih dahulu.
2. Jelaskan langkah setup awal di lokal (`.env`, dependensi, migrasi, dan cara menjalankan server) yang sesuai dengan kondisi *repository* saat ini.
3. Kerjakan implementasi bertahap dan rapi: `models.py` & `admin.py` $\rightarrow$ *service* sinkronisasi fase, eliminasi, & pembagian hadiah $\rightarrow$ *views/urls* $\rightarrow$ *templates* & *static JS/audio* $\rightarrow$ konfigurasi *deployment* Vercel + PostgreSQL.
![Contoh UI untuk soal-soalnya](gambar1.png)
![Contoh UI untuk homepage dimana pemain menunggu kuis dimulai](gambar2.png)
![Contoh UI untuk pemain terlambat atau pemain yang salah menjawab saat bermain kuis (pemain nonaktif)](gambar3.png)
![Contoh Ui untuk pemain yang kalah di sesi dan menunggu sampai akhir](gambar4.png)
![Contoh UI untuk pemain yang menang di sesi kuis](gambar5.png)