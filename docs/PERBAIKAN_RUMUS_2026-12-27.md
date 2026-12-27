# Perbaikan rumus XAUUSD-Quant, 27 Desember 2026

Semua perubahan ada di branch `fix`. `main` tidak disentuh.

## Kenapa hasil lamanya terlihat untung
Tabel "Out-of-Sample" di README (win rate 61,05%, return +117,43%, max drawdown 2,97%, Sharpe 9,81) bisa diulang **persis** dengan menjalankan
`run_all.py` di lilin 28 April - 28 Juli 2026. Itu data yang dipakai melatih modelnya. Bukan out-of-sample: model menebak soal yang jawabannya sudah dihafal.
"Risk of Ruin 0,00%" di benchmark berasal dari fungsi yang tidak pernah jalan (lihat no. 12).

## Hasil di tick asli Exness (XAUUSDm, Standard, 2016 - 24 Des 2026, spread asli, tanpa swap)
Angka di bawah: profit factor (PF) dalam dolar per 1 oz. Model selalu dilatih di masa lalu, diukur di lilin sesudahnya.

| Versi lama, cara live, ambang 0,65 | M15 | M30 | H1 | H4 |
|---|---|---|---|---|
| PF | 0,83 | 0,87 | 0,86 | 0,85 |
| PF kalau spread nol | 0,97 | 0,98 | 0,95 | 0,93 |
| Trade | 6.800 | 3.534 | 2.474 | 925 |

Spread nol pun tetap rugi, jadi yang kurang adalah keunggulan sinyalnya, bukan cuma biayanya. Satu-satunya tahun yang untung di M15, M30, dan H1 sekaligus: 2025.
Model `lightgbm_xauusd.pkl` bawaan repo, dijalankan 29 Jul - 24 Des 2026 di lilin berjalan seperti bot aslinya: menang 83% di ambang 0,60, tapi PF 0,96 (0,90 di ambang 0,65). Untung kecil sering, rugi besar jarang.

| Versi branch `fix`, setelan bawaan | M15 | M30 | H1 | H4 |
|---|---|---|---|---|
| Ambang 0,65: PF (trade) | 1,45 (47) | 0,93 (40) | 1,10 (76) | 0,53 (10) |
| Ambang 0,60: PF (trade) | 1,08 (322) | 0,79 (213) | 1,49 (383) | 1,23 (73) |

Jauh lebih jarang masuk, jadi ruginya berhenti, tapi belum terbukti untung. Yang terbaik, H1 ambang 0,60:
- t harian 1,05 (di bawah 2 = masih wajar disebut kebetulan), rugi di 6 dari 10 tahun.
- 337 dari 383 trade adalah BUY, dan semua untung bersihnya datang dari 2025-2026 saat emas naik dari $2.624 ke $3.637. Pegang 1 oz di masa itu: +$1.012. Bot: +$609, dengan penurunan terdalam $123.
- Rata-rata menang $5,6, rata-rata kalah $24,4.

**Mencari strategi:** 432 varian (4 timeframe, 3 bentuk SL/TP, 2 panjang latihan, 3 ambang, 3 saringan, 2 arah), aturannya dikunci sebelum dijalankan. Di 2017-2023 tidak ada yang lolos:
85 untung setelah biaya, 24 di antaranya punya 200 trade atau lebih, dan yang terbaik dari kelompok itu t 1,34 (syarat 4,2). Karena itu tidak ada perubahan strategi yang diaktifkan, dan 2024-2026 tidak dipakai memilih.

Di setahun data terakhir, model baru menebak 49,7% benar; selalu menebak kelas terbanyak benar 55,7%. **Jangan jalankan bot ini dengan uang sungguhan.**

