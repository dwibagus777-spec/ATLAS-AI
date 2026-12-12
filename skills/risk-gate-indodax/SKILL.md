---
name: risk-gate-indodax
description: Use when Kantor AI checks position size, stop-loss, drawdown, costs, martingale, grid, hedge, or satpam.py before backtest conclusions or Paper Trading. Keeps live order paths disabled.
license: internal-original
compatibility: opencode-project-skill
metadata:
  versi: "1.0.0"
  dibuat: "2026-11-28"
---

# Risk Gate Indodax

Pakai skill ini untuk Risk, Satpam, Bos, dan Manajemen sebelum menyetujui rencana, menilai backtest, atau mengusulkan perubahan strategi.

## Gerbang wajib

1. `satpam.py` tetap menjadi gerbang wajib. Jangan melemahkan umur data, stop valid, batas rugi harian, izin eksekusi, atau status darurat.
2. Mode `REAL` tetap terkunci. Tidak ada adapter order sungguhan. Jangan memanggil endpoint order, transfer, deposit, atau penarikan.
3. Saldo akun dan Paper Trading tetap terpisah. Laporan harus menyebut transaksi simulasi, bukan transaksi akun.
4. Jangan membaca atau mengirim `.env`, API key, secret, atau nominal saldo ke model atau laporan publik.

## Batas simulasi

- Risiko per trade maksimal 1% modal, mengikuti batas `risk.py`/`satpam.py` atau konfigurasi yang lebih ketat.
- Paparan maksimal 25% kas per posisi; modal yang dipakai sebagai risiko bukan nominal pembelian.
- Ukuran posisi: `(modal * risiko_persen / 100) / (entry - stop)`, lalu dibatasi kas, paparan, dan biaya.
- Stop harus valid di bawah entry untuk long. Drawdown maksimal 20% untuk promosi kandidat.
- Biaya komisi/spread/slippage/swap wajib disebut. Bila tidak dikonfigurasi, PnL bukan angka final.

## Strategi berisiko

- Indodax yang dipakai adalah spot. Short, margin, leverage, dan hedge tidak didukung; tandai `tidak didukung`, jangan disimulasikan seolah tersedia.
- Martingale dan grid hanya kandidat eksperimen non-default. Wajib ada `maks_level`, `maks_total_modal`, batas paparan, dan penghentian setelah sejumlah rugi berurutan.
- Tampilkan pertumbuhan kebutuhan modal tiap level martingale. Tolak konfigurasi tanpa batas.
- Kandidat tidak boleh aktif otomatis; promosi hanya setelah OOS, multi-pair, biaya, dan Paper Trading.

## Sumber inspirasi

- `jagres0039/hermes-market-skills` commit `6fcfba47414bc095a058881af958a4b5f50f568a` (MIT + SECURITY.md): kebijakan zero-secret dan pemisahan analisis dari eksekusi. Tidak ada skrip/Telegram yang dipakai.
- `kukapay/crypto-skills` commit `868a437f8dcb8ce72669a5a67dd6a016951ef29a` (MIT): alasan menolak skill EVM/token/yield yang dapat mengirim transaksi. Tidak ada kode yang disalin.

Lihat `SOURCE.md` untuk rincian.
