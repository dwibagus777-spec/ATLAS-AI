# ATLAS AI V1 — analisis read-only untuk MetaTrader 5 (Windows 11)

ATLAS AI V1 membaca harga dan candle dari terminal MetaTrader 5 yang sudah login,
menganalisisnya dengan aturan deterministik, menghitung perkiraan risiko/ukuran
lot sebagai simulasi, menyimpan hasil ke SQLite, dan menampilkan semuanya pada
dashboard lokal.

**V1 ini tidak mengirim order, tidak mengubah posisi, tidak menutup transaksi,
dan tidak ada trading otomatis.** Fitur tersebut bukan bagian dari V1 dan tidak
dirancang untuk diaktifkan dengan sekali klik. Strategi backtest hanya simulasi
Strategy Tester MT5 terisolasi; EA baseline hanya berjalan bila
`MQLInfoInteger(MQL_TESTER)` bernilai true dan tidak akan dihubungkan ke chart
live/akun demo atau real.

---

## 1. Status dan batasan

- Dibuat dan diuji di folder `C:\ATLAS AI`.
- 112 tes unit/integrasi lolos (`.venv/Scripts/python.exe -m pytest -q`).
- Strategy Lab / Backtest sekarang punya runner terisolasi, parser laporan HTML,
  penyimpanan SQLite, dan pembatalan PID. Namun mulai saat ini **tertanpa
  prasyarat isolasi/kompilasi/verifikasi launch**, sehingga tombol Mulai tidak
  aktif dan tidak ada proses/laporan yang dibuat. Runner hanya memulai bila ada
  instalasi terminal + data folder terisolasi, EA `.ex5` ter kompilasi, dan
  `ATLAS_RUNNER_LAUNCH_VERIFIED=1` setelah jalur launch diverifikasi.
- EA baseline risiko ada di `experts/ATLAS_EMA_Trend_Pullback_v0.mq5` dengan
  manifest `experts/ATLAS_EMA_Trend_Pullback_v0.rules.json`
  ("ATLAS EMA Trend Pullback v0 — Research Only"). Sumber EA memakai guard
  tester, satu posisi maksimum, SL 1,5×ATR, TP 2×risiko, risiko maksimal 0,5%,
  dan tanpa grid/recovery/martingale. **Belum ada `.ex5` ter kompilasi** dan
  belum ada backtest/laporan nyata; kompilasi CLI MetaEditor tidak menghasilkan
  artifact pada instalasi ini (lihat blok blocker di bagian Strategy Lab).
- Runner/parser/penyimpanan/pembatalan PID sudah diimplementasikan, tetapi mulai
  masih terblokir karena tidak ada instalasi terminal + data folder terisolasi,
  EA `.ex5` ter kompilasi, dan verifikasi jalur launch. Halaman/status menampilkan
  alasan dan langkah manual; tidak ada klaim kompilasi/backtest.
- Uji live demo terbaca pada terminal **demo** Exness (saldo/equity 100 USD): mode
  berjalan, 28 analisis per siklus (4 simbol x 7 timeframe), gate OK, tanpa
  posisi/order. Uji ini **bukan** backtest dan tidak menguji strategi ATLAS.
- Satu EA eksternal di terminal (`ScalperMaster_XAU_BTC`) terdeteksi, tetapi
  itu grid recovery 30–60 lapisan dengan multiplikator lot, tanpa manifest
  aturan, dan tanpa guard `MQLInfoInteger(MQL_TESTER)`; EA itu tidak dipakai
  sebagai strategi ATLAS dan tidak dijalankan.
- Uji live terbaca pada terminal **demo** Exness (saldo/equity 100 USD): mode
  berjalan, 28 analisis per siklus (4 simbol x 7 timeframe), gate OK, tanpa
  posisi/order.
- Data mock selalu diberi label `SIM`/banner SIMULASI dan tidak pernah dianggap
  data live.
- Koneksi ke akun real tidak dilakukan dan tidak diizinkan untuk V1.
- Analisis awal **bukan** sinyal trading tervalidasi, belum mempertimbangkan
  semua kondisi broker, dan belum terbukti menguntungkan.
- Target 30% per bulan bukan janji, bukan metrik berhasil, dan bukan alasan
  untuk menaikkan risiko.

---

## 2. Prasyarat

- Windows 11.
- Python 3.10+ (uji dengan 3.14.9).
- MetaTrader 5 terpasang, terminal dibuka, login ke akun **demo**, dan terminal
  telah menghubungkan server.
- Simbol yang dipakai tersedia (lihat bagian simbol di bawah).
- Tidak diperlukan password/token: aplikasi memakai sesi terminal yang sudah
  login. Jika terminal belum login, aplikasi berhenti dengan pesan kesalahan,
  bukan meminta kredensial.

---

## 3. Instalasi

Jika `.venv` sudah ada (sudah dibuat selama pengerjaan), lewati langkah 1–2.

```bat
cd C:\ATLAS AI
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` hanya memuat `MetaTrader5==5.0.6231` (dan dependensi numpy
yang dibawa paket tersebut). Tidak ada LLM atau layanan berjalan.

---

## 4. Menjalankan

### Dashboard + pemantauan

```bat
cd C:\ATLAS AI
.venv\Scripts\python.exe run.py serve
```

