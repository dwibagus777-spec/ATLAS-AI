# Riset banyak repo AI trading untuk ATLAS — survei dan keputusan

**Tanggal:** 2026-12-12  ·  **Proyek:** `C:\ATLAS AI`  ·  **Lingkungan:** Windows 11, 8 GB RAM, MT5 terpasang (terminal utama tidak disentuh)

> **Batas ini adalah riset/review, bukan bukti keuntungan.** Tidak ada kode repo eksternal yang dijalankan, tidak ada instalasi, tidak ada notebook/binary/submodule dieksekusi, tidak ada order, dan tidak ada terminal MT5 utama disentuh. Kandidat hanya bahan pemeriksaan.

## Ringkasan

- Repo ditemukan: **28**
- Di-clone (shallow, diabaikan Git): **8**
- Audit kode: **8**; audit README/metadata: **2**; audit prior: **2**
- Diterima sebagai rujukan riset: **5**
- Ditolak untuk adaptasi: **15**
- Reference only: **1**; adaptasi existing: **1**; ditemukan tapi tidak dipilih: **6**

Kriteria: lisensi jelas (mitra utama MIT/Apache-2.0/BSD), backtest/evaluasi reproducible, beban dependensi wajar untuk 8 GB, dan tidak ada jalur eksekusi langsung yang perlu diaktifkan. GPL atau tanpa lisensi ditolak untuk adaptasi. Bintang/aktivitas bukan ukuran kualitas trading.

## Tabel keputusan

| Repo | Lisensi | Clone | Audit | Keputusan | Alasan singkat |
|---|---|---|---|---|---|
| `AI4Finance-Foundation/FinRL` | MIT | ya | kode | `accept_research_reference` | Rujukan RL/ML; dependensi berat; tanpa jalur order langsung |
| `AI4Finance-Foundation/FinRL-Trading` | Apache-2.0 | ya | kode | `reject_for_adaptation` | Eksekusi Alpaca langsung + deploy.sh; bukan MT5/terisolasi |
| `Anaswar-ash/MT5-PY-AI-Tbot` | MIT | ya | kode | `reject_for_adaptation` | Order MT5 langsung, lot tetap 0.1, SL/TP 0, tanpa cap risiko |
| `KAISBHIR/lstm-trend-strength-mt5` | MIT | ya | kode | `reject_for_adaptation` | EA order langsung + setup.bat; ONNX tanpa SL/TP; model tidak ikut |
| `Yvictor/TradingGym` | MIT | ya | kode | `accept_research_reference` | Rujukan RL/backtest; usang; tanpa order live |
| `TorchTrade/torchtrade` | MIT | ya | kode | `accept_research_reference` | Rujukan RL; TorchRL/PyTorch berat; tanpa order |
| `ucaiado/QLearning_Trading` | Apache-2.0 | ya | kode | `accept_research_reference` | Rujukan Q-learning/notebook; tanpa order |
| `mhallsmoore/qstrader` | MIT | ya | kode | `accept_research_reference` | Rujukan framework backtesting; equities, bukan MT5 |
| `QuantConnect/Lean` | Apache-2.0 | tidak | README/metadata | `reference_only` | Platform backtest luas; terlalu berat untuk prototipe ringan |
| `Elyounesinho/XAUUSD_AIRoom_Git` | — | tidak | README/metadata | `reject_for_adaptation` | Tanpa lisensi; orientasi live/multi-agent |
| `kestrelquant/mt5-ea-framework` | MIT | tidak | prior kode | `adapt_existing` | Sudah diaudit dan diadaptasi sebelumnya (F1-F4) |
| `geraked/metatrader5` | MIT | tidak | prior kode | `reject_for_adaptation` | Grid/martingale/recovery/averaging; biner .ex5; ditolak |
| `tensortrade-org/tensortrade` | Apache-2.0 | tidak | screening lisensi | `found_not_selected` | Apache-2.0 tapi berat; tidak dipilih |
| `TradeMaster-NTU/TradeMaster` | Apache-2.0 | tidak | screening lisensi | `found_not_selected` | Apache-2.0 tapi berat; tidak dipilih |
| `javifalces/HFTFramework` | Apache-2.0 | tidak | screening lisensi | `found_not_selected` | Apache-2.0 tapi HFT/berat; tidak dipilih |
| `thedimlebowski/Trading-Gym` | MIT | tidak | screening lisensi | `found_not_selected` | MIT tapi tumpang tindih TradingGym; tidak dipilih |
| `samre12/deep-trading-agent` | MIT | tidak | screening lisensi | `found_not_selected` | MIT tapi berat; tidak dipilih |
| `hackthemarket/gym-trading` | MIT | tidak | screening lisensi | `found_not_selected` | MIT tapi niche/usang; tidak dipilih |
| `notadamking/RLTrader` | GPL-3.0 | tidak | screening lisensi | `reject_for_adaptation` | GPL-3.0 copyleft; ditolak |
| `Albert-Z-Guo/Deep-Reinforcement-Stock-Trading` | GPL-3.0 | tidak | screening lisensi | `reject_for_adaptation` | GPL-3.0 copyleft; ditolak |
| `deependersingla/deep_trader` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; ditolak |
| `sadighian/crypto-rl` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; ditolak |
| `evgps/a3c_trading` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; ditolak |
| `yuriak/RLQuant` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; ditolak |
| `shenyichen105/Deep-Reinforcement-Learning-in-Stock-Trading` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; ditolak |
| `MTM1979/deriv-ai-mt5` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; dieksekusi/tidak diaudit; ditolak |
| `yole-shop-oficial/Quant-Alpha-MT5-ONNX` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; dieksekusi/tidak diaudit; ditolak |
| `samikhan48/ML-Signal-Trader-MT5` | — | tidak | screening lisensi | `reject_for_adaptation` | Tanpa lisensi; dieksekusi/tidak diaudit; ditolak |

