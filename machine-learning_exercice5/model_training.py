"""Entraînement des modèles."""

from __future__ import annotations

import logging

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression

from config import ConfigController, ROOT
from data_splitting import DEFAULTS_PATH

config = ConfigController.get_config(ROOT / "config.yaml")
ml_config = config.get("machine_learning", {})
rf_config = ml_config["random_forest"]

MODEL_DIR = ROOT / ml_config["model_dir"]
MODEL_FILENAMES = ml_config["model_filenames"]

logger = logging.getLogger(__name__)


def to_matrix(X: pd.DataFrame, defaults: pd.Series) -> np.ndarray:
    """
    Convertir les features en une matrice complète, en une seule allocation.

    Parameters
    ----------
    X : pandas.DataFrame
        Features.
    defaults : pandas.Series
        Valeurs de remplacement, dans l'ordre des features du modèle.

    Returns
    -------
    numpy.ndarray
        Matrice float64.

    Raises
    ------
    KeyError
        Si une feature est absente.
    """
    missing = defaults.index.difference(X.columns)
    if not missing.empty:
        raise KeyError(f"Features manquantes : {list(missing)}")

    matrix = np.empty((len(X), len(defaults)), dtype=np.float64)
    for position, (column, default) in enumerate(defaults.items()):
        values = X[column].to_numpy(dtype=np.float64, na_value=np.nan)
        matrix[:, position] = np.where(np.isfinite(values), values, default)
    return matrix


def _save_model(model_number: int, artifact: dict) -> None:
    """
    Sauvegarder un modèle.

    Parameters
    ----------
    model_number : int
        Numéro du modèle (voir config.yaml).
    artifact : dict
        Contenu à sauvegarder.
    """
    filename = MODEL_FILENAMES[model_number]
    joblib.dump(artifact, MODEL_DIR / filename)
    logger.info("Modèle %d sauvegardé : %s", model_number, filename)


def train_all_models(X_train: pd.DataFrame, y_train: pd.Series) -> None:
    """
    Entraîner et sauvegarder tous les modèles.

    Parameters
    ----------
    X_train : pandas.DataFrame
        Features d'entraînement.
    y_train : pandas.Series
        Cible d'entraînement.
    """
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    defaults = joblib.load(DEFAULTS_PATH)

    matrix = to_matrix(X_train, defaults)
    target = y_train.to_numpy(dtype=np.float64)

    _save_model(1, {"mean_value": float(target.mean())})
    _save_model(2, {})

    # forêt aléatoire entraînée sur un échantillon
    rows = np.arange(len(matrix))
    if len(rows) > rf_config["max_train_rows"]:
        rng = np.random.default_rng(ml_config["random_state"])
        rows = rng.choice(len(matrix), size=rf_config["max_train_rows"], replace=False)

    forest = RandomForestRegressor(
        n_estimators=rf_config["n_estimators"],
        max_depth=rf_config["max_depth"],
        max_features=rf_config["max_features"],
        min_samples_leaf=rf_config["min_samples_leaf"],
        n_jobs=-1,
        random_state=ml_config["random_state"],
    )
    forest.fit(matrix[rows].astype(np.float32), target[rows])
    _save_model(4, {"estimator": forest})

    # en dernier : copy_X=False évite une copie mais modifie la matrice
    linear = LinearRegression(copy_X=False).fit(matrix, target)
    _save_model(3, {"estimator": linear})
