"""Model sinyal LightGBM 3 kelas (0 = SELL menang, 1 = netral, 2 = BUY menang)."""
import json
import logging
import os

import lightgbm as lgb
import numpy as np
import pandas as pd

from xauusd_quant.features import MODEL_FEATURES
from xauusd_quant.risk import breakeven_probability

logger = logging.getLogger(__name__)
MODEL_VERSION = "v5_causal_tradelabel"  # naikkan kalau fitur atau label berubah


def triple_barrier_labels(df: pd.DataFrame, sl_mult: float = 1.5, tp_mult: float = 1.6, horizon: int = 24,
                          spread_usd: float = 0.30) -> pd.Series:
    """Label = apakah trade SUNGGUHAN (SL/TP yang dipakai bot, plus spread) menang.

    2: BUY menyentuh TP sebelum SL. 0: SELL menyentuh TP sebelum SL. 1: tidak ada yang menang dalam `horizon` lilin.
    NaN: hasilnya belum diketahui (`horizon` lilin terakhir). Lilin ini tidak boleh ikut latihan.
    Masuk di harga tutup lilin t; SL dan TP di lilin yang sama dihitung SL.
    """
    if tp_mult < sl_mult:
        raise ValueError("tp_mult harus >= sl_mult supaya BUY dan SELL tidak bisa menang bersamaan")
    H, L, C, A = (df[k].to_numpy(float) for k in ("High", "Low", "Close", "ATR"))
    sp = df["Spread"].to_numpy(float) if "Spread" in df.columns else np.full(len(df), float(spread_usd))
    n = len(df)
    y = np.full(n, np.nan)
    m = n - horizon
    if m <= 0:
        return pd.Series(y, index=df.index)
    win = lambda x: np.lib.stride_tricks.sliding_window_view(x[1:], horizon)[:m]
    hi, lo, spf = win(H), win(L), win(sp)
    c, a = C[:m, None], A[:m, None]
    first = lambda hit: np.where(hit.any(axis=1), hit.argmax(axis=1), horizon)
    e = c + sp[:m, None]                                    # BUY masuk di ask, keluar di bid
    buy = first(hi >= e + tp_mult * a) < first(lo <= e - sl_mult * a)
    sell = first(lo + spf <= c - tp_mult * a) < first(hi + spf >= c + sl_mult * a)   # SELL masuk di bid, keluar di ask
    y[:m] = np.where(buy, 2, np.where(sell, 0, 1))
    y[~np.isfinite(A) | (A <= 0)] = np.nan
    return pd.Series(y, index=df.index)