Buka `http://127.0.0.1:8765`, lalu tekan **Mulai (START)**. Dashboard hanya
bind ke loopback; jangan dibuka ke jaringan LAN.

Atau klik `run_dashboard.bat` (opsional; tidak memasang paket otomatis).

Untuk langsung memulai tanpa mengklik:

```bat
.venv\Scripts\python.exe run.py serve --auto-start
```

### Pratinjau tanpa terminal MT5 (data sintetis)

```bat
.venv\Scripts\python.exe run.py serve --backend mock --auto-start
```

Ini hanya untuk melihat UI/logika. Selalu ada banner `MODE SIMULASI` dan label
`SIM` pada baris data. Jangan menyebut hasil ini sebagai data live atau sinyal.

### Perintah lain

```bat
REM Periksa terminal/akun dan status demo (tanpa login)
.venv\Scripts\python.exe run.py demo-check

REM Analisis sekali pakai, simpan ke SQLite
.venv\Scripts\python.exe run.py analyze --symbol EURUSD --timeframe H1

REM Semua simbol/timeframe
.venv\Scripts\python.exe run.py analyze

REM Ringkasan konfigurasi + data tersimpan
.venv\Scripts\python.exe run.py status

REM Pemantauan console tanpa dashboard
.venv\Scripts\python.exe run.py monitor

REM Buat/schema SQLite
.venv\Scripts\python.exe run.py init-db
```

`--backend mock` dapat dipasang setelah subperintah, contoh:
`run.py analyze --backend mock`.

---

## 5. Koneksi, demo, dan simbol

- Koneksi memakai terminal yang sudah login. Aplikasi tidak meminta nomor akun,
  password, atau token.
- Setiap siklus memastikan akun demo (`trade_mode = DEMO`). Jika bukan demo atau
  status tidak dapat dipastikan, pemantauan masuk Emergency Stop dan tidak ada
  analisis baru.
- Simbol disesuaikan dengan broker: nama persis dicoba dulu, lalu alias yang
  diketahui (`EURUSD -> EURUSDm`, `GBPUSD -> GBPUSDm`, `USDJPY -> USDJPYm`,
  `XAUUSD -> XAUUSDm` atau `XAUUSD247m`). Dashboard/analisis menampilkan nama
  simbol **aktual** yang dibaca, bukan nama yang ditebak.
- Data candle diambil untuk M1, M5, M15, M30, H1, H4, D1. Internal memakai enum
  SDK yang benar untuk H1/H4/D1 (bukan asumsi detik).
- Jika simbol belum tersedia atau candle kosong, baris dilaporkan dilewati dengan
  alasan di audit; aplikasi tidak memakai data palsu.

---

## 6. Analisis (deterministik, tanpa LLM)

Bahan: EMA 20/50, RSI 14, ATR 14, SMA20, dan pola candle sederhana (doji, hammer,
shooting star, bullish/bearish engulfing) pada setiap simbol/timeframe.

- Skor tren: harga vs EMA cepat, EMA cepat vs lambat, kemiringan EMA cepat.
- Skor momentum: RSI dibanding 50, harga vs SMA20 dalam satuan ATR.
- Skor candle: rata-rata arah pola pada candle terakhir.
- Skor gabungan: `0.45*trend + 0.35*momentum + 0.20*candle`, dibatasi -1..1.
- Confidence: HIGH/MEDIUM/LOW berdasarkan kekuatan skor dan kesepakatan komponen.
- Kategori: `PILIHAN` bila skor kuat, confidence HIGH, dan volatilitas bukan HIGH;
  selain itu `NORMAL`.
- Volatilitas: ATR terkini dibanding median ATR 100 candle terakhir (LOW/NORMAL/HIGH).

Ini adalah rangkuman aturan yang transparan, bukan probabilitas atau prediksi.
Setiap hasil menyimpan indikator, pola, alasan, dan keterbatasan.

---

## 7. Risiko dan ukuran lot (simulasi)

Batas eksperimen V1 (default):

| Batas | Nilai |
|---|---|
| Risiko normal per transaksi | 0.5% |
| Risiko peluang pilihan | 0.75% |
| Total risiko terbuka | 1.5% |
| Rugi harian | 2% |
| Drawdown | 8% |

Cara kerja:

1. Entry acuan = tengah bid/ask; stop acuan = entry - (ATR x 2) pada
   timeframe analisis. Contoh ini arah beli; karena jarak stop sama, ukuran lot
   tidak bergantung arah.
2. Nilai per titik per lot dihitung dari `tick_value`, `tick_size`, dan
   `contract_size` simbol. Jika salah satunya hilang/meragukan, hasil
   `NOT_COMPUTABLE` — tidak ada tebakan.
3. Anggaran risiko = ekuitas x persentase kategori. Lot = anggaran / kerugian per
   lot, **dipbulatkan ke bawah** sesuai volume step.
4. Jika hasil lebih kecil dari lot minimum, status `BELOW_MIN_LOT` dan lot tidak
   diisi. Tidak ada bulat ke atas, karena itu akan melampaui batas risiko.
5. Jika jarak stop lebih dekat dari minimum broker (`trade_stops_level`), status
   `STOP_TOO_CLOSE` dan lot tidak dihitung.