Detail metadata, SHA, dependensi, file kunci, dan temuan lengkap ada di `research/ai_strategy_catalog.json`.

## Delapan repo yang di-clone dan diaudit kode

### AI4Finance-Foundation/FinRL

- **SHA:** `d08e638dc7cafd374a631d48573ad354b37687ad`
- **Lisensi:** MIT (LICENSE)
- **Kategori:** AI/ML / reinforcement learning research
- **Tujuan:** Research library for reinforcement-learning and ML trading/portfolio experiments, with examples and backtesting utilities.
- **Instrumen/timeframe:** US equities/forex examples in research; not an MT5/exness-specific strategy.
- **Dependensi:** Heavy: ray, stable-baselines3, torch/ML stack, broker APIs (Alpaca, ccxt), pandas/numpy in examples.
- **File kunci:** `README.md`, `finrl/`, `envs/`, `examples/`
- **Temuan:** Core research library; examples include broker APIs but the audited code has no direct `OrderSend`/MT5 order path. Dependencies are heavy for an 8 GB machine. Useful for RL/ML experiment design, not as an MT5 EA.
- **Keputusan:** `accept_research_reference` — Useful research reference for RL/ML experiments; core code has no direct order API. Not adapted because heavy and not MT5-native.
- **Atribusi:** MIT; retain copyright and permission notice.

### AI4Finance-Foundation/FinRL-Trading

- **SHA:** `4409abe925c904e570be78ebfb5e77ac3491dff8`
- **Lisensi:** Apache-2.0 (LICENSE)
- **Kategori:** AI/ML + backtest + broker execution platform
- **Tujuan:** Full-stack stock-trading platform: data, strategy composition, bt backtesting, and Alpaca paper/live execution.
- **Instrumen/timeframe:** US equities; Alpaca broker, not MT5/Exness.
- **Dependensi:** Heavy ML/data stack, bt, Alpaca SDK, pandas; deploy.sh downloads data and runs strategies.
- **File kunci:** `README.md`, `src/backtest/`, `src/trading/alpaca_manager.py`, `src/trading/trade_executor.py`, `deploy.sh`
- **Temuan:** Contains `src/trading/alpaca_manager.py` and `trade_executor.py` with market/limit order submission, cancellation, and fill handling; `deploy.sh` can download data and run strategies. This is a direct broker execution workflow, not an isolated research backtest.
- **Keputusan:** `reject_for_adaptation` — Direct broker execution and automatic deploy/data-download scripts are outside the research-only, isolated MT5 constraints; not MT5/Exness.
- **Atribusi:** Apache-2.0; retain license/notice.

### Anaswar-ash/MT5-PY-AI-Tbot

