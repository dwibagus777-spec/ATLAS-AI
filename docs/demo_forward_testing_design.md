# Desain terpisah — Demo Forward Testing ATLAS (belum diimplementasikan)

Status: **rancangan saja**. Belum ada modul/EA eksekusi demo, tombol, konfigurasi,
atau jalur order demo. Tahap ini tidak memberi izin menjalankan order. Order
demo hanya boleh dimulai jika (a) backtest historis telah dijalankan/ditinjau,
(b) pemilik secara terpisah meminta tahap demo dimulai, dan (c) semua prasyarat
di bawah terpenuhi.

## 1. Tujuan dan batas

Tujuan: menguji keputusan dan eksekusi ATLAS di akun **DEMO MT5** dengan batas
risiko dan pengawasan eksplisit, setelah backtest historis selesai dan ditinjau.
Ini bukan akun real dan bukan jalur otomatis menuju real.

Non-tujuan:

- Tidak menambahkan tombol/konfigurasi/jalur ke akun REAL.
- Tidak mengubah `ATLAS_EMA_Trend_Pullback_v0` atau `ATLAS_KestrelEmaCross_v0`
  menjadi EA live/demo. EA riset tetap khusus Strategy Tester dengan guard
  `MQL_TESTER`.
- Tidak memakai martingale, grid tanpa batas, recovery, averaging, atau
  penambahan posisi tanpa batas.
- Tidak membuat keputusan otomatis berpindah ke real atau “yakin profit”.
- Tidak meniru/menimpa laporan backtest dengan hasil demo, atau sebaliknya.

## 2. Pembeda tahap

| Tahap | Lingkungan | Order | Data | Status |
|---|---|---|---|---|
| Backtest historis | Strategy Tester terisolasi | Virtual/simulated | Historis | Belum dijalankan; blocker isolasi/.ex5/launch |
| Forward split MT5 (bila dipakai) | Strategy Tester | Virtual/simulated | Historis | Bukan order demo; hanya pembagian periode historis |
| Demo Forward Testing | Akun demo MT5 | Demo nyata | Data/ikuti acuan | Rancangan; butuh izin terpisah |
| Akun REAL | Akun real | Real | — | Di luar pekerjaan; tanpa jalur |

“Forward test” di Strategy Tester bisa berarti forward split historis, bukan
order demo. Demo Forward Testing adalah eksekusi demo yang benar-benar masuk
akun demo. Keduanya wajib label dan laporan terpisah.

## 3. Mode dan gerbang akun

- Mode default: `OFF` / `READ_ONLY`. Tidak ada order, tidak ada koneksi eksekusi,
  tidak ada tombol aktif.
- Mode demo: `DEMO_FORWARD` eksplisit. Diperlukan konfigurasi eksplisit dan
  konfirmasi pemilik pada setiap sesi/job; tidak ada persisten diam-diam yang
  mengaktifkan mode.
- Sebelum order dan setelah reconnect/ulai, periksa:
  `AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO`.
  Bila nilainya tidak pasti, `-1`, REAL, atau berubah menjadi REAL: hentikan,
  jangan kirim order, dan catat alasan. Tidak ada fallback ke real.
- Pastikan terminal terhubung, simbol/account yang dipakai konsisten, dan
  session/job terikat ke akun demo yang sama. Jangan menggunakan terminal
  utama pengguna; siapkan terminal/session demo terpisah bila memungkinkan.
- Satu job aktif; PID/job milik aplikasi; Batalkan hanya target PID itu. Tidak
  menghentikan proses lain bernama `terminal64.exe`.

## 4. Modul eksekusi terpisah

- Buat modul/executor demo terpisah dari EA Strategy Tester dan dari monitor
  read-only. EA riset tidak boleh diubah menjadi EA live/demo.
- Preferred: executor demo eksplisit dengan mode `DEMO_FORWARD`, validasi akun,
  risiko, SL, dan logging; EA Strategy Tester tetap hanya untuk backtest.
- Jalur order hanya boleh ada di modul demo yang aktif oleh mode eksplisit.
  Mode default/off dan read-only tidak boleh punya pemanggil order.
- Pisahkan strategi/signal, risk engine, execution, dan logging. Risk engine
  independen dan tidak bisa dilewati oleh executor.
- Dry-run/shadow (opsional sebelum demo): merekam order yang disarankan tanpa
  mengirim, untuk memeriksa parsing/risk/log. Ini bukan order demo dan harus
  label jelas.

## 5. Risiko dan ukuran posisi

- Risiko per transaksi default: maksimum **0,5% equity** saat order dibuka.
  **0,75%** hanya bila secara eksplisit ditetapkan sebagai batas pilihan; tetap
  di bawah/according to kebijakan pemilik dan tidak boleh melebihi batas itu.
- Risiko terbuka gabungan: maksimum **1,5%**. Hitung SL/TP dan potensi kerugian,
  bukan hanya nominal lot.
- Batas rugi harian: **2%**. Drawdown akun: **8%**. Bila terlampaui/bersinggungan:
  hentikan entry baru, beri alarm, dan jangan otomatis menutup posisi kecuali
  pemilik mengizinkan perilaku itu secara terpisah. Emergency Stop menghentikan
  semua entri/order baru; penutupan posisi manual/berizin terpisah.