6. Gate memeriksa risiko terbuka dari posisi (hanya jika ada SL), rugi harian
   dari deal closing hari UTC (profit + commission + swap), dan drawdown dari
   puncak ekuitas tersimpan. Data tidak lengkap menghasilkan `UNKNOWN`/fail-closed,
   bukan asumsi aman.

Catatan: ini perkiraan untuk perencanaan. Spread, slippage, komisi, swap, dan
ketersediaan margin tidak dimodelkan sepenuhnya; V1 tidak mengeksekusi order.
Gate tidak berarti "izin trading" — V1 sama sekali tidak membuka transaksi.

---

## 8. Simpanan, audit, dan keamanan

SQLite di `data/atlas.sqlite3` (dibuat otomatis) memuat:

- `candles` — data candle yang dipakai (deduplikat per simbol/TF/waktu).
- `analyses` — hasil analisis, indikator, pola, alasan, keterbatasan, dan flag
  `simulation` (1 = data sintetis).
- `risk_calculations` — input dan hasil perhitungan lot/status/alasan.
- `equity_snapshots` — ekuitas untuk drawdown.
- `audit_log` — peristiwa/kontrol dengan timestamp, simbol/TF, dan detail.
- `commands` — START/STOP/PAUSE/EMERGENCY dan alasan penolakan.

Audit tidak mencatat nomor akun, password, atau token. Kredensial tidak pernah
diminta/disimpan. `config.local.toml` diabaikan Git; `config.example.toml`
memuat contoh tanpa rahasia.

Read-only dijamin dua lapis:

1. Klien hanya memanggil fungsi baca yang diizinkan
   (`initialize`, `account_info`, `symbol_info`, `symbol_select`,
   `symbol_info_tick`, `copy_rates_from_pos`, `positions_get`,
   `history_deals_get`, `shutdown`). Akses fungsi lain langsung gagal
   (`ReadOnlyViolation`).
2. Tes AST memastikan tidak ada pemanggilan `order_send`, `order_check`,
   `trade_request`, `position_close`, `positions_close`, `position_modify`,
   `order_modify`, atau setara di kode.

Dashboard diikat ke `127.0.0.1` dan tanpa autentikasi; jangan jadikan port ini
terbuka ke internet/LAN.

---

## 9. Uji

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Yang dicakup: analisis deterministik dan pola candle, pembulatan lot ke bawah,
`BELOW_MIN_LOT` tanpa bulat naik, data simbol hilang, stop terlalu dekat, gate
OK/WARNING/BLOCKED/UNKNOWN, risiko posisi terbuka, SQLite/dedup, validasi
konfigurasi, mesin state (START/STOP/PAUSE/EMERGENCY dan penolakan START saat
Emergency), dashboard API end-to-end (mock), wiring koneksi per siklus, serta
jaminan read-only (AST + proxy), serta Strategy Lab: pemindaian EA,
  validasi konfigurasi, runner terisolasi/block sebelum Popen, blokir job
  ganda, pembatalan hanya PID aplikasi, parser laporan HTML yang tidak menebak
  metrik, tes safety statis (guard tester/manifest/tanpa grid), roundtrip SQLite tanpa kredensial, dan sintaks
  JavaScript halaman, dan katalog riset (validasi lisensi/risiko, penolakan
  tanpa bukti backtest untuk status "tested", dan endpoint read-only `/api/lab/research`).

Hasil saat pengerjaan: **112 tes lolos** (termasuk 7 tes katalog AI/prototipe dan 6 tes batas tahap: tiga tahap, DEMO_FORWARD/default off, akun demo, risiko/SL/logging, stop tanpa penutupan otomatis, dan blokir jalur order).

---

## 10. Verifikasi live yang sudah dilakukan

Pada terminal demo Exness (`Exness-MT5Trial14`, saldo/equity 100 USD):

- `demo-check`: mode DEMO, bukan simulasi.
- `serve --auto-start`: state RUNNING, connected true, 28 analisis/cycle dan 0
  dilewati pada siklus pertama, gate OK, open risk lengkap (tanpa posisi).
- Contoh hasil: `USDJPYm M1` OK 0.01 lot/≈0.33 USD (0.331%); `GBPUSDm M1`
  PILIHAN 0.01 lot/≈0.58 USD (0.58%, di dalam 0.75%); `EURUSDm M1` NORMAL
  0.01 lot/≈0.44 USD; `XAUUSDm D1` `BELOW_MIN_LOT` (hitungan ≈0.000051 lot,
  tidak dibulatkan ke 0.01).
- Tidak ada order/posisi yang dibuat; aplikasi hanya membaca.
- Simbol aktual yang terbaca: `EURUSDm`, `GBPUSDm`, `USDJPYm`, `XAUUSDm`
  (server demo ini memakai suffix `m`).

Angka lot bergantung pada ekuitas dan kondisi saat itu; di akun lain hasilnya
berbeda.

---

## 11. Yang belum selesai / tahap berikutnya

- Verifikasi lintus broker/terminal lain (nama simbol, spread, stop level, aturan
  volume) dan penyesuaian alias bila berbeda.
- Perhitungan margin dan aturan eksekusi broker belum divalidasi.
- Tanpa order/eksekusi live dan tanpa akun real. EA/manifest risiko ada
  (sumber EA saja, belum `.ex5`); runner, parser, penyimpanan, dan pembatalan PID
  sudah diimplementasikan, tetapi mulai terblokir karena tidak ada instalasi
  terminal + data folder terisolasi, EA ter kompilasi, dan verifikasi jalur
  launch. Tidak ada backtest/laporan/proses nyata; terminal utama tidak diubah.
  Kalender berita, crypto, dan optimasi massal/agen jaringan tidak dimasukkan
  (sesuai batasan V1).
