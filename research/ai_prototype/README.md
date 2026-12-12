# Prototipe riset AI offline — ATLAS (bukan EA, tidak bisa mengorder)

Folder ini berisi satu prototipe riset ringan: logistic regression untuk memprediksi arah candle berikutnya, dibandingkan dengan aturan EMA/RSI v0 dan benchmark “tidak trading”.

**Ini bukan EA, bukan strategi terverifikasi, bukan rekomendasi trading, dan tidak ada jalur order.** Kode hanya membaca data historis lokal dari SQLite dalam mode read-only, memakai fitur candle yang sudah ditutup, dan menulis laporan JSON. Tidak ada fungsi `OrderSend`/`order_send`, tidak ada integrasi MT5 live/demo, dan tidak ada koneksi broker.

## Data dan metode

- Sumber: `data/atlas.sqlite3`, tabel `candles`, simbol `EURUSDm`, timeframe `M30`.
- Data yang tersedia hanya 508 bar (sekitar 2026-11-27 s/d 2026-12-11), bukan tiga tahun.
- Fitur pada bar `i` hanya memakai data sampai `i`: return log, jarak EMA20/EMA50 terhadap ATR14, RSI14, dan ATR/harga. Target adalah `close[i+1] > close[i]`.
- Split kronologis: 60% train, 20% validation, 20% test, tanpa shuffle. Validation dipilih untuk ambang probabilitas; test disentuh satu kali setelah model/ambang ditetapkan.
- Model: logistic regression full-batch dengan L2, fit hanya pada train; skala fit hanya pada train.
- Baseline EMA v0: long/flat bila EMA20 > EMA50 dan RSI 50–70, seperti aturan long riset ATLAS (disingkat, tanpa order).
- Benchmark: tidak trading (return 0).
- Biaya: spread, komisi, swap, dan slippage **tidak ada** di data OHLC ini. Karena itu `result_complete` selalu `false` dan semua hasil ditandai tidak lengkap.

## Hasil corak nyata dari data lokal

Dijalankan dengan data `EURUSDm M30` (508 bar, 457 sampel sah):

| Skenario | Akurasi test | Net return | Trade | Max drawdown |
|---|---:|---:|---:|---:|
| Logistic regression (ambang 0.45) | 0.500 | +0.0477% | 27 | -0.59% |
| EMA v0 long/flat | — | -0.8834% | 13 | — |
| Tidak trading | — | 0.0000% | 0 | — |

Ini **bukan** bukti model lebih baik atau menguntungkan. Akurasi 50% dan keuntungan hampir nol dengan 27 trade menunjukkan sampel sangat pendek dan biaya tidak dihitung. Jangan memilih model hanya dari satu angka profit; lihat juga jumlah trade, drawdown, profit factor, dan keterbatasan.

## Cara menjalankan

```text
cd /c/ATLAS AI
.venv/Scripts/python.exe research/ai_prototype/prototype.py ^
  --db data/atlas.sqlite3 ^
  --symbol EURUSDm ^
  --timeframe M30 ^
  --output-dir research/ai_prototype/output
```

Output: `research/ai_prototype/output/metrics.json` dan `metadata.json` (diabaikan Git). Metadata mencatat sumber data, rentang waktu, indeks split, fitur, parameter model, ambang, status biaya, keterbatasan, dan `order_path: none`.

## Keselamatan dan batas

- Membuka SQLite dengan `mode=ro`; tidak menulis database.
- Tidak ada API order, tidak ada login akun, tidak ada terminal MT5, tidak ada proses eksternal.
- Hasil ini adalah pilot riset pada data pendek, bukan backtest broker/MT5, bukan bukti kesiapan live, dan bukan jaminan hasil.
- Integrasi ke ATLAS (jika pernah) harus memakai risk engine independen dan tetap hanya di Strategy Tester terisolasi; prototipe ini tidak menembus risk engine dan tidak bisa mengirim order.
