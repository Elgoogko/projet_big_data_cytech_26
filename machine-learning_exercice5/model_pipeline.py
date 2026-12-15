"""fonctions d'entraînement et de prédiction pour le projet nyc taxi

le module charge les jeux de données créés par data_pipeline.py, entraîne les
modèles, évalue leurs performances sur l'ensemble de validation et sauvegarde
les prédictions de l'ensemble de test

les valeurs par défaut des features sont calculées uniquement sur X_train et servent de
valeurs de remplacement communes à tous les modèles
"""

from __future__ import annotations

import argparse
import gc
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_squared_error


MODEL_DIR = Path("data/model")
MODEL_OUTPUT_DIR = Path("data/model_output")
MODEL_INPUT_DIR = Path("data/model_input")
FEATURE_MEANS_FILENAME = "feature_means.joblib"
MEAN_FEATURES = ("trip_distance", "duration", "mean_speed")

# limites de taille pour entraîner la forêt aléatoire sur un échantillon
MAX_RANDOM_FOREST_TRAIN_ROWS = 200_000
PREDICTION_BATCH_SIZE = 100_000
RANDOM_STATE = 42
DEFAULT_N_ESTIMATORS = 10
DEFAULT_MAX_DEPTH = 5
DEFAULT_MAX_FEATURES = 0.5

MODEL_FILENAMES = {
    "mean": "mean_baseline.joblib",
    "taxi_rules": "taxi_fare_rules.joblib",
    "linear": "linear_regression.joblib",
    "random_forest": "random_forest.joblib",
}


def _positive_int(value: str) -> int:
    """convertir une valeur en entier strictement positif"""
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("la valeur doit être un entier") from error
    if parsed <= 0:
        raise argparse.ArgumentTypeError("la valeur doit être strictement positive")
    return parsed


def _parse_max_depth(value: str) -> int | None:
    """convertir la profondeur maximale ou accepter none"""
    if value.lower() in {"none", "null"}:
        return None
    return _positive_int(value)


def _parse_max_features(value: str) -> int | float | str | None:
    """convertir max_features selon les formats acceptés par scikit-learn"""
    normalized_value = value.lower()
    if normalized_value in {"none", "null"}:
        return None
    if normalized_value in {"sqrt", "log2"}:
        return normalized_value

    try:
        if any(character in normalized_value for character in ".e"):
            parsed: int | float = float(normalized_value)
        else:
            parsed = int(normalized_value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "utiliser un entier, un flottant, sqrt, log2 ou none"
        ) from error

    if isinstance(parsed, int) and parsed < 1:
        raise argparse.ArgumentTypeError("un max_features entier doit être supérieur ou égal à 1")
    if isinstance(parsed, float) and not 0.0 < parsed <= 1.0:
        raise argparse.ArgumentTypeError("un max_features flottant doit être compris entre 0 et 1")
    return parsed


def _as_target_series(
    y: pd.Series | pd.DataFrame | np.ndarray,
) -> pd.Series:
    """convertir la target en série numérique à une seule dimension"""
    if isinstance(y, pd.DataFrame):
        if y.shape[1] != 1:
            raise ValueError("y doit contenir exactement une colonne")
        y = y.iloc[:, 0]
    elif isinstance(y, np.ndarray):
        y = pd.Series(y)

    if not isinstance(y, pd.Series):
        raise TypeError("y doit être une série, un dataframe à une colonne ou un ndarray")

    target = pd.to_numeric(y, errors="coerce").astype(np.float64)
    if target.isna().any():
        raise ValueError("y contient des valeurs manquantes ou non numériques")
    if not np.isfinite(target.to_numpy()).all():
        raise ValueError("y contient des valeurs infinies")
    return target


def _numeric_frame(X: pd.DataFrame) -> pd.DataFrame:
    """convertir les features en valeurs numériques et remplacer les infinis par nan"""
    if not isinstance(X, pd.DataFrame):
        raise TypeError("X doit être un pandas DataFrame")
    if X.empty or X.shape[1] == 0:
        raise ValueError("X doit contenir au moins une feature")

    result = X.copy()
    for column in result.columns:
        result[column] = pd.to_numeric(result[column], errors="coerce")
    return result.replace([np.inf, -np.inf], np.nan)


