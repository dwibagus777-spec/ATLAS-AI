# Sumber skill: backtest-evidence-review

| Item | Nilai |
| --- | --- |
| Versi internal | 1.0.0 |
| Tanggal | 2026-11-28 |
| Lisensi internal | Orisinal Kantor AI; ide umum saja, bukan turunan teks/kode |
| Status | Dipilih sebagai adaptasi konseptual |

## Repo yang ditinjau

| Repo | Commit | Lisensi | Dipakai sebagai | Tidak dipakai |
| --- | --- | --- | --- | --- |
| `quantskills/skill-quant-research` | `457cc945d3f9ec587bae637c05e3b9c1e59b5428` (2026-08-06) | GPL-3.0-only, tanpa SECURITY.md | Ide umum: kontrak data, pencegahan look-ahead, OOS/walk-forward, robustness, atribusi | Teks `SKILL.md`, `references/*.md`, `agents/*`, `scripts/validate_quant_data.py`, metadata GPL |
| `jagres0039/hermes-market-skills` | `6fcfba47414bc095a058881af958a4b5f50f568a` (2026-05-30) | MIT + SECURITY.md | Ide eksekusi `next_open` dan metrik deterministik | CCXT Binance, SMC/Telegram/LLM, requirement berat |

## Kompatibilitas lisensi

Lisensi lokal Kantor AI memuat pembatasan nonkomersial. GPL-3.0-only akan mewajibkan seluruh karya turunan yang dibagikan berada di bawah GPL tanpa pembatasan tambahan. Karena itu tidak ada teks atau kode dari repo GPL yang disalin. Yang dipakai hanya konsep umum yang ditulis ulang dengan contoh dan struktur sendiri.

## Catatan perubahan

- 2026-11-28: dibuat untuk membaca hasil backtest Kantor AI yang memakai Indodax CCXT dan aturan risk internal.
- Tidak ada skrip eksternal yang dipasang atau dijalankan.