- Retensi data/perpangkatan DB, multi-terminal, dan notifikasi eksternal belum
  dibuat.
- Bila tahap eksekusi nanti diminta, itu pekerjaan terpisah dengan desain,
  validasi paper/demo, dan persetujuan risiko eksplisit; V1 tetap read-only.

---

## 12. Troubleshooting singkat

- **"Terminal belum login atau akun tidak dapat dibaca"**: buka/login terminal
  demo, pastikan satu terminal aktif, lalu jalankan ulang. Aplikasi tidak
  meminta password.
- **"Tidak ada candle"**: simbol mungkin belum ada di Market Watch atau terminal
  belum memiliki data. Aplikasi mencoba memilih simbol, tetapi kadang perlu
  penambahan simbol manual di terminal.
- **`BELOW_MIN_LOT`**: normal pada akun kecil/stop jauh; aplikasi sengaja tidak
  memaksa lot minimum (yang akan melewati batas risiko).
- **`NOT_COMPUTABLE`**: data simbol tidak lengkap/meragukan (tick size/value,
  contract, volume). Tidak ada tebakan.
- **Port 8765 dipakai**: ubah `dashboard.port` di `config.local.toml`.
- **Dashboard kosong**: pastikan pemantauan START dan data live/mock tersedia;
  lihat kartu kesalahan dan `logs/atlas.log`.

---

## 13. Peta file

```
run.py                     entry CLI (serve/monitor/analyze/status/demo-check/init-db)
run_dashboard.bat          pembuka dashboard (tidak memasang paket)
config.example.toml        contoh konfigurasi tanpa rahasia
config.local.toml          konfigurasi lokal (diabaikan Git)
atlas/config.py            load + validasi konfigurasi
atlas/mt5_client.py        klien read-only, gerbang demo, resolusi simbol, proxy allowlist
atlas/analysis.py          indikator & analisis deterministik
atlas/risk.py              lot simulasi, risiko posisi terbuka, gate
atlas/storage.py           SQLite schema & query
atlas/engine.py            satu siklus pemantauan
atlas/monitor.py           state Start/Stop/Pause/Emergency + loop
atlas/dashboard.py         HTTP loopback + halaman/API (termasuk /lab dan /lab/research)
atlas/strategy_lab.py      inspeksi EA/aturan, validasi, parser laporan, status blokir
atlas/backtest_runner.py   runner terisolasi, log file, SQLite, PID, laporan unik
atlas/research_catalog.py  baca/validasi katalog riset read-only (tanpa order)
tests/                     112 tes unit/integrasi
tests/test_ai_research.py   7 tes katalog AI 28 repo, split/no-lookahead/no-leakage/metadata/no order
research/ai_strategy_catalog.json + .md  skriniring 28 repo AI/ML/MT5 (read-only, diabaikan upstream clones)
research/ai_prototype/      prototipe riset offline (logistic vs EMA/no-trade; tanpa order) + output diabaikan Git
docs/testing_phases.md       addendum prompt: batas backtest vs demo forward
docs/demo_forward_testing_design.md  rancangan demo (belum diimplementasikan)
tests/test_testing_phases.py 6 tes batas tahap, order path, guard EA, status
pytest.ini                  batasi pytest ke tests/ (tidak mengklaim test repo upstream)
tests/test_strategy_lab.py 12 tes modul Strategy Lab + parser/validasi
tests/test_dashboard_lab.py 3 tes dashboard Strategy Lab
tests/test_research_catalog.py tes katalog riset, penolakan lisensi/risiko, API read-only
tests/test_kestrel_adaptation.py 9 tes regresi adaptasi Kestrel (closed-bar, lot min, guard, cap)
tests/test_backtest_runner.py tes runner/parser/PID/cleanup/storage
tests/test_safety_static.py tes safety statis EA/manifest/order/grid
experts/ATLAS_EMA_Trend_Pullback_v0.mq5 + .rules.json  EA risiko source + manifest (belum .ex5)
experts/ATLAS_KestrelEmaCross_v0.mq5 + .rules.json + .LICENSE  adaptasi Kestrel riset (belum .ex5)
research/strategy_catalog.json + .md  katalog audit repo open-source (read-only, diabaikan upstream clones)
research/upstream/         clone dangkal kandidat riset (diabaikan Git, tidak bagian runtime)
.mt5-tester/               runtime isolasi runner (opsional, diabaikan Git)
data/, logs/               runtime (diabaikan Git, dibuat otomatis)
.venv/                     environment proyek (diabaikan Git)
```

`.gitignore` sudah menyingkirkan `.venv/`, `data/`, `logs/`, database,
`config.local.toml`, `research/upstream/`, `.mt5-tester/`, laporan/ex5, dan
cache. Folder `skills/` yang ada sebelumnya dibiarkan utuh.

---

## 14. Strategy Lab / Backtest (status: dibatalkan/diinspeksi)

### 14.1 Temuan inspeksi

