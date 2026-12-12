---
name: indodax-research-context
description: Use when Kantor AI needs Indodax market research, candle provenance, or sentiment evidence for Riset and Analis. Enforces Indodax-only data, timestamped sources, and no invented sentiment.
license: internal-original
compatibility: opencode-project-skill
metadata:
  versi: "1.0.0"
  dibuat: "2026-11-28"
---

# Indodax Research Context

Pakai skill ini untuk Riset dan Analis sebelum membaca harga, menyusun konteks pasar, atau menilai berita/sentimen.

## Aturan data

1. Harga, pair, candle, dan indikator hanya boleh berasal dari `indodax_api.adapter` yang memakai CCXT untuk Indodax. Jangan diam-diam memakai Binance, Yahoo, CoinGecko, atau sumber lain untuk backtest, lalu menyebutnya data Indodax.
2. Jika adapter tidak tersedia atau menolak simbol/timeframe, tulis `data tidak tersedia` atau `sumber belum didukung`. Jangan mengarang candle.
3. Setiap hasil riset wajib mencantumkan: simbol, sumber data, timeframe, rentang waktu diminta, rentang aktual, waktu pengambilan, jumlah candle, dan batas histori.
4. Indikator dihitung dari candle yang sudah tutup. Warm-up RSI14/MA20 tidak dihitung sebagai sinyal.
5. Pisahkan fakta dari interpretasi. Simulasi bukan transaksi akun dan bukan jaminan profit.

## Aturan sentimen

1. Berita/sentimen hanya dipakai bila sumber dan waktu publikasi diketahui.
2. Jika fetch gagal, tidak ada artikel, atau waktu publikasi tidak jelas: tulis `data tidak tersedia`. Jangan membuat skor sentimen.
3. Jangan mengirim `.env`, API key, saldo, atau data rahasia lain ke model lokal maupun cloud.
4. Jika Ollama tidak dapat dipastikan, gunakan ringkasan deterministik dan laporkan `analisis AI tidak dijalankan`.

## Sumber inspirasi

- `kukapay/crypto-skills` commit `868a437f8dcb8ce72669a5a67dd6a016951ef29a` (MIT, tanpa `SECURITY.md`): konsep pelaporan sentimen berbasis bukti. Tidak ada teks/kode yang disalin.
- `jagres0039/hermes-market-skills` commit `6fcfba47414bc095a058881af958a4b5f50f568a` (MIT + `SECURITY.md`): konsep urutan riset TA/sentimen. Sumber Binance/Telegram tidak dipakai.

Lihat `SOURCE.md` untuk rincian versi dan alasan penolakan.
