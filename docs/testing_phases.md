# Addendum prompt Hermes — tahap pengujian ATLAS

File ini adalah addendum kanonis untuk prompt/agen ATLAS. Jika ada pertentangan,
aturan keselamatan akun dan batas tahap di bawah berlaku.

## Klarifikasi rencana pengujian

Rencana pemilik:

1. **Backtest strategi di MT5 Strategy Tester.** Transaksi virtual atas data
   historis. Jangan mengirim order ke akun demo yang sedang login. EA harus
   menolak inisialisasi di luar tester (`MQLInfoInteger(MQL_TESTER)` dan/
   atau `#property tester_only`). Pertahankan `ATLAS_EMA_Trend_Pullback_v0` dan
   `ATLAS_KestrelEmaCross_v0` sebagai EA khusus Strategy Tester; jangan
   melemahkan atau menghapus guard tersebut untuk memungkinkan trading demo.
2. **Forward test di akun DEMO MT5 (tahap berikutnya, terpisah).** Setelah
   backtest ditinjau, siapkan rancangan terpisah untuk Demo Forward Testing.
   Jangan jalankan order demo sampai pemilik secara terpisah meminta tahap itu
   dimulai. Implementasi demo kelak harus:
   - memakai mode eksplisit `DEMO_FORWARD`; mode default tetap mati/read-only;
   - memastikan tipe akun melalui
     `AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO`;
     bila tipe tidak pasti atau REAL, hentikan dan jangan kirim order;
   - memakai modul/EA eksekusi demo yang terpisah dari EA Strategy Tester;
     jangan mengubah EA riset menjadi EA live;
   - mematuhi risiko maksimum 0,5% per transaksi (0,75% hanya jika secara
     eksplisit ditetapkan sebagai batas pilihan), risiko terbuka gabungan
     1,5%, batas rugi harian 2%, dan drawdown 8%;
   - melewati transaksi bila ukuran lot minimum broker melampaui anggaran
     risiko; martingale, grid tanpa batas, recovery, dan averaging dilarang;
   - memasang stop loss pada setiap order dan mencatat alasan sinyal,
     pemeriksaan risiko, request, hasil order demo, serta biaya;
   - menyediakan tombol Stop dan Emergency Stop yang bekerja tanpa mengubah
     atau menutup posisi secara otomatis kecuali pemilik mengizinkan perilaku
     itu secara terpisah;
   - tidak memiliki jalur atau pengaturan untuk beralih ke akun REAL.
3. **Akun REAL bukan bagian pekerjaan ini.** Jangan menambahkan tombol,
   konfigurasi, atau jalur yang dapat mengalihkan bot ke akun real. Tidak ada
   jalur atau pengaturan untuk beralih ke akun REAL. Jika nanti pemilik ingin
   membahas akun real, itu memerlukan instruksi dan persetujuan terpisah. Jangan
   membuat keputusan otomatis untuk berpindah ke akun REAL.

Jangan menyatakan sistem “yakin profit”. Laporkan hasil backtest dan forward
test sebagai bukti terbatas yang perlu dievaluasi.

## Tugas saat ini

- Jalankan backtest di Strategy Tester sesuai prompt utama. Backtest memakai
  transaksi virtual data historis; jangan mengirim order ke akun demo yang
  sedang login.
- Jika backtest tidak bisa dijalankan karena prasyarat (terminal/data terisolasi,
  `.ex5` ter kompilasi, jalur launch terverifikasi), dokumentasikan blocker
  spesifik dan beri langkah manual. Jangan mengklaim kompilasi/backtest berhasil.
- Setelah backtest ditinjau, siapkan rancangan terpisah untuk Demo Forward
  Testing. Jangan implementasikan/menjalankan order demo sampai ada permintaan
  terpisah dari pemilik.
- Simpan hasil/laporan dengan nama unik; jangan menimpa hasil sebelumnya.
- Parser hanya membaca laporan yang benar-benar dibuat oleh job tersebut.

## Batas operasional

- Terminal utama dan data folder pengguna sedang digunakan; jangan diubah.
- Semua transaksi simulasi hanya di Strategy Tester terisolasi.
- Demo forward, bila diberi kewenangan, hanya di akun demo dengan mode eksplisit
  dan pemeriksaan tipe akun; tidak ada fallback ke real.
- Maksimum satu job/PID milik aplikasi; tombol Batalkan hanya target PID itu.
- Tidak ada kredensial di repo/publik; jangan mengunggah clone, data terminal,
  log, database, `.ex5`, model, atau laporan lokal.
- Jika ada yang tidak aman/tidak tersedia, selesaikan bagian lain, dokumentasikan
  penghambat, dan jangan berpura-pura pengujian berhasil.

## Pembedaan penting

| Tahap | Lingkungan | Order | Data | Status sekarang |
|---|---|---|---|---|
| Backtest historis | Strategy Tester terisolasi | Virtual/simulated | Historis | Belum dijalankan: prasyarat isolasi/.ex5/launch belum |
| Forward split MT5 (bila dipakai) | Strategy Tester | Virtual/simulated | Historis | Bukan order demo; hanya pembagian periode historis |
| Demo Forward Testing | Akun demo MT5 | Demo nyata | Data/ikuti acuan | Belum diaktifkan; rancangan saja, butuh izin terpisah |
| Akun REAL | Akun real | Real | — | Di luar pekerjaan; tanpa tombol/jalur |

“Forward test” di MT5 Strategy Tester bisa berarti pembagian periode historis
(forward split), bukan order di akun demo. Demo Forward Testing adalah eksekusi
demo yang benar-benar masuk akun demo. Keduanya tidak boleh dicampur dalam
satu laporan atau satu label.
