---
name: backtest-evidence-review
description: Use when reviewing Kantor AI backtests, out-of-sample validation, walk-forward checks, look-ahead bias, overfitting, or strategy comparison. Produces evidence-based decisions without auto-promotion.
license: internal-original
compatibility: opencode-project-skill
metadata:
  versi: "1.0.0"
  dibuat: "2026-11-28"
---

# Backtest Evidence Review

Pakai skill ini untuk Analis, Bos, dan Manajemen saat membaca hasil `backtest.py`, `backtest/hasil.json`, atau `backtest/strategi/data.js`.

## Kontrak minimum

Sebelum menilai hasil, pastikan laporan memuat: sumber data, simbol, timeframe, rentang diminta dan aktual, jumlah candle, jumlah candle valid, aturan eksekusi, model biaya, ukuran posisi, stop, dan waktu pembuatan laporan.

## Pemeriksaan wajib

1. Kualitas data: timestamp unik dan urut, `high >= max(open, close)`, `low <= min(open, close)`, harga positif, volume tidak negatif. Catat duplikat, gap, dan pemotongan rentang.
2. Tanpa look-ahead: indikator pada candle `t` hanya memakai data sampai `t`; entry/exit terjadi pada `t+1`. Jangan memakai close candle yang sama untuk entry.
3. Eksekusi konservatif: bila TP dan SL tersentuh pada candle yang sama, SL lebih dulu. Posisi akhir dibiarkan terbuka dan dinilai pada close terakhir, bukan ditutup paksa.
4. Biaya: komisi, spread, slippage, dan swap harus dinyatakan. Bila kosong, tulis biaya belum dikonfigurasi dan jangan klaim PnL bersih final.
5. Validasi: split kronologis development/evaluasi; bila cukup data, gunakan walk-forward. Data evaluasi tidak boleh dipakai untuk menyetel parameter.
6. Multiple testing: tampilkan jumlah variasi strategi yang diuji. Jangan memilih kandidat hanya dari PnL tertinggi.
7. Atribusi: pisahkan hasil sinyal, exit, biaya, dan posisi terbuka. Sebutkan transaksi rugi dan alasan sinyal dilewati. Bila benchmark tidak tersedia, tulis alpha/beta tidak dapat dibandingkan.

## Aturan keputusan

- Label hasil: `DITOLAK`, `EKSPLORATORIS`, `MENJANJIKAN_BELUM_TERVALIDASI`, atau `KANDIDAT_PAPER`.
- Jangan promosi ke strategi aktif otomatis. Paper Trading terpisah tetap wajib.
- Jangan menjanjikan profit. Backtest adalah bukti simulasi historis, bukan hasil masa depan.
- Tulis ringkasan: Keputusan → Bukti → Data → Metode → Hasil → Validasi → Risiko → Reproduksi → Batasan.

## Sumber inspirasi

- `quantskills/skill-quant-research` commit `457cc945d3f9ec587bae637c05e3b9c1e59b5428` (GPL-3.0-only): gagasan umum kontrak data, as-of availability, split kronologis, robustness, dan atribusi. Teks, tabel, dan kode tidak disalin karena lisensi tidak kompatibel dengan lisensi lokal.
- `jagres0039/hermes-market-skills` commit `6fcfba47414bc095a058881af958a4b5f50f568a` (MIT): gagasan backtest deterministik dengan entry candle berikutnya. Data Binance tidak dipakai.

Lihat `SOURCE.md` untuk rincian.
