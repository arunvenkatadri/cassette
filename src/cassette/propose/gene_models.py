"""Multi-output GP for expression profiles (shared kernel on PCA coefficients of the revealed profiles)."""

from __future__ import annotations

import warnings

import numpy as np
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, DotProduct, WhiteKernel
from sklearn.preprocessing import StandardScaler


class ProfileGP:
    """Predict a whole profile from gene features.

    Profiles are centred, projected on up to ``n_components`` principal components of the training profiles and
    a single GP (constant*RBF + constant*linear + white) is fit jointly to the coefficients. ``predict`` returns
    the profile and a per-gene predictive sd on the (unit-free) scale of the GP; that sd is the same for every
    output because the kernel is shared, so it measures how far a gene is from the training genes in feature space.
    """

    def __init__(self, seed: int = 0, n_components: int = 20, restarts: int = 1):
        self.seed, self.k, self.restarts = seed, n_components, restarts

    def fit(self, X: np.ndarray, Y: np.ndarray, X_scale: np.ndarray | None = None) -> "ProfileGP":
        self.scaler = StandardScaler().fit(X if X_scale is None else X_scale)
        self.mu = Y.mean(0)
        Yc = Y - self.mu
        k = max(1, min(self.k, Y.shape[0] - 1))
        _, s, vt = np.linalg.svd(Yc, full_matrices=False)
        self.basis = vt[:k]
        C = Yc @ self.basis.T
        self.c0 = float(C.std()) + 1e-9
        d = X.shape[1]
        kernel = (ConstantKernel(1.0, (1e-2, 1e2)) * RBF(np.sqrt(d), (1.0, 1e2))
                  + ConstantKernel(0.1, (1e-3, 1e1)) * DotProduct(1.0, (1e-2, 1e2)) + WhiteKernel(0.5, (1e-3, 5.0)))
        self.gp = GaussianProcessRegressor(kernel, normalize_y=False, n_restarts_optimizer=self.restarts, random_state=self.seed)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.gp.fit(self.scaler.transform(X), C / self.c0)
        return self

    def predict(self, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        Xs = self.scaler.transform(X)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            C, sd = self.gp.predict(Xs, return_std=True)
        sd = np.asarray(sd).reshape(len(Xs), -1)[:, 0]
        return self.mu + (C * self.c0) @ self.basis, np.maximum(sd, 1e-9)
