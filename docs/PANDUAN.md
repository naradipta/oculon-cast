# Panduan Oculon Cast

Oculon Cast mengubah **rekaman layar** sebuah website menjadi **test Playwright**. Kamu
merekam, AI membaca apa yang terjadi di video, kamu memeriksa hasilnya, lalu test-nya jadi.

```
rekaman ──► Gate A: nama widget ──► Gate B: langkah ──► Gate C: yang harus benar ──► test
              kamu memeriksa         kamu memeriksa       kamu menulis
```

**Gate** adalah titik berhenti. Di situ program menunggu kamu.

1. [Pasang](#1-pasang)
2. [Coba dengan rekaman contoh](#2-coba-dengan-rekaman-contoh)
3. [Pakai rekamanmu sendiri](#3-pakai-rekamanmu-sendiri)
4. [Memperbaiki test](#4-memperbaiki-test)
5. [Daftar perintah](#5-daftar-perintah)
6. [Kalau ada masalah](#6-kalau-ada-masalah)
7. [Tanya jawab](#7-tanya-jawab)

## 1. Pasang

Yang dibutuhkan:

- Mac atau Linux. Windows belum diuji; coba lewat WSL.
- Langganan Claude (Pro sudah cukup). Tidak perlu API key.
- Node.js, untuk menjalankan test yang dihasilkan.

**Mac** (dengan [Homebrew](https://brew.sh)):

```bash
brew install python@3.12 ffmpeg git node
```

**Debian 12 atau Ubuntu 24.04 ke atas:**

```bash
sudo apt install python3-venv ffmpeg git nodejs npm
```

Lalu pasang Claude Code dan login dengan akun Claude-mu:

```bash
curl -fsSL https://claude.ai/install.sh | bash
claude auth login
```

Terakhir, pasang Oculon Cast. Di Linux, ganti `python3.12` dengan `python3`.

```bash
git clone -b feat/complete-pipeline https://github.com/naradipta/oculon-cast.git
cd oculon-cast
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e .
ocast list
```

Kalau `ocast list` tidak menampilkan error, pemasangan berhasil.

> Setiap kali membuka terminal baru, masuk dulu ke folder `oculon-cast` dan jalankan
> `source .venv/bin/activate`.

## 2. Coba dengan rekaman contoh

Di repo ini ada rekaman 22 detik dari toko kopi kecil. Prosesnya sekitar 2 menit dan memakai
kira-kira 30 pertanyaan dari kuota Claude-mu.

```bash
ocast run tests/fixtures/kopi.mp4 --app kopi
```

Program berhenti di Gate A dan menampilkan sebuah ID, misalnya `2026-12-26_053931_kopi`.
Ganti `ID` di bawah dengan ID itu. Untuk percobaan ini, terima saja semua usulan AI:

```bash
ocast resume ID --accept-proposed     # Gate A: terima nama dari AI
ocast resume ID                       # Gate B: terima langkahnya
```

Di Gate C, buka `runs/ID/gate_c/validations.txt` dan tambahkan satu baris di bawah. Pakai
nomor langkah yang membuka keranjang (`tap lnk_cart`), biasanya 10:

```
@step 10  total harus 150000
```

```bash
ocast resume ID                       # Gate C: selesai, test dibuat
```

Sekarang jalankan test-nya di toko kopi itu:

```bash
cp runs/ID/output/kopi.spec.ts tests/demo/
cd tests/demo
npm ci
npx playwright install chromium
python3 -m http.server 8123 -d app &
START_URL=http://localhost:8123/ PASSWORD=rahasia123 npx playwright test kopi.spec.ts
kill %1
cd ../..
```

Muncul `1 passed`? Berarti semuanya bekerja.

## 3. Pakai rekamanmu sendiri

### Merekam

Di Mac tekan `Cmd+Shift+5`, lalu pilih area halamannya saja.

| Lakukan | Hindari |
|---|---|
| Pakai data uji | Data pelanggan. Gambar dari video dikirim ke Claude. |
| Rekam area halamannya saja | Seluruh layar, karena tulisannya menjadi kecil |
| Beri jeda sekitar 1 detik di antara aksi | Klik beruntun |
| Tunggu halaman selesai dimuat | Menggerakkan mouse tanpa perlu |
| Satu alur, 10 sampai 15 aksi | Pindah tab, drag, tekan lama (belum didukung) |

### Memulai

```bash
ocast run ~/Desktop/rekaman.mov --app tokoku --url https://staging.tokoku.com
```

- `--app` adalah nama aplikasinya. Pakai nama yang sama untuk semua rekaman aplikasi itu,
  supaya layar yang sudah dikenal tidak perlu diperiksa lagi.
- `--url` adalah alamat tempat test dimulai.

Di setiap gate, program mencetak file yang harus dibuka dan perintah berikutnya. Semua file
ada di `runs/ID/`.

### Gate A: periksa nama widget

Buka `gate_a/widgets.html` di browser.

![Halaman Gate A: daftar widget dengan gambar, nama, jenis, dan teksnya](images/gate-a.png)

1. Hilangkan centang **Keep** untuk yang bukan bagian penting halaman.
2. Perbaiki nama atau teks yang salah.
3. Centang **Content changes** kalau isinya berubah-ubah, misalnya harga atau nama pengguna.
4. Untuk tombol yang **hanya berupa ikon**, isi **Playwright locator** kalau kamu tahu.
   Contoh: `getByRole('button', { name: 'Increase quantity' })`. Yang lain boleh kosong.
5. Klik **Save widgets.labeled.json**, pindahkan file itu dari folder Downloads ke
   `runs/ID/gate_a/`, lalu jalankan `ocast resume ID`.

Gate ini dilewati kalau semua layarnya sudah dikenal dari rekaman sebelumnya.

### Gate B: periksa langkah

Buka `gate_b/actions.html`. Langkah yang paling meragukan ada di atas.

![Halaman Gate B: gambar sebelum dan sesudah satu langkah, dengan titik merah di tempat yang ditekan](images/gate-b.png)

1. Bandingkan gambar **Before** dan **After**. Titik merah menunjukkan tempat yang ditekan.
2. Kalau salah, betulkan **Action** atau **Element**. `none` berarti tidak ada aksi, misalnya
   halaman yang baru selesai dimuat.
3. Kalau ada langkah yang terlewat, klik **Add a step after this**.
4. Centang **Checked** untuk setiap langkah yang sudah kamu periksa.
5. Klik **Save actions.json**, pindahkan ke `runs/ID/gate_b/` menggantikan file yang lama,
   lalu jalankan `ocast resume ID`.

Password tidak pernah dibaca dari video. Di test ia menjadi `{{PASSWORD}}`, dan nilainya kamu
isi saat menjalankan.

### Gate C: tulis yang harus benar

Rekaman hanya berisi klik. Tanpa bagian ini, test hampir selalu hijau walaupun aplikasinya
rusak. Buka `gate_c/validations.txt` dan tulis dengan bahasamu sendiri, satu baris satu hal:

```
@step 10  total harus 150000
@step 12  muncul pesan pesanan berhasil
```

Nomornya adalah nomor langkah, dan daftarnya ada di file itu. Lalu jalankan `ocast resume ID`.
Kalau kalimatmu kurang jelas, program bertanya balik dan tidak menebak.

### Hasilnya

- `runs/ID/output/tokoku.spec.ts`: test-nya
- `runs/ID/report.md`: daftar hal yang perlu kamu lihat

Salin test itu ke proyek Playwright-mu (versi 1.51 atau lebih baru), lalu:

```bash
PASSWORD=isi-password-uji npx playwright test tokoku.spec.ts
```

Belum punya proyeknya? Buat dengan `npm init playwright@latest` di folder baru.

## 4. Memperbaiki test

Baris bertanda `REVIEW` berisi tebakan. Baris itu bisa saja sudah benar, tetapi periksalah
lebih dulu kalau test-nya gagal.

| Tulisan di belakang `REVIEW` | Artinya | Yang dilakukan |
|---|---|---|
| `locator guessed from the visible text` | Elemen dicari lewat teksnya | Biarkan kalau test lulus |
| `uses a screen position; add a locator` | Hanya tahu posisinya, biasanya ikon | Isi locator aslinya |
| `not confirmed at Gate B` | Langkahnya belum dicentang | Periksa langkah itu |
| `write this check by hand` | Tidak ada teks yang bisa diperiksa | Tulis pemeriksaannya sendiri |

Supaya perbaikan locator berlaku seterusnya, jangan mengubah file test. Cari elemennya di
`registry/tokoku/registry.json`, isi `"locator"`, lalu buat ulang test-nya:

```bash
ocast rerun ID --from generate
```

Perintah itu tidak memakai kuota Claude.

## 5. Daftar perintah

| Perintah | Kegunaan |
|---|---|
| `ocast run VIDEO --app NAMA --url ALAMAT` | Mulai dari rekaman baru |
| `ocast resume ID` | Lanjut setelah gate, atau setelah terputus |
| `ocast resume ID --accept-proposed` | Lewati Gate A dengan nama dari AI |
| `ocast rerun ID --from generate` | Buat ulang test-nya saja |
| `ocast rerun ID --from ground` | Ulangi pembacaan langkah |
| `ocast list` | Semua rekaman yang pernah diproses |
| `ocast status ID` | Posisi satu rekaman |
| `ocast registry show --app NAMA` | Layar dan widget yang sudah dikenal |
| `ocast eval` | Seberapa sering AI benar, dihitung dari koreksimu di Gate B |

## 6. Kalau ada masalah

| Yang muncul | Solusi |
|---|---|
| `command not found: ocast` | Masuk ke folder `oculon-cast`, lalu `source .venv/bin/activate` |
| `run not found` | Jalankan dari folder tempat kamu memulai `ocast run` |
| `Claude Code is not signed in` | `claude auth login` |
| `is billed per use` | Claude Code login dengan API key. Login ulang dengan akun langgananmu. |
| `your Claude plan's limit is used up` | Tunggu batasnya kembali, lalu `ocast resume ID`. Yang sudah dijawab tidak ditanya lagi. |
| `no labels yet` | File `widgets.labeled.json` belum ada di `runs/ID/gate_a/` |
| `nothing changes in this recording` | Videonya diam. Rekam ulang. |
| `Set PASSWORD before running this test` | Tulis `PASSWORD=...` di depan perintah `npx playwright test` |
| Test berhenti di satu elemen | Lihat [Memperbaiki test](#4-memperbaiki-test) |

## 7. Tanya jawab

**Apakah gratis?** Tidak ada biaya selain langganan Claude yang sudah kamu punya. Kuotanya
dipakai bersama dengan pemakaian Claude-mu yang lain.

**Bisa pakai ChatGPT atau Gemini?** Tidak. Hanya Claude.

**Bisa dipakai beberapa orang?** Bisa, masing-masing di laptopnya dengan langganannya sendiri.

**Apa yang dikirim ke internet?** Beberapa gambar diam dari video dan kalimatmu di Gate C, ke
Claude. Videonya sendiri tetap di laptopmu. Folder `runs/` dan `registry/` tidak ikut ke git.

**Bisa untuk aplikasi mobile?** Belum. Hasilnya hanya test untuk website.

**Seberapa akurat?** Di empat aplikasi latihan tidak ada aksi yang salah dibaca, dan 3 dari 51
terlewat. Di aplikasi nyata bisa lebih rendah, jadi Gate B tetap perlu diperiksa.

**Kapan sebaiknya tidak dipakai?** Kalau alurnya bisa kamu klik sendiri sambil direkam dengan
`npx playwright codegen`, pakai itu. Hasilnya lebih pasti. Oculon Cast berguna kalau yang ada
hanya video.