def _compute_and_save_feature_means(
    X_train: pd.DataFrame,
    model_dir: str | Path = MODEL_DIR,
) -> dict[str, Any]:
    """calculer les valeurs par défaut des features sur le train et les sauvegarder"""
    numeric_X = _numeric_frame(X_train)
    feature_columns = list(numeric_X.columns)
    mean_columns = [name for name in MEAN_FEATURES if name in feature_columns]
    mode_columns = [name for name in feature_columns if name not in MEAN_FEATURES]

    feature_means = (
        numeric_X[mean_columns].mean(axis=0).fillna(0.0).astype(np.float64)
        if mean_columns
        else pd.Series(dtype=np.float64)
    )

    mode_values: dict[str, float] = {}
    for feature_name in mode_columns:
        non_missing = numeric_X[feature_name].dropna()
        modes = non_missing.mode()
        mode_values[feature_name] = (
            float(modes.iloc[0]) if not modes.empty else 0.0
        )
    feature_modes = pd.Series(mode_values, dtype=np.float64)

    defaults = pd.Series(index=feature_columns, dtype=np.float64)
    default_methods: dict[str, str] = {}
    for feature_name in feature_columns:
        if feature_name in MEAN_FEATURES:
            defaults[feature_name] = float(feature_means[feature_name])
            default_methods[feature_name] = "Moyenne"
        else:
            defaults[feature_name] = float(feature_modes[feature_name])
            default_methods[feature_name] = "Mode"

    payload = {
        "feature_columns": feature_columns,
        "means": feature_means,
        "modes": feature_modes,
        "defaults": defaults,
        "default_methods": default_methods,
    }

    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(payload, model_dir / FEATURE_MEANS_FILENAME)
    return payload


def _impute_with_saved_means(
    X: pd.DataFrame,
    feature_means: dict[str, Any],
) -> pd.DataFrame:
    """aligner les features et remplacer les valeurs manquantes par les valeurs par défaut"""
    columns = feature_means["feature_columns"]
    defaults: pd.Series = feature_means.get(
        "defaults",
        feature_means.get("means", pd.Series(dtype=np.float64)),
    )

    # les features absentes sont créées et les features inconnues sont ignorées
    numeric_X = _numeric_frame(X).reindex(columns=columns)
    numeric_X = numeric_X.fillna(defaults.reindex(columns).fillna(0.0))

    # forcer un type réel évite une matrice bool transmise au solveur de régression
    return numeric_X.astype(np.float64, copy=False)


def _model_path(model_name: str, model_dir: str | Path = MODEL_DIR) -> Path:
    """construire le chemin du fichier d'un modèle"""
    if model_name not in MODEL_FILENAMES:
        valid_names = ", ".join(MODEL_FILENAMES)
        raise ValueError(f"modèle inconnu : {model_name}, choix possibles : {valid_names}")
    return Path(model_dir) / MODEL_FILENAMES[model_name]