- MT5: `C:\Program Files\MetaTrader 5\terminal64.exe`, versi `5.0.0.6230`
  (MetaQuotes Ltd.). Terminal berjalan pada saat inspeksi (PID 3480) dengan
  data folder `C:\Users\INSPEKSIKOTA\AppData\Roaming\MetaQuotes\Terminal\
  D0E8209F77C8CF37AD8BF550E51FF075`.
- EA yang ditemukan: `ScalperMaster_XAU_BTC` (`.mq5` + `.ex5`) di folder
  `MQL5\Experts` terminal, **bukan** di proyek ATLAS. Sumbernya V37 "smart
  recovery grid": `MaxLayers` default 30 (file `.set` lama memakai 60),
  `Mult_Aggressive` 1.4 / `Mult_Conservative` 1.1, `MaxLotSize` 5.0,
  `TakeProfit` 500 global, `MaxDrawdownPct` 40 stop disaster. Entry memakai
  SL=0/TP=0; keluar yang terlihat adalah TP global dan stop disaster 40%, bukan
  SL per posisi. Ada `m_trade.Buy/Sell` dan `PositionClose`; tidak ada guard
  `MQLInfoInteger(MQL_TESTER)`. File `.set` lama memakai 60 lapisan, multiplier
  1.4, dan TP 475.
- EA/aturan risiko ATLAS ada di proyek:
  `experts/ATLAS_EMA_Trend_Pullback_v0.mq5` +
  `experts/ATLAS_EMA_Trend_Pullback_v0.rules.json`
  ("ATLAS EMA Trend Pullback v0 — Research Only"; guard tester, EMA20/50/RSI14/ATR14,
  SL 1,5×ATR, TP 2×risiko, risiko maksimal 0,5%, satu posisi, tanpa grid/recovery).
  **Belum ada `.ex5` ter kompilasi** dan belum ada laporan MT5. ScalperMaster tetap
  grid recovery eksternal dan tidak dipakai. Ada cache tester `.tst` lama dan
  banyak profil tester, tetapi tidak ada laporan yang dihapus atau ditimpa. Data
  folder terminal memuat beberapa basis akun (termasuk basis live/Monex-Live 2);
  tidak diubah dan tidak dipakai.
- EA `.ex5` ter kompilasi + manifest valid masih diperlukan untuk mulai;
  sumber/manifest risiko sudah ada. EA grid eksternal tidak otomatis dipakai
  dan tidak dijalankan.

### 14.2 Yang ditambahkan

- Halaman `/lab` dan tautan "Strategy Lab / Backtest" di dashboard: status,
  daftar EA, aturan yang dibutuhkan, prasyarat, formulir yang diperiksa, job/
  pembatalan, hasil/parser, dan label riset.
- `atlas/backtest_runner.py`: runner terisolasi (data folder/terminal khusus),
  validasi konfigurasi, satu job/PID, log file, nama unik config/log/report,
  penyimpanan SQLite, dan parser laporan yang hanya melaporkan metrik dari report
  job tersebut. `/api/lab/run` hanya memulai bila semua prasyarat lolos; jika
  tidak, mengembalikan 409 tanpa `Popen`. `/api/lab/cancel` hanya membatalkan
  PID job milik aplikasi.
- `/api/lab` (status/inspeksi), `/api/lab/run`, dan `/api/lab/cancel`; setiap
  percobaan/block ditulis ke audit tanpa kredensial.
- `atlas/strategy_lab.py`: memindai `.mq5/.ex5` di proyek dan `MQL5\Experts`
  terminal, menggabungkan sumber/kompilasi per nama, membaca manifest aturan,
  memvalidasi konfigurasi, menilai kesiapan, mem-parse laporan HTML (tanpa
  menebak metrik), dan menolak pembatalan tanpa job. Modul ini tidak membuka
  terminal, memulai proses, memanggil order, atau menyimpan kredensial.
- Tes: 12 tes modul + 3 tes dashboard + tes runner (blokir/PID/cleanup/parser/storage) +
  tes safety statis + 9 tes regresi adaptasi Kestrel + 7 tes riset AI/prototipe;
  total 112 tes lolos.

### 14.3 Cara membuka

1. Jalankan dashboard (mode live read-only atau mock).
2. Buka `http://127.0.0.1:8765/lab` atau klik "Strategy Lab / Backtest".
3. Isi formulir, lalu tekan "Periksa kesiapan (tidak menjalankan)". Periksa
   menampilkan ringkasan konfigurasi, prasyarat runner/terminal/data, dan status
   EA/manifest/input; tidak memulai tester.
4. Tombol "Mulai backtest" hanya aktif bila runner siap, EA `.ex5` ter kompilasi,
   manifest/input valid, dan konfigurasi lolos validasi. Bila belum, alasan dan
   langkah manual ditampilkan; tombol Mulai/Batalkan tidak aktif dan tidak ada
   job/proses. "Batalkan job" hanya berpengaruh pada PID job yang dibuat aplikasi
   dan hanya saat job aktif.

Bila runner otomatis tidak aman/terverifikasi, jalankan manual: kompilasi EA di
MetaEditor (tanpa menempelkan EA ke chart live), siapkan terminal/tester terpisah
atau jalankan Strategy Tester manual dengan konfigurasi yang ditampilkan, pastikan
data EURUSDm/H1 tiga tahun dan model tick yang dipilih tersedia, lalu salin laporan
ke folder run aplikasi atau tambahkan path laporan pada halaman. Jangan mengubah
terminal utama/login/data folder dan jangan memakai EA grid eksternal.