class XauMLModel:
    def __init__(self, forward_bars: int = 24, prob_threshold: float = 0.65, model_dir: str = "models",
                 sl_mult: float = 1.5, tp_mult: float = 1.6, spread_usd: float = 0.30, n_jobs: int = 0):
        self.forward_bars = forward_bars
        self.prob_threshold = prob_threshold
        self.sl_mult, self.tp_mult, self.spread_usd = sl_mult, tp_mult, spread_usd
        self.model_dir = model_dir
        self.model_path = os.path.join(model_dir, "xauusd_v5.txt")
        self.meta_path = os.path.join(model_dir, "xauusd_v5.json")
        self.n_jobs = n_jobs
        self.booster: lgb.Booster | None = None
        self.meta: dict = {}
        self._load_model()

    # ---------------------------------------------------------------- simpan / muat
    def _schema(self) -> dict:
        return {"version": MODEL_VERSION, "features": MODEL_FEATURES, "sl_mult": self.sl_mult, "tp_mult": self.tp_mult, "horizon": self.forward_bars}

    def _load_model(self):
        if not (os.path.exists(self.model_path) and os.path.exists(self.meta_path)):
            return
        with open(self.meta_path) as f:
            meta = json.load(f)
        if any(meta.get(k) != v for k, v in self._schema().items()):
            logger.warning("[ML Model] Model tersimpan memakai fitur/label lain, perlu dilatih ulang.")
            return
        self.booster, self.meta = lgb.Booster(model_file=self.model_path), meta

    def save(self):
        os.makedirs(self.model_dir, exist_ok=True)
        self.booster.save_model(self.model_path)
        with open(self.meta_path, "w") as f:
            json.dump(self.meta, f, indent=1)

    @property
    def is_trained(self) -> bool:
        return self.booster is not None

    # ---------------------------------------------------------------- data
    def prepare_data(self, df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
        """X dan y untuk LATIHAN. Lilin yang hasilnya belum diketahui dibuang, bukan diberi label netral."""
        y = triple_barrier_labels(df, self.sl_mult, self.tp_mult, self.forward_bars, self.spread_usd)
        ok = y.notna() & df[MODEL_FEATURES].notna().all(axis=1)
        return df.loc[ok, MODEL_FEATURES], y[ok].astype(int)

    # ---------------------------------------------------------------- latih
    def _fit(self, X, y) -> lgb.Booster:
        params = dict(objective="multiclass", num_class=3, learning_rate=0.01, max_depth=4, num_leaves=15, min_child_samples=30,
                      subsample=0.7, subsample_freq=1,  # tanpa subsample_freq, subsample diabaikan LightGBM
                      colsample_bytree=0.7, reg_alpha=0.5, reg_lambda=1.0, seed=42, deterministic=True, verbose=-1, num_threads=self.n_jobs)
        return lgb.train(params, lgb.Dataset(X, label=y, free_raw_data=True), num_boost_round=150)

    def train(self, X: pd.DataFrame, y: pd.Series, save: bool = True) -> dict:
        """Ukur dulu di 20% terakhir (dengan jeda `forward_bars` lilin), lalu latih model akhir di semua data."""
        if len(X) < 300:
            raise ValueError(f"Data latihan terlalu sedikit: {len(X)} lilin, minimal 300")
        cut = int(len(X) * 0.8)
        a, b = slice(0, max(cut - self.forward_bars, 1)), slice(cut, None)   # jeda: label latihan tidak boleh mengintip data uji
        p = self._fit(X.iloc[a], y.iloc[a]).predict(X.iloc[b])
        yt = y.iloc[b].to_numpy()
        prior = np.bincount(y.iloc[a], minlength=3) / len(y.iloc[a])
        ll = lambda q: float(-np.log(np.clip(q[np.arange(len(yt)), yt], 1e-9, 1)).mean())
        stats = {"Test_Accuracy": float((p.argmax(1) == yt).mean()), "Baseline_Accuracy": float((yt == prior.argmax()).mean()),
                 "Test_LogLoss": ll(p), "Baseline_LogLoss": ll(np.tile(prior, (len(yt), 1))), "Test_Bars": int(len(yt))}
        stats["Beats_Baseline"] = stats["Test_LogLoss"] < stats["Baseline_LogLoss"]
        self.booster = self._fit(X, y)
        stats["Train_Accuracy"] = float((self.booster.predict(X).argmax(1) == y.to_numpy()).mean())
        self.meta = {**self._schema(), "train_start": str(X.index[0]), "train_end": str(X.index[-1]), "train_bars": int(len(X)), "validation": stats}
        if save:
            self.save()
        logger.info("[ML Model] Uji: log-loss %.4f vs tebakan dasar %.4f (%s)", stats["Test_LogLoss"], stats["Baseline_LogLoss"],
                    "lebih baik" if stats["Beats_Baseline"] else "TIDAK lebih baik dari menebak")
        return stats

    # ---------------------------------------------------------------- prediksi
    def predict_proba(self, df: pd.DataFrame) -> pd.DataFrame:
        if not self.is_trained:
            raise RuntimeError("Model belum dilatih")
        return pd.DataFrame(np.atleast_2d(self.booster.predict(df[MODEL_FEATURES])), index=df.index, columns=["SELL", "NEUTRAL", "BUY"])

    def signals_from_proba(self, p: pd.DataFrame) -> pd.Series:
        """Sinyal hanya kalau peluang menang >= ambang DAN >= titik impas SL/TP."""
        need = max(self.prob_threshold, breakeven_probability(self.sl_mult, self.tp_mult))
        return pd.Series(np.where(p["BUY"] >= need, 1, np.where(p["SELL"] >= need, -1, 0)), index=p.index)

    def predict_signals(self, df: pd.DataFrame) -> pd.Series:
        return self.signals_from_proba(self.predict_proba(df))

    def unseen(self, df: pd.DataFrame) -> pd.DataFrame:
        """Hanya lilin sesudah akhir masa latihan (plus jeda label). Backtest wajib memakai ini."""
        after = df.loc[df.index > pd.Timestamp(self.meta["train_end"])]
        return after.iloc[self.forward_bars:]

    def walk_forward(self, df: pd.DataFrame, train_bars: int = 1500, step: int = 500) -> pd.DataFrame:
        """Peluang out-of-sample: latih di `train_bars` lilin, prediksi `step` lilin berikutnya, geser, ulangi."""
        out = []
        for i in range(train_bars, len(df), step):
            X, y = self.prepare_data(df.iloc[i - train_bars:i])   # label yang butuh lilin >= i otomatis NaN
            b = self._fit(X, y)
            te = df.iloc[i:i + step]
            out.append(pd.DataFrame(np.atleast_2d(b.predict(te[MODEL_FEATURES])), index=te.index, columns=["SELL", "NEUTRAL", "BUY"]))
        return pd.concat(out) if out else pd.DataFrame(columns=["SELL", "NEUTRAL", "BUY"])

    def get_feature_importances(self) -> pd.DataFrame:
        return pd.DataFrame({"Feature": self.booster.feature_name(), "Gain": self.booster.feature_importance("gain")}).sort_values("Gain", ascending=False, ignore_index=True)
