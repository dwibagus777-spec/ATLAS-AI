# ATLAS Strategy Research Catalog

Catatan: untuk skrining 28 repo AI/ML/MT5 yang diperluas, lihat
`research/ai_strategy_survey.md` dan `research/ai_strategy_catalog.json`.
File ini tetap katalog MQL5 dua kandidat (Kestrel/Geraked) dan status tesnya
telah diperbarui ke 112 tes lolos.

Tanggal audit: 2026-12-12
Auditor: Hermes (audit lokal read-only; kode eksternal tidak dijalankan)

Katalog ini memisahkan strategi yang **hanya ditemukan**, **sudah diaudit**,
**sudah diadaptasi**, **sudah kompilasi**, dan **sudah benar-benar diuji** di
MetaTrader 5 Strategy Tester. Status Python test, pemeriksaan statis, atau
backtest sintetis **tidak** mengubah status menjadi "tested". Tidak ada
strategi di katalog ini yang aktif di trading live, monitor read-only, atau
koneksi order ATLAS.

## Keputusan ringkas

| Repositori | Lisensi | Status | Keputusan | Alasan singkat |
|---|---|---|---|---|
| kestrelquant/mt5-ea-framework | MIT | adapted (adaptasi ATLAS) | **accept untuk adaptasi riset** (bukan dipakai apa adanya) | Kerangka risiko jelas, tetapi ada bug closed-bar, lot minimal yang melampaui risiko, tanpa guard tester, default risiko 1%; adaptasi ATLAS memperbaiki F1-F4. |
| geraked/metatrader5 | MIT | audited | **reject** | Semua EA memuat grid/martingale/recovery/averaging, volume multiplier, max level 20, SL/TP yang bisa diabaikan, plus 56 biner .ex5. |

Keputusan "accept" berarti boleh menjadi **basais adaptasi riset**, bukan
strategi tervalidasi, bukan janji profit, dan bukan siap live.

## Kandidat 1 — kestrelquant/mt5-ea-framework

- URL: https://github.com/kestrelquant/mt5-ea-framework
- Branch: `main`
- Commit: `90a2e398151053dca54c09ae29740af39b05b0ae`
- Subjek commit: Add .gitattributes to fix MQL5 language detection on GitHub
- Lisensi: MIT (`LICENSE`, Copyright (c) 2026 kestrelquant)
- Bahasa: MQL5, Python
- Dependensi: MQL5 standar (`Trade/Trade.mqh`, `Trade/SymbolInfo.mqh`);
  Python stdlib hanya untuk pemeriksaan statis CI, tanpa `requirements.txt`
- Strategi: tiga mode entry yang bisa ditukar atas satu mesin risiko:
  EMA cross, Donchian breakout (20), RSI mean-reversion (30/70)
- Instrumen/TF contoh: EURUSD H1, XAUUSD H4, GBPUSD M15; default H1
- Aturan: SL = ATR x 2,0; TP = 2R; risiko input default 1.0% (di atas cap 0.5%
  ATLAS); max lot 5.0; filter spread 30 poin; trailing ATR 1.5 dengan step 50
  poin dan hanya mengencangkan; satu posisi per simbol+magic
- Temuan audit:
  - **F1 (high)** `Include/EntrySignals.mqh` lines 100-101 memakai `fast[0]`/
    `slow[0]` (bar berjalan) untuk memicu cross, meski klaim closed-bar-only.
  - **F2 (high)** `Include/RiskManager.mqh` lines 55-56 memakai
    `MathMax(lotMin, ...)`; bila lot dari risiko di bawah lot minimal, EA
    membuka lot minimal sehingga risiko nyata melebihi target. Tidak ada skip.
  - **F3 (medium)** Tidak ada `MQLInfoInteger(MQL_TESTER)` atau
    `#property tester_only`; EA bisa dipasang di chart live/demo.
  - **F4 (medium)** `InpRiskPercent` default 1.0 (line 32) melebihi cap 0.5%.
  - **F5 (low)** CI hanya pemeriksaan statis (kurung-tutup, TODO); tidak ada
    kompilasi atau backtest. Dokumentasi repo sendiri mengakui tidak ada
    compiler headless.
  - **F6 (info)** Tidak ada grid/martingale/recovery/averaging; trailing hanya
    mengencangkan; SL/TP terpasang pada order; tidak ada WebRequest/UrlFetch/
    login/kredensial/binario di repo.
- Risiko yang diperiksa: grid=false, martingale=false, recovery=false,
  averaging=false, hedging tak terbatas=false, lot cap=true, SL/TP ada,
  jaringan=false, kredensial=false, unduhan binario=false.
- Batasan sumber: upstream masih memuat F1-F4; adaptasi di bawah adalah yang memperbaikinya.
- Adaptasi ATLAS: `experts/ATLAS_KestrelEmaCross_v0.mq5` + `.rules.json` + `.LICENSE` (MIT; hak cipta upstream dan adaptasi dipertahankan).
  - F1: `EmaSignal` memakai shift 1/2; indeks 0 (bar berjalan) tidak dipakai.
  - F2: `LotByRisk` membulatkan ke bawah; bila hasil < lot minimum, kembalikan 0 dan log `SKIP_BELOW_MIN_LOT` (tanpa bulat naik).
  - F3: `#property tester_only` dan `OnInit` menolak kecuali `MQLInfoInteger(MQL_TESTER) == 1`.
  - F4: `RISK_CAP_PERCENT` 0,5; `OnInit` menolak `InpRiskPercent > 0,5`; verifikasi ulang risiko akhir.
  - SL 2xATR dan TP 2R eksplisit; satu posisi per simbol+magic; tanpa grid/martingale/recovery/averaging/tambahan posisi.