- Hitung volume dari jarak SL dan spesifikasi simbol/broker; bulatkan ke bawah
  sesuai aturan broker. Jika lot minimum melampaui anggaran risiko, **lewati**
  transaksi dan catat alasan (`BELOW_MIN_LOT` / `RISK_BELOW_MIN_LOT`), tanpa
  membulatkan naik.
- SL wajib pada setiap order. Tanpa SL yang valid, tidak ada order. TP sesuai
  aturan strategi; tidak ada order tanpa manajemen exit.
- Dilarang: martingale, grid tanpa batas, recovery, averaging, hedging terbatas
  tanpa kebijakan, dan penambahan posisi saat posisi terbuka.
- Semua perhitungan risiko memakai equity/ekuitas yang jelas dan timestamp;
  dokumentasikan asumsi leverage/margin/swap jika ada.

## 6. Logging dan audit

Catat minimal: waktu UTC, mode/session, akun (label tanpa kredensial), simbol,
magic, arah, alasan sinyal, pemeriksaan akun/risiko, lot diminta/isi, harga
request/fill, slippage/spread/komisi/swap, retcode broker, hasil order, dan
alasan skip. Gunakan request ID idempotent untuk mencegah order ganda. Simpan
di file/SQLite aplikasi, tanpa password/token/kredensial. Audit harus bisa
memisahkan backtest historis, forward split, dan demo forward.

## 7. Stop dan Emergency Stop

- Tombol **Stop**: hentikan entry/order baru dan order pending; posisi yang
  sudah terbuka dipertahankan sesuai kebijakan default, tanpa penutupan otomatis.
- Tombol **Emergency Stop**: hentikan semua aktivitas/entry baru; tidak menutup
  atau memodifikasi posisi secara otomatis kecuali pemilik memberi izin
  terpisah untuk perilaku itu. Beri status terlihat dan konfirmasi.
- Jangan menutup posisi otomatis hanya karena tombol ditekan kecuali perilaku
  itu secara eksplisit didefinisikan dan disetujui pemilik. Penutupan posisi
  otomatis hanya dengan persetujuan terpisah dari pemilik.
- Pastikan tombol berfungsi meski proses jalannya terganggu, dengan catatan
  state dan langkah manual berikutnya.

## 8. Validasi dan uji

Uji statis/integrasi (sebelum demo):

- Mode default off/read-only; mode tidak eksplisit/tidak valid -> tanpa order.
- Akun REAL/tidak pasti -> tanpa order dan alarm; demo -> lanjut ke cek risiko.
- Risiko per transaksi, open risk, rugi harian, dan drawdown dibatasi; skip bila
  lot minimum > anggaran; tanpa bulat naik.
- Setiap order punya SL; tanpa SL ditolak.
- Martingale/grid/recovery/averaging tidak ada di jalur eksekusi.
- Logging memuat field yang diminta; tanpa kredensial.
- Stop/Emergency Stop menghentikan entry baru tanpa menutup posisi otomatis
  (uji dengan posisi sintetis).
- Tidak ada tombol/konfigurasi/jalur REAL; static scan dan uji mode.
- Satu job/PID; cancel hanya PID aplikasi; tidak menyentuh proses lain.
- Laporan backtest dan demo terpisah; parser tidak mencampur metrik.

Uji integrasi demo hanya setelah backtest ditinjau dan pemilik memberi izin
terpisah. Gunakan akun demo terkendali, job kecil, dan kondisi likuiditas/atasan
yang jelas. Lindungi privasi data terminal/log.

## 9. Kriteria penerimaan dan pelaporan

- Backtest: laporan Strategy Tester nyata dari job terisolasi, dengan simbol/TF,
  rentang, model tick, deposit, input, jumlah trade, dan metrik; label
  “HISTORIS — BUKAN JAMINAN LIVE”.
- Demo: laporan/jejak order demo terpisah, dengan mode, akun demo, risiko, SL,
  biaya, dan hasil; label “DEMO FORWARD — BUKAN BUKSI LIVE/REAL”.
- Laporkan metrik dan keterbatasan: jumlah trade, drawdown, profit factor,
  Sharpe/ukuran lain, spread/komisi/swap/slippage, model tick, selisih demo,
  dan jumlah trade kecil/data pendek. Jangan menyebut “yakin profit”.
- Jangan otomatis memutuskan pindah ke real. Jika hasil kuat, sajikan bukti
  terbatas dan usulan evaluasi terpisah, bukan eksekusi otomatis.

## 10. Status saat ini dan keputusan terbuka

Saat ini: design only. Tidak ada executor demo, tombol, konfigurasi, atau jalur
order; backtest belum dijalankan; terminal/akun/order/data utama tidak disentuh.

Keputusan terbuka untuk pemilik (bila tahap demo dimulai):

- apakah 0,75% per transaksi dipakai sebagai batas pilihan dan kapan;
- simbol/timeframe/evensi dan durasi forward;
- perilaku Stop vs Emergency Stop terhadap posisi existing;
- penyimpanan log/retensi dan siapa yang dapat membaca;
- ambang evaluasi dan kriteria “selesai” tahap demo, tanpa jaminan profit.
