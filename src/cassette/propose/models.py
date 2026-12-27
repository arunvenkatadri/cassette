"""Small CPU models returning a predictive mean and standard deviation."""

from __future__ import annotations

import warnings

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, DotProduct, WhiteKernel
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler


class GPModel:
    """Gaussian process: constant*RBF + linear + white noise, on standardised features, normalised target."""

    name = "gp"

    def __init__(self, seed: int = 0, restarts: int = 2):
        self.seed, self.restarts = seed, restarts

    def fit(self, X: np.ndarray, y: np.ndarray, X_scale: np.ndarray | None = None) -> "GPModel":
        self.scaler = StandardScaler().fit(X if X_scale is None else X_scale)
        d = X.shape[1]
        kernel = (ConstantKernel(1.0, (1e-2, 1e2)) * RBF(length_scale=np.sqrt(d), length_scale_bounds=(1.0, 1e2))
                  + ConstantKernel(0.1, (1e-3, 1e1)) * DotProduct(sigma_0=1.0, sigma_0_bounds=(1e-2, 1e2))
                  + WhiteKernel(0.3, (1e-3, 2.0)))
        self.gp = GaussianProcessRegressor(kernel, normalize_y=True, n_restarts_optimizer=self.restarts,
                                           random_state=self.seed)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.gp.fit(self.scaler.transform(X), y)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            mu, sd = self.gp.predict(self.scaler.transform(X), return_std=True)
        return mu, np.maximum(sd, 1e-9)   # predictive sd of the latent + noise (white kernel is included)


class RFModel:
    """Random forest; sd = sqrt(between-tree variance + out-of-bag residual variance)."""

    name = "rf"

    def __init__(self, seed: int = 0, n_trees: int = 200):
        self.seed, self.n_trees = seed, n_trees

    def fit(self, X: np.ndarray, y: np.ndarray, X_scale: np.ndarray | None = None) -> "RFModel":
        self.rf = RandomForestRegressor(self.n_trees, min_samples_leaf=2, max_features=0.5, oob_score=True,
                                        bootstrap=True, random_state=self.seed, n_jobs=1)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.rf.fit(X, y)
            oob = self.rf.oob_prediction_
        ok = np.isfinite(oob)
        self.resid_var = float(np.mean((y[ok] - oob[ok]) ** 2)) if ok.sum() >= 3 else float(np.var(y) + 1e-9)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        per_tree = np.stack([t.predict(X) for t in self.rf.estimators_])
        mu = per_tree.mean(0)
        return mu, np.sqrt(per_tree.var(0) + self.resid_var)


class RidgeModel:
    """Ridge with a leave-one-out-chosen penalty; constant sd (residual RMSE), so it is exploit-only."""

    name = "ridge"

    def __init__(self, seed: int = 0):
        self.seed = seed

    def fit(self, X: np.ndarray, y: np.ndarray, X_scale: np.ndarray | None = None) -> "RidgeModel":
        self.scaler = StandardScaler().fit(X if X_scale is None else X_scale)
        self.m = RidgeCV(alphas=np.logspace(-2, 3, 20)).fit(self.scaler.transform(X), y)
        self.rmse = float(np.sqrt(np.mean((self.m.predict(self.scaler.transform(X)) - y) ** 2)) + 1e-9)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mu = self.m.predict(self.scaler.transform(X))
        return mu, np.full(len(mu), self.rmse)


MODELS = {"gp": GPModel, "rf": RFModel, "ridge": RidgeModel}