### 14.4 Prasyarat dan aturan yang masih dibutuhkan

- EA `.ex5`/`.mq5` yang benar-benar ada dan dapat diterima, plus manifest
  eksplisit untuk: entry, exit, stop loss, take profit, ukuran posisi, biaya
  transaksi, dan aturan posisi berulang/grid/recovery (maksimum lapisan,
  multiplikator, saat berhenti). Sumber EA/manifest risiko sudah ada, tetapi
  `.ex5` belum ada.
- Untuk mulai: instalasi terminal + data folder terisolasi, jalur launch diverifikasi,
  EA `.ex5` ter kompilasi, manifest/input valid, rentang tanggal/model tick/deposit
  terlihat sebelum start, dan satu job/PID milik aplikasi. Runner menolak bila
  isolasi/launch tidak terverifikasi; tidak memakai terminal utama/PID lain.
- Data historis/tick yang cukup untuk simbol/timeframe/rentang; Strategy Tester
  MT5; laporan MT5 yang benar-benar dihasilkan; jalur proses tester terpisah
  yang aman (bukan terminal live milik pengguna). Jika real tick tidak tersedia,
  pilihan fallback ditampilkan eksplisit; model tidak diganti diam-diam.
  Default: tiga tahun historis yang tersedia, real ticks bila tersedia, deposit
  USD 100, forward 1/3 bila didukung, tanpa optimasi.
- Kredensial tidak disimpan; sesi demo/tester disiapkan oleh pengguna di
  terminal terpisah. Untuk EA grid/recovery, batas risiko dan persetujuan
  eksplisit wajib ada.
- Validator menolak tanggal tidak valid/rentang > 5 tahun, deposit <= 0 atau
  > 10 juta, simbol/format/mata uang/model/forward yang salah, optimasi
  massal, parameter nested/terlalu banyak, dan EA di luar daftar yang ditemukan.

### 14.5 Validasi dan hasil

- 112 tes lolos, termasuk pemindaian EA, manifest lengkap/tidak lengkap,
  validasi konfigurasi, runner terisolasi/block sebelum `Popen`, blokir job
  ganda, pembatalan hanya PID aplikasi, parser laporan HTML yang tidak menebak
  metrik, tes safety statis (guard tester/manifest/tanpa grid), katalog riset
  (lisensi/risiko, penolakan status "tested" tanpa bukti, endpoint read-only),
  9 tes regresi adaptasi Kestrel (closed-bar, skip lot minimum, guard tester,
  cap 0,5%), 7 tes katalog AI/prototipe (28 repo, 8 clone, split kronologis,
  no-lookahead, no test leakage, metadata biaya/order), roundtrip SQLite tanpa
  kredensial, dan sintaks JavaScript halaman.
- Uji dashboard/status: `/lab` 200; `/api/lab` `runner_enabled=true` tetapi
  `runner_ready=false` dengan alasan isolasi/kompilasi/launch saat ini;
  `/api/lab/run` 409 tanpa `Popen` (mis. `EA_NOT_COMPILED`,
  `ISOLATION_NOT_READY`, `LAUNCH_PATH_UNVERIFIED`) dan `/api/lab/cancel`
  409 `NO_ACTIVE_JOB`. Audit mencatat peristiwa block/start tanpa kredensial,
  termasuk field konfigurasi dan hash untuk jejak reproduksi (meski tidak ada
  run).
- Tidak ada backtest yang dijalankan, tidak ada laporan, tidak ada job/proses,
  tidak ada order, dan terminal/akun/konfigurasi/data tidak diubah.

### 14.6 Batasan

- Runner, parser laporan HTML, penyimpanan SQLite, dan pembatalan berbasis PID
  sudah diimplementasikan, tetapi mulai masih terblokir karena prasyarat
  isolasi/kompilasi/launch belum terpenuhi. Desain terpisah ada di
  `atlas/backtest_runner.py` (terminal/data khusus, registrasi PID aplikasi,
  parser laporan terverifikasi, dan pembatalan hanya PID itu).
- Tanpa optimasi massal, agen cloud/jaringan, atau jalannya otomatis.
- Grid/recovery eksternal tidak dipakai karena bukan strategi ATLAS dan aturan/
  batas risikonya belum dinyatakan dalam manifest; EA tanpa guard live tidak
  digunakan.
- Tidak ada klaim kompilasi/backtest/live; hasil historis bukan jaminan hasil
  live. Sumber EA/manifest ada, tetapi `.ex5` dan laporan nyata belum ada.

### 14.7 Katalog riset strategi open-source (read-only)

- `research/strategy_catalog.json` + `research/strategy_catalog.md`: memuat
  maksimal tiga kandidat (dua yang diuji), dengan URL, commit SHA, tanggal
  audit, lisensi, bahasa, dependensi, strategi, instrumen/TF, aturan entry/
  exit/SL/TP, temuan risiko, keputusan accept/reject, dan bloker.
- `/lab/research` dan `/api/lab/research`: menampilkan katalog read-only.
  `live_enabled` selalu false; tidak ada tombol order, tidak ada integrasi ke
  monitor, dan tidak ada jalur order dari dashboard/modul katalog.
