# Sumber skill: risk-gate-indodax

| Item | Nilai |
| --- | --- |
| Versi internal | 1.0.0 |
| Tanggal | 2026-11-28 |
| Lisensi internal | Orisinal Kantor AI; bukan salinan teks/kode |
| Status | Dipilih sebagai adaptasi konseptual |

## Repo yang ditinjau

| Repo | Commit | Lisensi | Dipakai sebagai | Ditolak |
| --- | --- | --- | --- | --- |
| `jagres0039/hermes-market-skills` | `6fcfba47414bc095a058881af958a4b5f50f568a` (2026-05-30) | MIT + SECURITY.md | Kebijakan tanpa secret dan output read-only | `suggested_leverage_x`, macro Binance perp, Telegram login, LLM key |
| `kukapay/crypto-skills` | `868a437f8dcb8ce72669a5a67dd6a016951ef29a` (2026-05-04) | MIT, tanpa SECURITY.md | Contoh alasan menolak skill transaksional | `evm-swiss-knife`, `token-minter`, `yield-opportunities`, `meme-scout` |

## Catatan perubahan

- 2026-11-28: aturan disusun ulang mengikuti `konfigurasi.py`, `risk.py`, `satpam.py`, `eksekutor.py`, dan `indodax_api.py` yang sudah ada.
- Tidak ada perubahan pada `.env`, mode trading, saldo, atau aturan `satpam.py`.