- Status adaptasi: **adapted**. Tes: 9 regresi (statis MQL5 + model Python), total 112 lolos. MQL5 belum dieksekusi.
- Kompilasi: `not_verified` (tanpa lingkungan terisolasi; MetaEditor /compile menuntut sumber di data folder terminal yang tidak boleh disentuh). Backtest: `not_run` (runner belum siap). Tidak ada `.ex5`/laporan.
- Kewajiban lisensi: pertahankan notice hak cipta dan teks permission MIT pada salinan/adaptasi yang material.

## Kandidat 2 — geraked/metatrader5

- URL: https://github.com/geraked/metatrader5
- Branch: `master`
- Commit: `d3eb29c382acf715727d5cd6a0414151e821fc2d`
- Subjek commit: Update README.md
- Lisensi: MIT (`LICENSE`, Copyright (c) 2023-2024 Geraked)
- Bahasa: MQL5, MQL4 (38 file .mq5, 0 file .mq4 di commit ini)
- Bentuk: 195 file — Experts 15, Indicators 17, Include 10, Scripts 6,
  Test 88, Build 56 (semua .ex5), plus README/LICENSE/cover
- Strategi: kumpulan EA scalping/momentum (CEZLSMA, 3MAF, BBRSI, DHLAOS,
  3MACD, 2MACDSTO, 2MAAOS, AFAOSMD, NWERSIASF, LRCUTB, COT1, template)
- Aturan: bervariasi per EA; banyak memakai grid dengan `GridVolMult` 1.1-1.3
  dan `GridMaxLvl` default 20; beberapa punya `IgnoreSL`/`IgnoreTP` default
  true; tidak ada cap risiko global yang dikonfirmasi
- Temuan audit:
  - **G1 (high)** 15/15 file `Experts/*.mq5` memuat kata kunci grid/
    martingale/recovery/averaging (198 hit termasuk `Include/EAUtils.mqh`).
    Contoh: `Experts/2MAAOS.mq5` lines 50-54, 160-163; `Experts/BBRSI.mq5`
    lines 36-40, 128-133.
  - **G2 (high)** SL/TP bisa diabaikan: `2MAAOS.mq5` lines 44-45
    (`IgnoreSL=false`, `IgnoreTP=true`); `BBRSI.mq5` lines 30-31
    (`IgnoreSL=true`, `IgnoreTP=true`).
  - **G3 (high)** `Build/` berisi 56 biner `.ex5` yang tidak diaudit dan tidak
    boleh dijalankan/dipakai.
  - **G4 (medium)** 88 file Test dan 6 Script bercampur dengan EA produksi;
    perlu pemisahan sebelum adaptasi.
  - **G5 (info)** `Include/WinINet.mqh` dan `Scripts/WinINet_Test.mq5` ada,
    tetapi tidak ada pemakaian jaringan di EA (grep bersih). Kapasitas latent.
- Risiko yang diperiksa: grid=true, martingale=true, recovery=true,
  averaging=true, hedging tak terbatas=false (tidak ditemukan), lot cap=false,
  SL ada tapi bisa diabaikan=true, TP bisa diabaikan=true, jaringan=false
  (pustaka saja), kredensial=false, unduhan binario=true (biner .ex5 di repo).
- Keputusan: **reject**. Grid/martingale/recovery/averaging, volume multiplier,
  max level 20, dan SL/TP yang bisa diabaikan melanggar aturan risiko ATLAS.
  Lisensi MIT tidak mengubah masalah strategi.
- Batasan: tidak ada bagian yang diadaptasi, dikompilasi, atau diuji.
  Biner `.ex5` tidak dijalankan dan tidak disalin ke ATLAS.

## Status dan batas klaim

- **found**: hanya ditemukan, belum dibaca.
- **audited**: kode/lisensi/pola dibaca; belum diadaptasi.
- **adapted**: kode adaptasi ATLAS ada, tetapi belum dikompilasi.
- **compiled**: `.ex5` berhasil dibuat (perlu bukti kompilasi).
- **tested**: hanya jika ada laporan Strategy Tester nyata dari job terisolasi;
  bukti wajib: path laporan, model tick, rentang tanggal, jumlah trade, dan
  konfigurasi. Tes Python/statis bukan bukti "tested".
- Tidak ada strategi yang mengklaim menguntungkan dari satu backtest.
  Keterbatasan yang selalu ditampilkan: jumlah trade kecil, data pendek,
  model tick, spread/komisi/swap, dan perbedaan forward.
- Semua kandidat hanya boleh diuji di Strategy Tester terisolasi. Runner
  menolak terminal utama; tanpa isolasi/kompilasi/verifikasi launch yang
  terverifikasi, tidak ada proses tester yang dimulai.