- Keputusan: `kestrelquant/mt5-ea-framework` = accept sebagai basis adaptasi
  riset (status adapted; adaptasi ATLAS ada, belum dikompilasi/dijalankan),
  dengan temuan F1-F4 yang diperbaiki di adaptasi. `geraked/metatrader5` = reject (grid/martingale/recovery/
  averaging, volume multiplier, max level 20, SL/TP bisa diabaikan, 56 biner
  `.ex5`).
- Klaim lisensi: MIT keduanya, diverifikasi dari berkas `LICENSE` pada commit
  yang diambil. Atribusi dan notice hak cipta wajib dipertahankan bila ada
  adaptasi material. Bintang/README/video tidak dianggap bukti strategi.
- Clone kandidat hanya di `research/upstream/` (depth 1, tanpa eksekusi kode/
  build/submodule) dan diabaikan Git. Kode eksternal tidak disalin ke runtime
  ATLAS, tidak dipasang di live, dan tidak dijalankan.
- Status kandidat: kestrelquant = **adapted** (adaptasi ATLAS ada, belum
  dikompilasi/dijalankan); geraked/metatrader5 = **audited** dan reject.
  Tidak ada kandidat berstatus "compiled" atau "tested".
- Adaptasi ATLAS: `experts/ATLAS_KestrelEmaCross_v0.mq5` +
  `.rules.json` + `.LICENSE`. Perbaikan: F1 closed-bar (shift 1/2, indeks 0
  tidak dipakai), F2 lot minimum dilewati tanpa bulat naik (`SKIP_BELOW_MIN_LOT`),
  F3 guard `#property tester_only` + `MQLInfoInteger(MQL_TESTER)`, F4 cap
  0,5% di kode dan manifest (`RISK_CAP_PERCENT`, `InpRiskPercent > cap` ditolak).
  SL 2xATR dan TP 2R eksplisit; satu posisi per simbol+magic; tanpa grid/
  martingale/recovery/averaging/tambahan posisi.
- Tes: 9 tes regresi baru (statis MQL5 + model Python) dan total 112 lolos.
  Ini **bukan** bukti kompilasi atau backtest MQL5; MQL5 belum dieksekusi.
- Kompilasi: `not_verified` (lingkungan terisolasi tidak ada; MetaEditor
  /compile menuntut sumber di dalam data folder terminal yang tidak boleh
  disentuh). Backtest: `not_run` (runner belum siap). Tidak ada `.ex5` dan
  tidak ada laporan.
- Katalog memuat blok `atlas_adaptation` dengan path, fix, tes, compile,
  backtest, dan `ready_for_tester=false`; `/lab/research` menampilkan status
  tersebut. Kode eksternal tidak disalin ke runtime; adaptasi hanya file EA
  terpisah dengan lisensi/atribusi MIT.

---

## 15. Riset banyak repo AI/ML dan prototipe offline

### 15.1 Cakupan dan keputusan

Prompt ini diperluas dari dua kandidat MQL5 menjadi skrining banyak repo publik:
FinRL/FinRL-Trading (RL/backtest/broker execution), Lean (platform backtest),
MT5-PY-AI-Tbot (Python/ONNX + MT5), XAUUSD_AIRoom (multi-agent live MT5),
kestrelquant/geraked (MQL5), serta kandidat RL/backtesting/quantum lain.

Hasil skrining (detail di `research/ai_strategy_survey.md` dan metadata di
`research/ai_strategy_catalog.json`):

- **28 repo ditemukan**, **8 di-clone shallow** ke `research/upstream_ai/` (diabaikan Git).
- **12 diaudit**: 8 audit kode, 2 audit README/metadata, 2 audit prior (Kestrel/Geraked).
- **5 diterima sebagai rujukan riset**: FinRL, TradingGym, TorchTrade,
  QLearning_Trading, qstrader.
- **15 ditolak** untuk adaptasi: FinRL-Trading dan MT5-PY-AI-Tbot (jalankan order
  langsung/risiko tidak sesuai), KAISBHIR (EA order + setup.bat, tanpa SL/TP di
  jalur ONNX), XAUUSD_AIRoom (tanpa lisensi, live/multi-agent), Geraked
  (grid/martingale/recovery/averaging), dua repo GPL-3.0, dan sembilan repo
  tanpa lisensi (termasuk XAUUSD_AIRoom).
- **1 reference-only**: Lean (platform backtest luas, terlalu berat untuk prototipe ringan).
- **1 adaptasi existing**: kestrelquant (adaptasi ATLAS F1-F4 sudah ada).
- **6 ditemukan tapi tidak dipilih**: TensorTrade, TradeMaster, HFTFramework,
  Trading-Gym (dimlebowski), deep-trading-agent, gym-trading — berat/tumpang
  tindih/niche.

Aturan: tidak menjalankan kode/installer/notebook/binary/submodule repo luar;
hanya membaca dan mengkloning statis. GPL/ tanpa lisensi tidak diadaptasi.
Kredensial, data terminal, log, database, `.ex5`, model, dan clone tidak diunggah
ke repo publik. Bintang/README bukan bukti profit.

### 15.2 Prototipe AI offline

- `research/ai_prototype/prototype.py`: logistic regression (fitur return, jarak
  EMA20/EMA50/ATR, RSI, ATR/harga) untuk target `close[i+1] > close[i]`, dibandingkan
  dengan baseline EMA v0 long/flat dan benchmark no-trade.