- **SHA:** `fb813ee9e9e141ee42d505cbdd2a5fc1a3da6af7`
- **Lisensi:** MIT (LICENSE)
- **Kategori:** MQL5/MT5 + ONNX Python connector
- **Tujuan:** Train ONNX price models in Python and deploy EAs that use ONNX Runtime inside MT5 for EURUSD.
- **Instrumen/timeframe:** EURUSD; MT5 charts/tester; Python training data.
- **Dependensi:** pandas, scikit-learn, skl2onnx, onnxruntime, TensorFlow in training; MT5 ONNX runtime in EAs.
- **File kunci:** `separate_codes/Neural_Network_Trader_EA.mq5`, `separate_codes/Benchmark_Model_EA.mq5`, `requirements.txt`
- **Temuan:** EAs call `trade.Sell(...)`/`trade.Buy(...)` with fixed `InpLots = 0.1` and SL/TP `0,0`; there is no risk cap or position limit. The Python side trains ONNX models, but the MT5 side is direct execution.
- **Keputusan:** `reject_for_adaptation` — Direct MT5 order path with fixed lots and zero SL/TP violates the risk and tester-isolation requirements; not adapted.
- **Atribusi:** MIT; retain copyright and permission notice.

### KAISBHIR/lstm-trend-strength-mt5

- **SHA:** `343b6070244308bb3e4b893ab29d95c86a19f275`
- **Lisensi:** MIT (LICENSE)
- **Kategori:** MQL5/MT5 + ONNX LSTM research pipeline
- **Tujuan:** Train an LSTM regression of smoothed ADX/trend strength in Python, export ONNX, and run it from MT5 EAs.
- **Instrumen/timeframe:** XAUUSD H1 examples; MT4/MT5 EAs; not a validated trading strategy.
- **Dependensi:** TensorFlow/Keras, tf2onnx, pandas, scikit-learn; MQL5 ONNX runtime; setup.bat pip installs.
- **File kunci:** `LSTM-TF-XAU.mq5`, `LSTM_Trend_EA.mq5`, `train.py`, `setup.bat`, `README.md`
- **Temuan:** `LSTM-TF-XAU.mq5` includes `CTrade` and calls `trade.Sell`/`trade.Buy` at lines 128/138 without SL/TP; `setup.bat` runs `pip install -r requirements.txt` and terminal data-folder steps. The ONNX model is not bundled. The README itself says no live/backtested performance is claimed.
- **Keputusan:** `reject_for_adaptation` — Direct execution EA plus setup script and missing SL/TP in the ONNX path; not suitable for the isolated ATLAS baseline.
- **Atribusi:** MIT; retain copyright and permission notice.

### Yvictor/TradingGym

- **SHA:** `08bb534fd9ae067055ddca5164f0a579c96b2764`
- **Lisensi:** MIT (LICENSE)
- **Kategori:** AI/ML / RL research environment
- **Tujuan:** OpenAI-Gym-style RL training and backtesting toolkit for tick/OHLCV data; real-time trading is WIP.
- **Instrumen/timeframe:** Generic OHLCV/tick research; example SGX data; not MT5-specific.
- **Dependensi:** pandas, numpy, matplotlib, h5py; legacy Python stack (2017-era).
- **File kunci:** `README.md`, `trading_env/`, `setup.py`
- **Temuan:** Gym-style RL training/backtesting environment; the README describes real-time trading as future/WIP. No direct order path found. Legacy/old stack makes it a reference only.
- **Keputusan:** `accept_research_reference` — Useful lightweight-style RL/backtest environment reference; no direct order path. Not adapted because legacy and not MT5-native.
- **Atribusi:** MIT; retain copyright and permission notice.

### TorchTrade/torchtrade

- **SHA:** `cce1174294fed6b7e96f9031b0bf3c7ebdce8fa6`
- **Lisensi:** MIT (LICENSE)
- **Kategori:** AI/ML / RL research framework
- **Tujuan:** RL trading environments and training built on TorchRL/PyTorch.
- **Instrumen/timeframe:** Generic market/env research; not MT5-specific.
- **Dependensi:** Very heavy: PyTorch/TorchRL and related ML dependencies; RAM/disk impact.
- **File kunci:** `README.md`, `torchtrade/`, `examples/`
- **Temuan:** RL environments/training on TorchRL/PyTorch; no direct order path found. Very heavy ML stack for 8 GB and not MT5-native.
- **Keputusan:** `accept_research_reference` — Reference for RL environment design; no order path. Not adapted due to heavy dependencies and scope.
- **Atribusi:** MIT; retain copyright and permission notice.

### ucaiado/QLearning_Trading