## A. Rumus yang salah dan sudah dibetulkan
| # | Tempat | Yang salah | Bukti di data asli / tes | Sekarang |
|---|---|---|---|---|
| 1 | `run_all`, `main` | Backtest di data latihan sendiri | Angka README terulang persis | Hanya lilin sesudah masa latihan (`unseen`), atau walk-forward |
| 2 | `features` swing | Swing memakai 3 lilin ke depan (`shift(-w)`) | Skor Fibonacci berbeda di 52 dari 115 lilin saat datanya dipotong; `Swing_Low` berkorelasi 0,21 dengan return 3 lilin berikutnya | Swing baru sah 3 lilin kemudian |
| 3 | `features` makro | `DXY_Close` dan `US10Y_Close` dibuat dari harga emas sendiri | Korelasi 0,996 dengan momentum emas; nilainya berubah kalau jendela data digeser | Hanya dari data asli, dan tidak masuk model |
| 4 | `features` RSI | Pasar diam = 0 | Harus 50 | 50 |
| 5 | `features` Bollinger | Simpangan sampel (ddof=1) | Pita 2,6% lebih lebar dari MT5/TradingView | ddof=0 |
| 6 | `features` pola | Engulfing tidak memeriksa lilin sebelumnya; Head & Shoulders, triangle, double top cuma membandingkan lilin ke-5 dan ke-10 | 225 dari 308 "engulfing" didahului lilin yang bukan bearish; H&S muncul di 13% lilin | Definisi baku di atas swing yang sah |
| 7 | `features` harmonik | Retracement selalu dari swing high, salah untuk kaki turun | Tes kaki turun 61,8% | Dari ujung kaki terakhir |
| 8 | `features` skala | EMA, ATR, MACD mentah dalam dolar jadi fitur | EMA20 fitur terpenting kedua: model menghafal level harga | Dalam kelipatan ATR |
| 9 | `ml_model` label | 24 lilin terakhir diberi label NETRAL padahal hasilnya belum ada | Semua 24 = netral; di tempat lain cuma 7% | Dibuang dari latihan |
| 10 | `ml_model` label | Label pakai SL 2/TP 2 ATR tanpa spread, backtest 1,5/3, live 1,5/1,6 | Tiga strategi berbeda | Satu SL/TP untuk label, backtest, live, Telegram, dashboard; spread ikut |
| 11 | `ml_model` latihan | Data latih dan uji bersinggungan; `subsample` tanpa `subsample_freq` | Label latih mengintip 24 lilin data uji; bagging tidak pernah aktif | Jeda 24 lilin; bagging aktif; akurasi dibandingkan dengan tebakan dasar |
| 12 | `monte_carlo` bootstrap | Mencari kolom `PnL_Pct` yang tidak pernah dibuat backtester | Selalu `{}`, lalu ditampilkan sebagai risiko 0% | Kolomnya ada; tanpa trade = tidak ada angka |
| 13 | `monte_carlo` VaR, drawdown | `abs()` membuat untung jadi "risiko"; saldo awal tidak masuk puncak | VaR 251% untuk strategi yang selalu untung; satu trade -10% dilaporkan drawdown 0% | Benar di kedua tes |
| 14 | `MonteCarloEngine` harga | Drift dikurangi 0,5 sigma^2 dua kali; arah diambil dari hasil acak | P50 meleset; arah beda dari jawaban pasti di 1-4 dari 186 lilin | Rumus tertutup, plus peluang naik dan t-stat |
| 15 | jump diffusion | N lompatan dihitung N x sigma, tanpa kompensator | Rata-rata $2.202, seharusnya $2.124 | sqrt(N), dikompensasi |
| 16 | `backtester` | Slippage bisa menguntungkan dan tanpa seed; gap lewat SL diisi di SL; drawdown tanpa posisi mengambang; masuk di harga tutup yang sama dengan sinyal | Data sama, 6 kali jalan: -0,86% sampai -5,72% | Selaras dengan mesin tick (selisih rata-rata di bawah 0,012R per trade di 4 tahun uji) |
| 17 | Ukuran lot | Backtest memakai pecahan lot; live selalu 0,01 | Saldo $70, risiko "1%": lot 0,0003. Lot minimum = 36% saldo sekali SL | Dibulatkan ke bawah; kalau lot minimum lewat 3% saldo, tidak masuk. Akun Cent dihitung dari nilai tick broker |
| 18 | Trailing stop | Tangga $5/$10/$15 dibandingkan dengan profit uang, SL-nya dalam harga | Di 0,02 lot, tangga aktif di gerak $2,50 | Memakai gerak harga, rumus sama di live dan backtest |
| 19 | Sharpe | Faktor H1 dipakai juga di data harian (x4,9); di dashboard, return per trade dianggap harian | | Dari return harian, untuk timeframe apa pun |
| 20 | Dashboard portofolio | Kurva mulai dari saldo SEKARANG lalu ditambah PnL lama; fungsi riwayatnya tidak ada; impor kurang | Selalu kosong | Saldo awal = saldo - total PnL; komisi masuk; setoran tidak dihitung profit |
| 21 | Harmonik | Kalau tidak ada pola, dikarang "Deep Crab" dengan rasio 1,618 | 200 grafik acak: 200 "pola", cuma 35 yang cocok | Hanya yang cocok, atau tidak ada. Cypher dan Shark diukur dari kaki XC |
| 22 | Proyeksi Monte Carlo | Target 25 lilin digambar di lilin ke-8; jeda akhir pekan merusak skala | | Tepat 25 lilin |
| 23 | Korelasi | US10Y, SPX, perak, minyak dikarang dari emas/yen; simbol yang tidak ketemu diganti emas | | Hanya data asli, sisanya kosong |
| 24 | Level TP di grafik dan `/api/analyze` | "PRZ TP3" ditaruh di sisi RUGI (1 ATR berlawanan arah) | Terlihat di grafik | Semua TP di sisi untung: 1,5, 2,5, 4 ATR |

