# IRIS Studio — software pengaturan untuk mouse Press Play IRIS V2 NearLink

Aplikasi desktop Windows (Python + Tkinter) untuk mengatur mouse Press Play IRIS V2 NearLink. Cocok untuk pemilik mouse model yang sama; perangkat lain belum didukung.

Unduh versi siap pakai dari [GitHub Releases](https://github.com/renavaaa/iris-studio/releases/latest). Unduh `IRIS-Studio-windows.zip`, ekstrak, lalu jalankan `IRIS Studio.exe`. Windows mungkin menampilkan peringatan aplikasi yang belum dikenal karena rilis belum ditandatangani; lanjutkan hanya jika mempercayai rilis dari repo ini.

Aplikasi berkomunikasi langsung dengan mouse melalui USB HID. Sambungkan mouse atau dongle NearLink sebelum membuka aplikasi. Jangan menjalankan dua versi aplikasi sekaligus.

Protokol HID-nya direverse-engineer dari aplikasi resmi (report ID `0x0B`, 64 byte), lalu diverifikasi langsung ke perangkat lewat VID `0x363C` / PID `0xEC05` (kabel) & `0xEC06` (dongle).

Ada dua versi aplikasi di repo ini:

```
irisstudio_ctk.py   v2.0 — customtkinter, palet "Lapis 2". Yang dibuild ke exe.
irisstudio.py       v1.5 — Tkinter klasik. Masih jalan; satu-satunya versi
                    yang punya pengawas auto-switch.
```

Keduanya memakai named mutex yang sama, jadi tidak bisa terbuka bersamaan —
dua penulis ke satu handle HID membuat setelan saling menimpa.

## Cara pakai

Sudah dibuild:
```
dist/IRIS Studio.exe      <- v2.0, klik dua kali, tidak butuh Python
```
Alternatif dari source:
```
IRIS Studio.bat           <- launcher tanpa jendela konsol (v1.5)
pyw irisstudio_ctk.py     <- v2, data contoh (tidak menyentuh perangkat)
pyw irisstudio_ctk.py --device   <- v2, langsung menyambung mouse
py -3.12 irisstudio.py    <- v1.5 dengan konsol, untuk debug
```
Build ulang: `py -3.12 build_exe.py` (v2) atau `--v15` (v1.5).

Kebutuhan untuk menjalankan dari source: Python 3.12, `hidapi`, dan untuk v2
`customtkinter` (`py -3.12 -m pip install hidapi customtkinter`).

## Cara kerja draf (sejak v1.1)

Semua halaman mengubah **draf** di layar, bukan langsung mouse. Tidak ada lagi
tombol "Simpan" yang menulis per halaman.

- Bilah di bawah konten selalu menunjukkan **berapa perubahan belum disimpan**
  dan apa saja isinya.
- **Terapkan ke mouse** — satu-satunya jalur tulis. Muncul konfirmasi berisi
  daftar perubahan sebelum dikirim.
- **Batal** — buang suntingan, layar kembali sama dengan isi mouse.
- **Kembalikan ke saat dibuka** — kembalikan draf ke keadaan mouse waktu
  aplikasi dibuka (mouse tidak disentuh; tekan Terapkan kalau ingin mouse ikut).
- Urutan tulis saat Terapkan: isi macro → konfigurasi → DPI → tombol → lampu.
  Isi macro ditulis lebih dulu karena mapping tombol menunjuk ke slotnya.
- Auto-switch **ditahan** selama masih ada perubahan belum diterapkan, supaya
  layar dan mouse tidak diam-diam berbeda. Muat ulang dari mouse juga minta
  konfirmasi kalau draf masih kotor.
- Halaman Profil: **Ekspor draf** menulis apa yang terlihat di layar, dan
  **Impor ke draf** memuat profil ke layar dulu — bukan langsung ke mouse.

Pengaman klik kiri ada dua lapis dan tidak mengunci tombol Kiri: dropdown keenam
tombol (termasuk Kiri) selalu bisa diubah, dan `apply_draft()` menolak mengirim
mapping yang tidak punya klik kiri sama sekali. Jadi urutan yang sah untuk
memakai macro di tombol Kiri: pindahkan dulu "Kiri — klik kiri" ke tombol lain
(mis. Maju) di halaman Tombol, baru Pasang macro ke tombol Kiri. Pasang macro
akan menolak selama belum ada tombol klik kiri lain, dan menampilkan konfirmasi
yang menyebut di tombol mana klik kiri yang baru berada.

## Preset dan undo (sejak v1.2)

Halaman **Ringkasan** punya blok **Preset cepat**: FPS, MOBA, Office, Desain.

- Satu klik mengisi DPI (nilai + warna tiap tingkat), performa, dan lampu
  sekaligus. Muncul konfirmasi berisi isi preset sebelum dimuat.
- **Preset tidak pernah mengubah pemetaan tombol.** Itu disengaja: preset yang
  ikut menulis mapping adalah jalan termudah untuk mematikan tombol Kiri.
  Karena tidak menyentuh tombol, preset aman dipakai tanpa pengaman tambahan.
- Semua masuk **draf** dulu; mouse baru berubah setelah **Terapkan ke mouse**.
- Penanda `● sedang dipakai` muncul di bawah preset yang isinya sama persis
  dengan draf sekarang (bukan sekadar "preset terakhir yang diklik").
- Isi preset ada di `preset.py` — angka DPI dan warna bisa disunting langsung.

**Undo / redo** ada di bilah bawah: tombol `↶ Urungkan` / `↷ Ulangi`, pintasan
`Ctrl+Z` / `Ctrl+Y` (dan `Ctrl+Shift+Z`).

- Undo hanya membatalkan suntingan di draf. Mouse tidak pernah ikut berubah.
- Satu kali undo membatalkan **satu langkah** — dan geseran slider yang
  beruntun (dalam ~1,2 detik, bagian yang sama) dihitung satu langkah, jadi
  Ctrl+Z mengembalikan seluruh geseran, bukan 50 DPI terakhir saja.
- Undo bisa membatalkan pemasangan macro dan impor profil sekaligus.
- Riwayat **dibersihkan** setiap kali acuan berubah (Terapkan, Batal, Muat
  ulang, Kembalikan ke saat dibuka), supaya undo tidak pernah menampilkan
  keadaan yang tidak pernah ada. Batas 80 langkah.
- Nama bagian yang akan dibatalkan ditampilkan di sebelah tombol
  (`akan dibatalkan: DPI · Performa`), jadi tidak perlu menebak.

## Fitur yang sudah terverifikasi di perangkat

| Fitur | Status | Catatan |
|---|---|---|
| Baca info perangkat (mode, firmware, CID/MID, baterai, profil) | ✅ | CMD 0x13 |
| Baca & tulis 6 tingkat DPI (50–26000, step 50) + warna per tingkat | ✅ | CMD 0x19 / 0x1A |
| Jumlah tingkat DPI aktif (1–6) | ✅ | byte `max_dpi` di CMD 0x18 |
| Polling rate wireless & kabel (125/250/500/1000 Hz) | ✅ | byte 0 & 1 |
| LOD 1 mm / 2 mm | ✅ | byte 6 |
| Debounce 0–20 ms | ✅ | byte 7 |
| Motion sync, linear correction, sensor power saving | ✅ | byte 8 / 10 / 15 |
| Waktu tidur 1–120 menit | ✅ | byte 25 |
| Remap 6 tombol (kiri/tengah/kanan/mundur/maju/nonaktif) | ✅ | CMD 0x15 / 0x16, kode mouse = bitmask |
| Efek lampu (Konstan/Napas/Aliran cahaya), kecepatan, kecerahan | ✅ tulis | CMD 0x28 dengan payload `[3, efek, kecerahan, kecepatan]` |
| Reset pabrik | ✅ | CMD 0x30 |
| Simpan/muat profil JSON | ✅ | termasuk DPI, tombol, performa, lampu |
| Auto-switch profil per aplikasi | ✅ | deteksi jendela aktif via Win32, aturan di `autoswitch.json` |
| Tray icon + sembunyi ke tray | ✅ | ctypes/Shell_NotifyIcon, tanpa dependensi; auto-switch tetap jalan |
| Ikon aplikasi (.ico) | ✅ | bunga iris 6 kelopak (violet + pusat ambar), digambar sendiri oleh `make_icon.py`, dipakai exe + tray |
| Macro (rangkaian tombol dijalankan mouse) | ✅ | CMD 0x20, 10 langkah/blok, 7 blok, 8 slot. Pemicu mapping tipe 6 `[6, slot, loop]`; loop 1 / 250 / 251 / 252 / N. Diverifikasi ke perangkat — lihat "Status macro" di bawah |
| Preset FPS / MOBA / Office / Desain | ✅ | `preset.py`; hanya DPI + performa + lampu, tombol tidak disentuh |
| Undo / redo draf (Ctrl+Z / Ctrl+Y) | ✅ | `history.py`; tidak pernah menulis ke mouse |
| Satu instance saja (mutex) | ✅ | `single.py`; instance kedua memunculkan jendela yang sudah jalan |
| Notifikasi async dari mouse | ⚠️ sebagian | Baterai (`0xC4`) terbukti rutin tiap ~30 dtk; `0xC1` (DPI) **tidak** pernah datang di uji ini, jadi ada pengaman baca-ulang sebelum menulis |
| Log berputar `iris.log` | ✅ | `irislog.py`; hanya penulisan bermasalah + koneksi |
| DFU / update firmware | ❌ sengaja tidak diimplementasi | lihat catatan di bawah |

## Macro

Halaman **Macro** membuat rangkaian tombol yang **dijalankan oleh mouse sendiri**
(tersimpan di memori mouse), jadi tetap bekerja walau IRIS Studio ditutup.

- Macro disimpan di `macro/library.json`; tiap macro punya nomor **slot** (1–8,
  batas perangkat).
- Maksimal **70 langkah** per macro (7 blok × 10 langkah).
- Pemicu: mapping tombol tipe 6 `[6, slot, loop]`.

### Status macro: SUDAH JALAN (perbaikan 20 Des 2026)

Sebelumnya macro bisa ditulis dengan status `0x00` tetapi tidak melakukan apa
pun saat tombolnya ditekan. Penyebabnya bukan firmware, melainkan **encoding
yang salah** di `macro.py`. Semuanya ditemukan dengan membandingkan langsung
ke Hub web resmi (`hub.pressplayid.com`, `useDevices-Clm_MV-U.js`), lalu
diverifikasi ke perangkat.

Empat bug yang diperbaiki:

| | Sebelum (salah) | Sesudah (benar) |
|---|---|---|
| Byte LEN | `payload[0]` = nomor slot → firmware membaca LEN=1 | `payload[0]` = panjang payload sebenarnya |
| Delay | big-endian: 10 ms → 2560 ms | little-endian: 10 ms → 10 ms |
| Encoding langkah | `[state, 0x00, usage]` | `[state, code, param, delayLo, delayHi]` |
| Loop "sekali" | `250` (= HOLD), berhenti begitu dilepas | `1` (= ONCE) |

Bug LEN adalah yang paling menentukan: untuk config/tombol/DPI/lampu,
`payload[0]` sudah berisi angka yang kebetulan sama dengan panjangnya
(31/18/48/3), jadi keempatnya bekerja. Untuk macro, `payload[0]` berisi nomor
slot, sehingga firmware hanya membaca 1 byte dan menyimpan blok kosong.

Batas perangkat yang benar (dari `capabilities` Hub):

    langkah per blok : 10   (bukan 6 — angka 6 berasal dari percobaan yang gagal)
    blok per macro   : 7    (70 langkah)
    slot macro       : 8    (bukan 12)

Urutan tulis (disalin dari Hub): kirim blok satu per satu, **tanpa**
mengosongkan blok lebih dulu, jeda 100 ms, lalu petakan tombolnya. Versi lama
mengirim "kosongkan blok" + 450 ms sebelum tiap blok; itu tidak dilakukan Hub.

Nilai loop lengkap (ketiganya sudah diuji di perangkat, bukan disimpulkan):

    1        sekali jalan lalu berhenti          -> keluar tepat satu kali
    250      jalan hanya selama tombol ditahan   -> berulang selama ditahan
    251      ulang terus sampai tombol ini ditekan lagi
    252      ulang terus sampai tombol mana pun ditekan
    2..249   n kali

Diverifikasi ke perangkat: macro "hi" ditulis ke slot 1, dipetakan ke tombol
Mundur, dan benar-benar mengetik di Notepad. Cara menguji sebuah mode: hitung
jumlah keluaran berulang, jangan cuma melihat satu tekanan. Mode `sekali`
menghasilkan 2 huruf; mode `250` dengan tahanan ±1 detik menghasilkan 55 huruf.
Kalau sebuah mode hanya menghasilkan satu salinan, itu bukan mode tahan,
apa pun namanya.

Catatan: mouse **tidak bisa** membaca balik isi macro (tidak ada perintah get),
jadi isi slot hanya hidup di `macro/library.json`. Aplikasi selalu menulis ulang
isi slot dari definisi lokal sebelum memetakan tombol.

## Auto-switch profil per game

Halaman **Auto-switch** mengganti profil otomatis berdasarkan aplikasi yang
sedang fokus (deteksi lewat `GetForegroundWindow` → PID → path exe, tanpa
dependensi tambahan).

- Profil = file `.json` di folder `profil/` sebelah aplikasi (buat dengan
  halaman Profil → Ekspor).
- Aturan: `exe → profil`. Pola boleh nama exe saja (`aces.exe`,
  case-insensitive) atau potongan path lengkap (`C:\Program Files\...\chrome.exe`).
- `autoswitch.json` menyimpan `enabled`, `default_profile`, dan daftar `rules`.
- Profil hanya ditulis kalau berbeda dari yang terakhir dipakai — pindah jendela
  bolak-balik ke aplikasi yang sama tidak memicu tulis ulang.
- Kalau `default_profile` kosong, aplikasi tanpa aturan tidak mengubah apa pun.

Contoh isi `autoswitch.json`:

```json
{
  "enabled": true,
  "default_profile": "desktop.json",
  "rules": [
    {"exe": "aces.exe", "profile": "fps.json", "note": "Apex Legends"},
    {"exe": "League of Legends.exe", "profile": "moba.json", "note": "LoL"}
  ]
}
```

Bawaan yang dikirim: dua contoh aturan dengan `enabled: false`, jadi tidak ada
yang berubah sampai kamu mencentang **Aktifkan auto-switch**.


## Satu instance, notifikasi mouse, dan log (sejak v1.4)

Tiga hal yang menutup cara aplikasi bisa "berbohong" soal isi mouse, plus satu
alat bantu diagnosa.

### Hanya satu IRIS Studio boleh jalan

Dua salinan berarti dua ikon tray, dua pembaca tombol, dan dua penulis ke handle
HID yang sama — pengaturan bisa terlihat "kembali sendiri" karena salinan lain
menulis draf lamanya. Sekarang aplikasi mengambil named mutex Win32
(`Local\IrisStudioSingleInstance`) saat mulai. Kalau salinan lain sudah jalan,
instance baru **memunculkan jendela yang lama** (termasuk dari tray) lalu keluar
sendiri. Kalau jendelanya tidak ditemukan, muncul pesan singkat saja.
Modul: `single.py`.

### Notifikasi dari mouse akhirnya disambungkan

Firmware mengirim laporan async (CMD `0x12`) saat sesuatu berubah karena
tindakan di mouse sendiri — paling penting: **tombol DPI di badan mouse
dipindah**. `iris_hid.py` sudah lama mengurai laporan itu, tetapi aplikasi dulu
membuat `IrisV2()` tanpa callback, jadi semua laporan dibuang. Akibatnya:

- `base.cur_dpi` tetap tingkat lama, dan **Terapkan** berikutnya menulis balik
  tingkat itu — pointer kembali ke DPI sebelumnya tanpa kamu menyentuhnya.
- Baterai dan polling rate hanya ikut berubah tiap 5 detik saat `tick`.

Sekarang `App.connect()` memasang `on_notify=self._hid_notify` dan laporan
diproses di thread UI (lewat `_UI_Q`, bukan langsung dari worker HID):

| Laporan | Yang dilakukan |
|---|---|
| `dpi` | `base.cur_dpi` digeser ke tingkat yang baru. Draf ikut **hanya kalau** kamu tidak sedang mengubah tingkat aktif sendiri; kalau ada perubahan belum diterapkan, tulisanmu yang dipertahankan dan status bar memberi tahu. Draf tetap bersih, jadi Terapkan tidak menyala hanya karena mouse bergerak sendiri. |
| `battery` | Angka baterai di Ringkasan langsung diperbarui. |
| `rate` | Polling wireless/kabel di `base` ikut berubah, kontrol Performa digambar ulang. |
| `reset` | Muncul pesan + muat ulang dari mouse (draf ditarik, karena isi mouse sudah bukan yang di layar). |

### Baca ulang sebelum menulis (pengaman kedua)

Notifikasi async ternyata **tidak lengkap** di firmware 1.0.13: laporan `0xC1`
(tingkat DPI berubah) tidak pernah datang saat tingkat aktif diubah lewat
perintah tulis, dan satu-satunya laporan rutin yang benar-benar dikirim mouse
adalah **baterai** (`0xC4`, tiap ~30 detik). Artinya tombol DPI fisik bisa
memindahkan tingkat aktif tanpa aplikasi tahu.

Karena itu `apply_draft()` sekarang membaca ulang konfigurasi tepat sebelum
menulis:

- `cur_dpi` dan `max_dpi` di `base` disesuaikan dengan nilai yang benar-benar
  ada di mouse.
- `cur_dpi` **hanya** dikirim kalau kamu sendiri yang memindahkan tingkat aktif
  di draf. Kalau mouse yang memindah, nilai lama tidak ditulis balik — pointer
  tidak "melompat kembali" ke DPI sebelumnya.
- Bila pembacaan ulang itu gagal, penulisan tetap dilanjutkan dan kejadiannya
  dicatat di log; aplikasi tidak menyerah hanya karena satu pembacaan bisu.

Ini bukan pengganti notifikasi, tapi jaring pengaman yang bekerja tanpa
bergantung pada perilaku firmware. `test_phase4.py` menguji kedua arah:
mouse pindah sendiri (tidak ada yang ditulis) dan pengguna pindah sendiri
(tingkat aktif benar-benar dikirim).

### Log `iris.log`

Satu file teks di samping aplikasi (atau `%LOCALAPPDATA%\IRIS Studio\` kalau
foldernya tidak bisa ditulis), berputar otomatis pada 200 KB dengan satu
cadangan `iris.log.1`. Yang dicatat hanya hal yang berguna saat ada masalah:

- tiap kali aplikasi mulai dan keluar (dengan versi)
- koneksi HID terbuka/terputus, dan PID yang dipakai
- setiap penulisan yang **butuh percobaan ulang** atau gagal, lengkap dengan
  percobaan ke berapa — inilah yang dulu harus ditebak saat "kadang tidak
  tersimpan"
- hasil Terapkan (bagian apa saja yang ditulis) dan kegagalannya
- perubahan yang datang dari mouse (DPI aktif, polling, baterai rendah)

Pembacaan yang berhasil **tidak** dicatat; kalau dicatat, polling baterai tiap
5 detik akan memenuhi file dan menenggelamkan baris yang penting.
Modul: `irislog.py`. `test_phase4.py` menguji log, mutex, dan jalur notifikasi
tanpa menulis apa pun ke mouse.

## Batasan yang perlu diketahui (jujur)

1. **Status lampu tidak bisa dibaca balik.** Di firmware 1.0.13, byte 27–29
   pada balasan CMD 0x17 bergeser/berisi nilai acak tiap pembacaan, jadi
   aplikasi tidak bisa tahu efek lampu yang sedang aktif. Nilai hanya
   diketahui dari balasan CMD 0x28 saat aplikasi sendiri yang menulisnya.
   Karena itu halaman Lampu menampilkan "belum diketahui" sampai kamu
   menekan Terapkan sekali. Ini bukan bug aplikasi ini — aplikasi resmi pun
   menyimpan state ini di memori, bukan membacanya dari mouse.
2. **Kode tombol mouse adalah bitmask**, bukan nomor urut: Kiri=1, Kanan=2,
   Tengah=4, Mundur=8, Maju=16. Nilai 3/5/6 akan ditolak firmware.
3. **Firmware butuh jeda antar perintah.** Tanpa jeda ~45 ms, perintah
   berikutnya kadang tidak dibalas. Semua I/O karena itu diserialisasi di
   satu worker thread dengan `MIN_GAP = 0.045`.
4. **Tidak ada update firmware (DFU).** Protokolnya 255-byte report dengan
   bootloader VID/PID berbeda, dan salah tulis bisa membuat mouse brick
   tanpa jalan pulih. Untuk update firmware, pakai Press Play Hub resmi.
5. Hanya diuji di Windows dengan dongle 2.4G. Kabel (PID `0xEC05`) memakai
   kode yang sama tetapi belum diuji langsung.
6. **Auto-switch hanya bereaksi pada perpindahan jendela fokus.** Kalau game
   dijalankan fullscreen dan jendela lain sempat mencuri fokus, profil bisa
   tidak berganti sampai kamu Alt-Tab. Aplikasi harus tetap berjalan di tray
   agar auto-switch aktif.
7. Tray memakai satu thread message-loop sendiri (Win32). Menu tray tidak bisa
   muncul saat aplikasi sedang menampilkan dialog modal — tutup dialognya dulu.
8. Beberapa perintah tulis kadang tidak dibalas firmware pada percobaan
   pertama. `_send_write()` mengulang sampai 3 kali dengan jeda sebelum
   menyatakan gagal — jadi kegagalan tunggal bukan berarti setelan tidak
   tersimpan.
9. **Pembacaan balik setelah menulis juga bisa bisu.** Dulu itu membuat
   penulisan yang berhasil dilaporkan sebagai "Gagal menerapkan", dan draf
   ditarik ulang dari keadaan yang sebenarnya sudah berubah. Sekarang
   pembacaan balik punya percobaan sendiri (`_read_back`), dan pesannya
   dibedakan: "Data tersimpan, tetapi membaca ulang … gagal".

## Struktur file

```
iris_hid.py        protokol HID: koneksi, baca/tulis config, DPI, tombol, lampu
draft.py           tiga keadaan (mouse / sesi / draf) + daftar perubahan
preset.py          preset FPS/MOBA/Office/Desain (DPI + performa + lampu)
history.py         riwayat undo/redo draf, dengan penggabungan geseran
autoswitch.py      deteksi jendela aktif (Win32 via ctypes) + mesin aturan
tray.py            tray icon Windows (Shell_NotifyIcon via ctypes), menu klik kanan
make_icon.py       generator ikon .ico + PNG (digambar manual, tanpa Pillow)
macro.py           model macro + tulis ke mouse (CMD 0x20) + tabel HID usage
macrolib.py        library macro (macro/library.json) + parser teks -> langkah
macrotester.py     jalankan macro di PC (SendInput) untuk pratinjau
irisstudio.py      GUI Tkinter klasik, v1.5 (8 halaman, tema gelap)
irisstudio_ctk.py  GUI customtkinter, v2.0 — yang dibuild ke exe
ctk_pages.py       pembangun 8 halaman untuk v2
ctk_widgets.py     widget bersama v2 (Card, tombol, slider, tile)
palette_ctk.py     palet Lapis 2 untuk v2
single.py          penjaga satu instance (named mutex Win32) + fokus jendela lama
irislog.py         log berputar (iris.log / iris.log.1) untuk penulisan & koneksi
run.pyw            launcher tanpa konsol
IRIS Studio.bat    klik dua kali untuk menjalankan dari source
build_exe.py       build ulang dist/IRIS Studio.exe (v2; --v15 untuk versi lama)
test_gui.py        uji end-to-end memakai widget GUI asli, lalu memulihkan setelan
test_autoswitch.py uji mesin aturan + tulis profil nyata ke mouse, lalu memulihkan
test_tray.py       uji tray v1.5: sembunyi, buka, menu, keluar
test_ctk_apply.py  uji jalur tulis v2 dengan mouse palsu (9 blok, tanpa perangkat)
test_ctk_layout.py uji tata letak v2: lebar halaman + scrollregion + tombol terlihat
test_tray_ctk.py   uji tray v2: ikon, X menyembunyikan, menu, keluar bersih
test_device_read_ctk.py  uji BACA mouse asli lewat v2, dibandingkan modul protokol
test_macro.py      uji tulis macro ke mouse: batas blok, pemicu, pemulihan
test_macro_gui.py  uji halaman Macro lewat widget asli + pemasangan ke tombol
test_draft.py      uji draf: widget tidak menulis, Terapkan/Batal/kembali ke sesi
test_guard.py      uji pengaman: tombol Kiri ditolak, pulihkan standar bekerja
test_phase2.py     uji preset + undo/redo lewat widget asli, lalu memulihkan mouse
test_phase3.py     uji tema gelap + tata letak adaptif + daftar profil (tanpa menulis mouse)
test_phase4.py     uji satu instance + notifikasi async dari mouse + log (tanpa menulis mouse)
theme.py           tema gelap untuk widget ttk (combobox, scrollbar, daftar dropdown)
palette.py         palet warna + helper font yang dipakai semua modul tampilan
shoot_pages.py     ambil screenshot tiap halaman (verifikasi visual, bukan sekadar compile)
shoot_bottom.py    screenshot halaman yang sudah digulir ke bawah
capture-window.ps1 crop-screenshot jendela berdasarkan judul
restore_default.py pemulihan darurat tanpa GUI (kalau mouse tidak bisa diklik)
macro/             library macro (library.json)
profil/            profil JSON yang dipakai auto-switch
autoswitch.json    aturan auto-switch
iris.ico           ikon aplikasi (dipakai jendela, tray, dan exe)
```

## Tampilan (sejak v1.3)

Fase 3 membetulkan hal-hal yang membuat aplikasi terasa setengah jadi, dan dua di
antaranya bug tata letak yang nyata — bukan sekadar kosmetik.

**Tema gelap untuk semua kontrol ttk.** Sebelumnya setiap dropdown memakai tema
bawaan Windows (`vista`) yang selalu putih, jadi tampak seperti kotak lampu di
tengah kartu gelap. Sekarang `theme.py` mengganti tema ke `clam` (satu-satunya
tema ttk yang benar-benar menghormati warna yang kita set), mewarnai combobox,
panahnya, dan daftar pilihannya. Palet dipindah ke `palette.py` supaya modul
tampilan lain bisa memakainya tanpa impor melingkar.

**Halaman tidak lagi lebih lebar dari jendela.** Ini bug yang paling merusak:
halaman **Ringkasan** meminta 831 px dan **Macro** 1602 px padahal jendelanya
hanya ~758 px. Penyebabnya dua, dan keduanya sudah diperbaiki:

- Semua label penjelasan memakai `wraplength` angka mati (760/780/820), dan angka
  itu ikut menentukan lebar **minimum** halaman. Sekarang label paragraf
  terdaftar lewat `App.wrap()` dan bungkusnya mengikuti lebar konten, termasuk
  saat jendela diperkecil.
- Halaman Macro mempack dua kolom dengan `side="left"` langsung di halaman, lalu
  catatan penutupnya. Karena tidak ada ruang sisa, Tk menaruh catatan itu di
  ruang selebar nol dan **menjumlahkan** lebarnya, sehingga halaman jadi 1543 px.
  Sekarang kedua kolom ada di dalam satu frame `body` dan catatan dipack
  `side="bottom"` lebih dulu.
- Beberapa baris kontrol dipisah karena satu barisnya saja butuh 429–569 px
  (tiga tombol "Tambah langkah", combo "Pasang ke tombol", baris aksi macro).

Hasilnya: `test_phase3.py` memeriksa **setiap** halaman pada dua ukuran jendela
(1000x680 dan minimum 920x620) dan menuntut lebar yang diminta ≤ lebar canvas.

**Bilah bawah lebih jelas.** Tombol yang nonaktif sekarang benar-benar terlihat
nonaktif (`disabledforeground`), dan "Kembalikan ke saat dibuka" memakai gaya
tenang supaya tidak bersaing dengan **Terapkan ke mouse**.

**Halaman DPI** tidak lagi menampilkan nilai yang sama dua kali (label di atas
slider + kotak angka di kanan); kotak angkanya sekarang sejajar slider.

**Halaman Profil** tidak lagi berupa satu kartu dengan ~60% layar kosong. Ada
daftar **Profil di folder** yang menampilkan file `.json` yang benar-benar ada,
lengkap dengan ringkasan isinya (jumlah tingkat DPI, polling, waktu ubah) dan
tombol **Muat ke draf** / **Hapus** per baris. "Muat ke draf" memakai jalur yang
sama dengan Impor — hanya draf, tidak menyentuh mouse.

### Yang sengaja TIDAK diubah

- Tidak ada halaman, kontrol, atau jalur tulis baru ke mouse. Semua penulisan
  tetap lewat `apply_draft()` dan urutan tulisnya tidak berubah.
- Pengaman tombol Kiri tetap tiga lapis.
- Tidak ada migrasi ke webview/HTML. Fase 3 tetap Tkinter, sesuai keputusanmu.
- Tema tidak menyentuh tombol dan entry Tk biasa yang sudah diwarnai manual.

## Tray

Berlaku di v1.5 maupun v2 (v2 memakai `tray.py` yang sama).

- Klik **X** tidak menutup aplikasi — jendela disembunyikan. Di v2 yang tetap
  berjalan hanya aplikasinya: **pengawas auto-switch belum pindah ke v2**, jadi
  kalau profil per-game masih dibutuhkan, jalankan v1.5 untuk itu.
- Keluar lewat menu tray → **Keluar** (atau Alt+F4 saat tray tidak aktif).
  Kalau ada draf yang belum diterapkan, v2 menanyakan lebih dulu dan menyebut
  jumlah perubahannya.
- Klik kiri ikon tray = buka jendela. Klik kanan = menu: Buka, Sembunyikan,
  Auto-switch (bertanda centang), Muat ulang dari mouse, Keluar.
- Tooltip tray menampilkan `IRIS Studio · <baterai>% · auto-switch ON/nonaktif`
  dan diperbarui saat data mouse dibaca (bukan memasang ulang ikon, jadi tidak
  berkedip).
- Kalau tray gagal dibuat (jarang, mis. shell tidak siap), aplikasi tetap
  jalan seperti biasa dan X benar-benar menutup; pesan muncul di sidebar.

`test_gui.py` menulis ke mouse sungguhan. Jalankan hanya kalau mouse
terpasang; skrip ini membaca kondisi awal, mengubah DPI/performa/lampu,
membaca balik, lalu **mengembalikan** nilai semula.

## Perbaikan v1.5: dropdown fungsi tombol menyimpan angka

**Bug yang diperbaiki.** Dropdown di halaman Tombol menampilkan label
`Maju (16)`, tetapi pemetaan baliknya menyimpan **nama** `"Maju"` ke
`buttons[i][1]` alih-alih kode `16`. Akibatnya `write_buttons()` meledak di
`int("Maju")`:

```
terapkan GAGAL: invalid literal for int() with base 10: 'Maju'
```

Yang membuatnya mahal: `apply_draft()` memanggil `reload()` saat gagal, jadi
draf — termasuk macro yang baru saja dipasang — ditarik ulang dari mouse dan
**kelihatan hilang**. Macro-nya sendiri sebenarnya sudah terkirim (urutan tulis
menaruh macro di depan), yang gagal hanya mapping tombolnya.

Perbaikannya berlapis:

- Label dan pemetaan baliknya sekarang lahir dari satu daftar, `MOUSE_FN_INFO`
  di `iris_hid.py` (`MOUSE_FN_LABEL` / `MOUSE_FN_CODE`), jadi keduanya tidak
  bisa berbeda lagi.
- Label juga lebih menjelaskan: `Maju — tombol samping depan (Forward)`,
  bukan `Maju (16)`.
- `write_buttons()` menolak mapping non-angka dengan `HIDError` yang menyebut
  tombol mana, **sebelum** satu byte pun dikirim.
- `apply_draft()` memvalidasi keenam mapping **sebelum** menulis apa pun, jadi
  macro tidak lagi terlanjur ditulis saat mapping rusak.
- Memilih nilai yang tidak dikenal sekarang memberi pesan, bukan diam saja.

`test_button_labels.py` menjaga semuanya (label bolak-balik, payload 18 angka,
penolakan mapping rusak, dan pemilihan lewat widget yang sebenarnya).

## Protokol ringkas

Tulis: 64 byte, `[0x0B, CMD, ...payload]`.
Baca: 64 byte, `[report_id, CMD_echo, status, ...data]`, `status == 0` = sukses.

| CMD | Fungsi |
|---|---|
| `0x12` | notifikasi async (DPI berubah, baterai, polling, sleep, reset) |
| `0x13` | info perangkat |
| `0x15` / `0x16` | baca / tulis mapping tombol (6 × 3 byte) |
| `0x17` / `0x18` | baca / tulis konfigurasi (31 byte) |
| `0x19` / `0x1A` | baca / tulis konfigurasi DPI (48 byte = 6 slot × 6 byte) |
| `0x28` | set lampu, payload `[3, efek, kecerahan, kecepatan]` |
| `0x30` | reset pabrik |
| `0xEF` | masuk DFU (tidak dipakai) |

Encode DPI: `key = dpi/50 - 1`, lalu `x = key & 0xFF`, `ex = ((key >> 8) & 3) << 6`.