- Split kronologis 60/20/20; ambang dipilih pada validation; test disentuh sekali.
- Fitur hanya memakai candle sampai `i`; target memakai `i+1`; scaler/fit hanya train.
- Data: `data/atlas.sqlite3`, `EURUSDm M30`, 508 bar / 457 sampel (sekitar
  2026-11-27 s/d 2026-12-11), bukan tiga tahun.
- Hasil corak: akurasi test logistic 0.500; net return +0.0477% dengan 27 trade
  dan max drawdown -0.59%; EMA v0 -0.8834% dengan 13 trade; no-trade 0%.
  Ini **bukan** bukti keunggulan/keuntungan; sampel sangat pendek dan
  spread/komisi/swap/slippage tidak ada (`result_complete=false`, `order_path=none`).
- Bukan EA, tidak ada fungsi order, tidak ada MT5/live path, dan tidak menulis
  database. Output JSON di `research/ai_prototype/output/` (diabaikan Git).
- Cara menjalankan: lihat `research/ai_prototype/README.md`; contoh perintah
  memakai `.venv/Scripts/python.exe research/ai_prototype/prototype.py ...`.

### 15.3 Tes dan batas

- `tests/test_ai_research.py` berisi 7 tes: konsistensi katalog/lisensi/keputusan,
  split kronologis, no-lookahead, no test leakage, metadata biaya/limit tanpa
  order, pemblokiran jalur order, dan ketracker clone/biner/runtime.
- Seluruh suite: **112 tes lolos** (6 subtest) dengan
  `.venv/Scripts/python.exe -m pytest -q`.
- MQL5 **belum dikompilasi** dan MT5 Strategy Tester **belum dijalankan**; runner
  masih terblokir tanpa terminal/data isolasi, `.ex5`, dan verifikasi launch.
  Terminal utama, akun, order, data folder, dan proses pengguna tidak disentuh.
- Tidak ada optimasi berulang, agen cloud, unduhan data besar, atau jalur order.
- Banyak kode AI open-source tidak otomatis meningkatkan kecerdasan/performa
  ATLAS. Yang dihitung adalah pemahaman ide, lisensi, audit, data/biaya yang
  jujur, dan tidak ada jalur ke akun real.

---

## 16. Tahap pengujian: backtest vs demo forward

- Addendum prompt: `docs/testing_phases.md`. Rancangan demo terpisah:
  `docs/demo_forward_testing_design.md`.
- **Backtest historis** hanya boleh di Strategy Tester terisolasi dengan transaksi
  virtual data historis; jangan mengirim order ke akun demo yang sedang login.
  EA `ATLAS_EMA_Trend_Pullback_v0` dan `ATLAS_KestrelEmaCross_v0` tetap khusus
  tester dengan guard `MQL_TESTER`/`#property tester_only`; jangan dilemahkan.
- **Forward split MT5** (bila dipakai) tetap simulasi historis, bukan order demo.
  “Forward test” di tester tidak boleh dicampur dengan Demo Forward Testing.
- **Demo Forward Testing** adalah tahap terpisah, belum diaktifkan. Mode default
  tetap mati/read-only; bila dikecualikan pemilik, wajib `DEMO_FORWARD` eksplisit
  dan `AccountInfoInteger(ACCOUNT_TRADE_MODE) == ACCOUNT_TRADE_MODE_DEMO`.
  Bila tipe akun tidak pasti/REAL, hentikan tanpa order. Gunakan modul/EA eksekusi
  demo terpisah, bukan EA riset yang diubah menjadi live. Batas: 0,5% per transaksi
  default (0,75% hanya bila eksplisit sebagai batas pilihan), open risk 1,5%, rugi
  harian 2%, drawdown 8%; lewati bila lot minimum melampaui risiko; tanpa
  martingale/grid tanpa batas/recovery/averaging; SL wajib; catat sinyal, risiko,
  request, hasil, dan biaya; Stop/Emergency Stop tidak menutup posisi otomatis
  kecuali pemilik memberi persetujuan terpisah. Tanpa jalur ke akun REAL.
- **Status sekarang:** backtest belum dijalankan. Tidak ada `.ex5`, tidak ada
  `.mt5-tester/terminal`/`data` isolasi, `ATLAS_RUNNER_LAUNCH_VERIFIED` belum
  diset, dan tidak ada proses terminal. Runner tetap blokir. Demo: rancangan
  saja; belum ada modul, tombol, konfigurasi, atau jalur order demo. Tidak ada
  order demo/real dan terminal/akun/data utama tidak disentuh.
- Demo hanya boleh dimulai setelah backtest ditinjau dan pemilik memberi izin
  terpisah. Implementasi demo harus punya mode default off, pemeriksaan akun,
  risk engine independen, logging lengkap, dan uji bahwa Stop/Emergency Stop
  tidak menutup posisi otomatis. Jangan menyatakan “yakin profit”.
- Tes: **112 lolos** (6 subtest), termasuk `tests/test_testing_phases.py` yang
  menguji tiga tahap, `DEMO_FORWARD`/default off, pemeriksaan akun demo, batas
  risiko/SL/logging, stop tanpa penutupan otomatis, dan tidak ada jalur order/
  demo/real di kode aplikasi saat ini.