## B. Kesalahan di jalur live
- Sinyal dihitung dari lilin yang **masih berjalan**. 15% sinyal yang sempat muncul berubah saat lilinnya tutup, dan bot masuk 2x lebih sering dibanding kalau menunggu lilin tutup. Sekarang satu keputusan per lilin tutup.
- `close_position` menjawab berhasil walau broker menolak, jadi saat balik arah bisa terbuka dua posisi.
- Posisi emas manual ikut digeser dan dibalik. Sekarang hanya posisi dengan magic number bot.
- `/status` Telegram selalu gagal saat tidak ada sinyal, lalu diulang tanpa henti.
- Siapa pun yang menemukan bot Telegram-nya bisa mengirim `/closeall`. Sekarang hanya `TELEGRAM_CHAT_ID`.
- Timeframe M30/H4 diam-diam menjadi H1. Sekarang benar-benar M30/H4.
- `mt5_live_runner.py` selalu berhenti dengan error (fungsi tidak ada).
- `/api/market_intelligence` mengirim berita karangan atas nama Bloomberg dan Reuters. Sekarang kosong.

## C. Yang berubah dari sisi pemakaian
- Lot tidak lagi selalu 0,01. Atur dengan `--risk` dan `--max-risk`.
- Model lama tidak terpakai (fiturnya beda). Model baru: `models/xauusd_v5.txt`. Latih ulang: `python run_all.py --retrain`.
- Folder `models_bench_*`, `models_enh_*`, `models_oos_*` peninggalan versi lama dan tidak dibaca lagi. Tidak dihapus.
- Log baru di `output/trade_events.csv`. Yang lama kolomnya bergeser, dibiarkan apa adanya.

## D. Belum dikerjakan
- `POST /api/close_all` dan `/api/close_position` masih tanpa kata sandi. Jangan buka port 8000 ke internet.
- Belum dicocokkan dengan MT5 Strategy Tester. Bagian live diuji dengan terminal tiruan, bukan MT5 sungguhan.
- Swap tidak dihitung.

## Menjalankan tes
`python -m pytest tests` (tidak butuh MT5 atau internet)