def _fit_model(
    model_name: str,
    X_train_filled: pd.DataFrame,
    y_train: pd.Series,
    feature_columns: list[str],
    target_name: str,
    model_dir: str | Path,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    max_depth: int | None = DEFAULT_MAX_DEPTH,
    max_features: int | float | str | None = DEFAULT_MAX_FEATURES,
) -> Path:
    """entraîner un modèle et écraser son ancien fichier s'il existe"""
    if model_name == "mean":
        # le modèle de moyenne ne nécessite pas de conserver toutes les features
        artifact = {
            "model_name": model_name,
            "mean_value": float(y_train.mean()),
            "feature_columns": feature_columns,
            "target_name": target_name,
        }

    elif model_name == "linear":
        estimator = LinearRegression()
        X_fit_array = X_train_filled.to_numpy(dtype=np.float64, copy=False)
        y_fit_array = y_train.to_numpy(dtype=np.float64, copy=False)
        estimator.fit(X_fit_array, y_fit_array)

        artifact = {
            "model_name": model_name,
            "estimator": estimator,
            "feature_columns": feature_columns,
            "target_name": target_name,
            "training_rows": len(X_train_filled),
        }

    elif model_name == "random_forest":
        # limiter le nombre de lignes pour maîtriser le temps et la mémoire
        X_fit = X_train_filled
        y_fit = y_train
        if len(X_fit) > MAX_RANDOM_FOREST_TRAIN_ROWS:
            rng = np.random.default_rng(RANDOM_STATE)
            sampled_positions = rng.choice(
                len(X_fit),
                size=MAX_RANDOM_FOREST_TRAIN_ROWS,
                replace=False,
            )
            X_fit = X_fit.iloc[sampled_positions]
            y_fit = y_fit.iloc[sampled_positions]

        estimator = RandomForestRegressor(
            n_estimators=n_estimators,
            max_depth=max_depth,
            max_features=max_features,
            min_samples_leaf=2,
            n_jobs=-1,
            random_state=RANDOM_STATE,
        )
        estimator.fit(
            X_fit.to_numpy(dtype=np.float32, copy=False),
            y_fit.to_numpy(dtype=np.float64, copy=False),
        )

        artifact = {
            "model_name": model_name,
            "estimator": estimator,
            "feature_columns": feature_columns,
            "target_name": target_name,
            "training_rows": len(X_fit),
        }

    elif model_name == "taxi_rules":
        # ce modèle applique des règles fixes et ne cherche pas à apprendre des coefficients
        artifact = {
            "model_name": model_name,
            "feature_columns": feature_columns,
            "target_name": target_name,
            "fare_rule": "nyc standard metered fare",
        }

    else:
        raise ValueError(f"modèle non pris en charge : {model_name}")

    model_dir = Path(model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    path = _model_path(model_name, model_dir)
    joblib.dump(artifact, path)
    return path


def train_model(
    model_name: str,
    X_train: pd.DataFrame,
    y_train: pd.Series | pd.DataFrame | np.ndarray,
    *,
    target_name: str = "total_amount",
    model_dir: str | Path = MODEL_DIR,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    max_depth: int | None = DEFAULT_MAX_DEPTH,
    max_features: int | float | str | None = DEFAULT_MAX_FEATURES,
) -> Path:
    """entraîner un modèle et sauvegarder ses paramètres

    paramètres
    ----------
    model_name : str
        nom du modèle : mean, linear, random_forest ou taxi_rules
    X_train : pandas.DataFrame
        features de l'ensemble d'entraînement
    y_train : pandas.Series, pandas.DataFrame ou numpy.ndarray
        target de l'ensemble d'entraînement
    target_name : str, défaut total_amount
        nom de la target conservé dans les métadonnées
    model_dir : str ou pathlib.Path
        dossier de sauvegarde des modèles et des moyennes

    retourne
    -------
    pathlib.Path
        chemin du modèle sauvegardé

    notes
    -----
    les valeurs par défaut sont recalculées à chaque appel à partir de X_train
    il est préférable d'utiliser train_all_models pour conserver les mêmes valeurs par défaut
    pour tous les modèles
    """
    target = _as_target_series(y_train)
    if len(X_train) != len(target):
        raise ValueError("X_train et y_train doivent avoir le même nombre de lignes")

    feature_means = _compute_and_save_feature_means(X_train, model_dir)
    X_filled = _impute_with_saved_means(X_train, feature_means)

    return _fit_model(
        model_name=model_name,
        X_train_filled=X_filled,
        y_train=target,
        feature_columns=feature_means["feature_columns"],
        target_name=target_name,
        model_dir=model_dir,
        n_estimators=n_estimators,
        max_depth=max_depth,
        max_features=max_features,
    )


def train_all_models(
    X_train: pd.DataFrame,
    y_train: pd.Series | pd.DataFrame | np.ndarray,
    *,
    target_name: str = "total_amount",
    model_dir: str | Path = MODEL_DIR,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    max_depth: int | None = DEFAULT_MAX_DEPTH,
    max_features: int | float | str | None = DEFAULT_MAX_FEATURES,
) -> dict[str, Path]:
    """entraîner tous les modèles avec les mêmes valeurs par défaut de features"""
    target = _as_target_series(y_train)
    if len(X_train) != len(target):
        raise ValueError("X_train et y_train doivent avoir le même nombre de lignes")

    # les valeurs par défaut sont calculées une seule fois pour tous les modèles
    feature_means = _compute_and_save_feature_means(X_train, model_dir)
    X_filled = _impute_with_saved_means(X_train, feature_means)

    saved_paths = {}
    for model_name in MODEL_FILENAMES:
        saved_paths[model_name] = _fit_model(
            model_name=model_name,
            X_train_filled=X_filled,
            y_train=target,
            feature_columns=feature_means["feature_columns"],
            target_name=target_name,
            model_dir=model_dir,
            n_estimators=n_estimators,
            max_depth=max_depth,
            max_features=max_features,
        )
    return saved_paths


def _column_or_default(
    X: pd.DataFrame,
    column: str,
    default: float,
) -> pd.Series:
    """récupérer une colonne numérique ou utiliser sa valeur par défaut"""
    if column in X.columns:
        return pd.to_numeric(X[column], errors="coerce").fillna(default).astype(float)
    return pd.Series(default, index=X.index, dtype=float)


def _predict_standard_taxi_fare(
    X: pd.DataFrame,
    original_X: pd.DataFrame | None = None,
) -> np.ndarray:
    """estimer le tarif standard à partir des informations disponibles

    la durée et la distance totales ne permettent pas de reproduire exactement
    le compteur, car celui-ci combine les fractions de distance et de temps
    selon la vitesse instantanée
    """
    if "trip_distance" not in X.columns or "duration" not in X.columns:
        raise ValueError("le modèle taxi_rules nécessite trip_distance et duration")

    source_X = original_X if original_X is not None else X
    distance = _column_or_default(X, "trip_distance", 0.0).clip(lower=0.0)
    duration_minutes = _column_or_default(X, "duration", 0.0).clip(lower=0.0)

    if "mean_speed" in X.columns:
        # data_pipeline.py exprime mean_speed en miles par minute
        speed_mph = _column_or_default(X, "mean_speed", 0.0) * 60.0
    else:
        duration_hours = duration_minutes / 60.0
        speed_mph = distance.div(duration_hours.where(duration_hours > 0, np.nan))
        speed_mph = speed_mph.fillna(0.0)

    # approximation du compteur à partir de la vitesse moyenne du trajet
    distance_units = np.ceil(distance / 0.2)
    time_units = np.ceil(duration_minutes)
    meter_units = pd.Series(
        np.where(speed_mph >= 12.0, distance_units, time_units),
        index=X.index,
        dtype=float,
    )
    metered_fare = 3.00 + 0.70 * meter_units

    # les composantes de prix éventuellement présentes sont utilisées, sinon leur défaut est appliqué
    improvement = _column_or_default(source_X, "improvement_surcharge", 1.00)
    mta_state = _column_or_default(source_X, "mta_tax", 0.50)
    tip = _column_or_default(source_X, "tip_amount", 0.00)
    tolls = _column_or_default(source_X, "tolls_amount", 0.00)
    congestion = _column_or_default(source_X, "congestion_surcharge", 0.00)
    cbd_fee = _column_or_default(source_X, "cbd_congestion_fee", 0.00)

    # extra est déduit de l'heure et du jour si la colonne n'est pas disponible
    if "extra" in source_X.columns:
        extra = _column_or_default(source_X, "extra", 0.00)
    elif {"hour", "weekday"}.issubset(X.columns):
        hour = _column_or_default(X, "hour", 12.0)
        weekday = _column_or_default(X, "weekday", 5.0)
        night_surcharge = ((hour >= 20.0) | (hour < 6.0)).astype(float) * 1.00
        rush_surcharge = (
            (weekday < 5.0) & (hour >= 16.0) & (hour < 20.0)
        ).astype(float) * 2.50
        extra = night_surcharge + rush_surcharge
    else:
        extra = pd.Series(0.0, index=X.index)

    # les suppléments géographiques non identifiables avec les features disponibles restent à zéro
    prediction = (
        metered_fare
        + improvement
        + mta_state
        + extra
        + congestion
        + cbd_fee
        + tip
        + tolls
    )
    return prediction.to_numpy(dtype=np.float64)


def _predict_from_artifact(
    model_name: str,
    X_predict: pd.DataFrame,
    artifact: dict[str, Any],
    feature_means: dict[str, Any],
) -> pd.Series:
    """effectuer une prédiction à partir d'un modèle et des moyennes sauvegardées"""
    if model_name == "mean":
        predictions = np.full(
            len(X_predict),
            artifact["mean_value"],
            dtype=np.float64,
        )
    else:
        X_filled = _impute_with_saved_means(X_predict, feature_means)

        if model_name == "linear":
            predictions = artifact["estimator"].predict(
                X_filled.to_numpy(dtype=np.float64, copy=False)
            )
        elif model_name == "random_forest":
            predictions = artifact["estimator"].predict(
                X_filled.to_numpy(dtype=np.float32, copy=False)
            )
        elif model_name == "taxi_rules":
            predictions = _predict_standard_taxi_fare(X_filled, X_predict)
        else:
            raise ValueError(f"modèle non pris en charge : {model_name}")

    return pd.Series(
        np.asarray(predictions, dtype=np.float64),
        index=X_predict.index,
        name="prediction",
    )


def _predict_in_batches(
    model_name: str,
    X_predict: pd.DataFrame,
    artifact: dict[str, Any],
    feature_means: dict[str, Any],
) -> pd.Series:
    """prédire par lots afin de limiter la mémoire utilisée"""
    batch_size = PREDICTION_BATCH_SIZE
    predictions = np.empty(len(X_predict), dtype=np.float64)

    for start in range(0, len(X_predict), batch_size):
        end = min(start + batch_size, len(X_predict))
        X_batch = X_predict.iloc[start:end]
        predictions[start:end] = _predict_from_artifact(
            model_name,
            X_batch,
            artifact,
            feature_means,
        ).to_numpy()

    return pd.Series(predictions, index=X_predict.index, name="prediction")


def predict_model(
    model_name: str,
    X_predict: pd.DataFrame | None = None,
    *,
    input_path: str | Path | None = None,
    output_dir: str | Path = MODEL_OUTPUT_DIR,
    model_dir: str | Path = MODEL_DIR,
    output_filename: str | None = None,
) -> pd.Series:
    """charger un modèle, prédire et sauvegarder les résultats

    si X_predict n'est pas fourni, les features sont chargées depuis X_test.csv
    les valeurs manquantes sont remplacées par les valeurs par défaut sauvegardées au train
    """
    model_path = _model_path(model_name, model_dir)
    if not model_path.is_file():
        raise FileNotFoundError(f"modèle introuvable : {model_path}")

    means_path = Path(model_dir) / FEATURE_MEANS_FILENAME
    if not means_path.is_file():
        raise FileNotFoundError(f"moyennes des features introuvables : {means_path}")

    if X_predict is None:
        csv_path = Path(input_path) if input_path is not None else MODEL_INPUT_DIR / "X_test.csv"
        if not csv_path.is_file():
            raise FileNotFoundError(f"fichier de prédiction introuvable : {csv_path}")
        X_predict = pd.read_csv(csv_path, index_col=0)

    artifact = joblib.load(model_path)
    feature_means = joblib.load(means_path)
    predictions = _predict_in_batches(
        model_name,
        X_predict,
        artifact,
        feature_means,
    )

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = output_filename or f"{model_name}_predictions.csv"
    predictions.to_frame().to_csv(output_dir / filename, index=True)
    return predictions


def predict_all_models(
    X_predict: pd.DataFrame | None = None,
    *,
    input_path: str | Path | None = None,
    output_dir: str | Path = MODEL_OUTPUT_DIR,
    model_dir: str | Path = MODEL_DIR,
) -> dict[str, pd.Series]:
    """prédire avec tous les modèles et sauvegarder les résultats"""
    return {
        model_name: predict_model(
            model_name,
            X_predict,
            input_path=input_path,
            output_dir=output_dir,
            model_dir=model_dir,
        )
        for model_name in MODEL_FILENAMES
    }


def evaluate_all_models(
    X_val: pd.DataFrame,
    y_val: pd.Series | pd.DataFrame | np.ndarray,
    *,
    model_dir: str | Path = MODEL_DIR,
) -> dict[str, float]:
    """calculer le rmse de tous les modèles sur l'ensemble de validation"""
    target = _as_target_series(y_val)
    if len(X_val) != len(target):
        raise ValueError("X_val et y_val doivent avoir le même nombre de lignes")

    means_path = Path(model_dir) / FEATURE_MEANS_FILENAME
    if not means_path.is_file():
        raise FileNotFoundError(f"moyennes des features introuvables : {means_path}")
    feature_means = joblib.load(means_path)

    scores = {}
    for model_name in MODEL_FILENAMES:
        model_path = _model_path(model_name, model_dir)
        if not model_path.is_file():
            raise FileNotFoundError(f"modèle introuvable : {model_path}")
        artifact = joblib.load(model_path)
        predictions = _predict_in_batches(
            model_name,
            X_val,
            artifact,
            feature_means,
        )
        scores[model_name] = float(
            np.sqrt(mean_squared_error(target.to_numpy(), predictions.to_numpy()))
        )
    return scores


def train_all_models_from_csv(
    *,
    input_dir: str | Path = MODEL_INPUT_DIR,
    model_dir: str | Path = MODEL_DIR,
    n_estimators: int = DEFAULT_N_ESTIMATORS,
    max_depth: int | None = DEFAULT_MAX_DEPTH,
    max_features: int | float | str | None = DEFAULT_MAX_FEATURES,
) -> dict[str, Path]:
    """charger X_train et y_train depuis les csv puis entraîner tous les modèles"""
    input_dir = Path(input_dir)
    X_train = pd.read_csv(input_dir / "X_train.csv", index_col=0)
    y_train = pd.read_csv(input_dir / "y_train.csv", index_col=0).iloc[:, 0]
    return train_all_models(
        X_train,
        y_train,
        model_dir=model_dir,
        n_estimators=n_estimators,
        max_depth=max_depth,
        max_features=max_features,
    )


def _load_validation_data(
    input_dir: str | Path = MODEL_INPUT_DIR,
) -> tuple[pd.DataFrame, pd.Series]:
    """charger les features et la target de validation"""
    input_dir = Path(input_dir)
    X_val = pd.read_csv(input_dir / "X_val.csv", index_col=0)
    y_val = pd.read_csv(input_dir / "y_val.csv", index_col=0).iloc[:, 0]
    return X_val, y_val


def _load_test_features(
    input_dir: str | Path = MODEL_INPUT_DIR,
) -> pd.DataFrame:
    """charger les features de test"""
    input_dir = Path(input_dir)
    return pd.read_csv(input_dir / "X_test.csv", index_col=0)


def _print_training_summary(
    feature_means: dict[str, Any],
    scores: dict[str, float],
) -> None:
    """afficher le nombre de features, leurs valeurs par défaut et les rmse"""
    defaults: pd.Series = feature_means["defaults"]
    methods: dict[str, str] = feature_means["default_methods"]
    print(f"nombre de features : {len(feature_means['feature_columns'])}")
    print("valeurs par défaut des features :")
    for feature_name in feature_means["feature_columns"]:
        print(
            f"  {feature_name} : {defaults[feature_name]:.6g} "
            f"({methods[feature_name].lower()})"
        )

    print("\nrmse sur l'ensemble de validation :")
    for model_name, rmse in scores.items():
        print(f"  {model_name} : {rmse:.4f}")


def main() -> None:
    """entraîner tous les modèles, afficher leurs rmse et sauvegarder les prédictions de test"""
    parser = argparse.ArgumentParser(
        description="entraîner et évaluer les modèles de prédiction des tarifs nyc taxi"
    )
    parser.add_argument(
        "--n-estimators",
        type=_positive_int,
        default=DEFAULT_N_ESTIMATORS,
        help=f"nombre d'arbres du random forest (défaut : {DEFAULT_N_ESTIMATORS})",
    )
    parser.add_argument(
        "--max-depth",
        type=_parse_max_depth,
        default=DEFAULT_MAX_DEPTH,
        help=f"profondeur maximale des arbres, ou none (défaut : {DEFAULT_MAX_DEPTH})",
    )
    parser.add_argument(
        "--max-features",
        type=_parse_max_features,
        default=DEFAULT_MAX_FEATURES,
        help=(
            "nombre ou proportion de features, sqrt, log2 ou none "
            f"(défaut : {DEFAULT_MAX_FEATURES})"
        ),
    )
    args = parser.parse_args()

    # charger uniquement le train pour limiter la mémoire utilisée
    X_train = pd.read_csv(MODEL_INPUT_DIR / "X_train.csv", index_col=0)
    y_train = pd.read_csv(MODEL_INPUT_DIR / "y_train.csv", index_col=0).iloc[:, 0]

    train_all_models(
        X_train,
        y_train,
        n_estimators=args.n_estimators,
        max_depth=args.max_depth,
        max_features=args.max_features,
    )

    # libérer le train avant de charger les autres ensembles
    del X_train, y_train
    gc.collect()

    X_val, y_val = _load_validation_data()
    feature_defaults = joblib.load(MODEL_DIR / FEATURE_MEANS_FILENAME)
    scores = evaluate_all_models(X_val, y_val)
    _print_training_summary(feature_defaults, scores)

    # libérer la validation avant de charger le test
    del X_val, y_val
    gc.collect()

    X_test = _load_test_features()
    predict_all_models(X_test)


if __name__ == "__main__":
    main()