- **SHA:** `b18eea5e6a1fc64bb56f683843bcadb841f97f91`
- **Lisensi:** Apache-2.0 (LICENSE)
- **Kategori:** AI/ML / Q-learning research
- **Tujuan:** Q-learning trading research with notebooks/environments and experiments.
- **Instrumen/timeframe:** Generic market data research; not MT5-specific.
- **Dependensi:** Python ML/notebook stack; moderate.
- **File kunci:** `README.md`, `*.ipynb`, `src/ or env/ (see tree)`
- **Temuan:** Q-learning research notebooks/environments; no direct order path found. Notebook/research-centric, not an MT5 EA.
- **Keputusan:** `accept_research_reference` — Useful Q-learning reference; no order path. Not adapted because research/notebook-centric.
- **Atribusi:** Apache-2.0; retain license/notice.

### mhallsmoore/qstrader

- **SHA:** `4c59e1584e83fcc2be644b820f827c0dd1b45c02`
- **Lisensi:** MIT (LICENSE)
- **Kategori:** Backtesting / evaluation framework
- **Tujuan:** Modular schedule-driven backtesting framework for long-short equities/ETFs with realistic trading mechanics.
- **Instrumen/timeframe:** Equities/ETFs research; not FX/MT5.
- **Dependensi:** Scientific Python stack; moderate/heavy depending on modules.
- **File kunci:** `README.md`, `qstrader/`, `tests/`
- **Temuan:** Modular schedule-driven backtesting framework for long-short equities/ETFs; no direct order path found. Useful as an evaluation-harness reference, not as an FX/MT5 strategy.
- **Keputusan:** `accept_research_reference` — Useful backtesting harness/reference for evaluation design; no order path. Not adapted because equities-focused and not MT5-native.
- **Atribusi:** MIT; retain copyright and permission notice.

## Repositori lain dan skrining

- **QuantConnect/Lean** — platform backtest luas (Apache-2.0), tetapi .NET besar/berat; dipakai hanya sebagai referensi konsep, tidak di-clone/kompilasi.
- **Elyounesinho/XAUUSD_AIRoom_Git** — tanpa lisensi dan orientasi live/multi-agent; ditolak.
- **kestrelquant/mt5-ea-framework** — sudah diaudit sebelumnya dan diadaptasi menjadi `experts/ATLAS_KestrelEmaCross_v0` dengan perbaikan closed-bar, skip lot minimum, guard tester, dan cap 0,5% (F1-F4).
- **geraked/metatrader5** — grid/martingale/recovery/averaging, volume/level terbatas, SL/TP bisa diabaikan, banyak biner `.ex5`; ditolak.
- **TensorTrade, TradeMaster, HFTFramework, Trading-Gym (dimlebowski), deep-trading-agent, gym-trading** — MIT/Apache-2.0 tetapi berat/tumpang tindih/niche; tidak dipilih untuk prototipe ringan.
- **RLTrader dan Deep-Reinforcement-Stock-Trading** — GPL-3.0; ditolak karena copyleft.
- **deep_trader, crypto-rl, a3c_trading, RLQuant, Deep-Reinforcement-Learning-in-Stock-Trading, deriv-ai-mt5, Quant-Alpha-MT5-ONNX, ML-Signal-Trader-MT5** — tanpa lisensi jelas; ditolak untuk reuse/adaptasi.

## Yang belum dilakukan / pembatasan

- Tidak ada kode eksternal yang dijalankan, di-install, dibuild, atau dieksekusi; clone hanya untuk audit statis.
- Tidak ada kompilasi MQL5 dan tidak ada backtest Strategy Tester MT5. Runner backtest tetap blokir sampai terminal tester terisolasi, compile, jalur launch, dan data model terverifikasi.
- Data lokal yang tersedia untuk prototipe hanya beberapa hari/bars (EURUSDm M30: 508 bar, sekitar 2026-11-27 s/d 2026-12-11), bukan tiga tahun; hasil prototipe akan ditandai tidak lengkap karena spread/komisi/swap/slippage tidak ada.
- Tidak ada klaim profit, keunggulan, atau kesiapan live. Banyak kode AI open-source tidak otomatis membuat ATLAS lebih cerdas atau menguntungkan.

## Reproduksi

```text
cd /c/ATLAS AI
# katalog: baca JSON saja (read-only)
# prototipe: lihat research/ai_prototype/README.md
```

Clones berada di `research/upstream_ai/` dan diabaikan Git. Jangan mengunggah clone, model, data, log, atau laporan lokal ke repo publik.
