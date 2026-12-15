from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd
import s3fs
import yaml
import shutil
from dotenv import load_dotenv
from sklearn.model_selection import train_test_split

# Features pas importantes pour le modèle
DEFAULT_DROP_COLUMNS = (
    "tpep_pickup_datetime",
    "tpep_dropoff_datetime",
    "store_and_fwd_flag",
    "VendorID",
    "request_source",
    "row_id",
    "source_month",
)

# Features qui sont des composants directs de la cible "total_amount"
DEFAULT_TARGET_COMPONENT_COLUMNS = (
    "fare_amount",
    "extra",
    "mta_tax",
    "tip_amount",
    "tolls_amount",
    "improvement_surcharge",
    "congestion_surcharge",
    "Airport_fee",
    "airport_fee",
    "cbd_congestion_fee",
)


def create_rustfs_filesystem(
    config_path: str | Path = "config.yaml"
) -> tuple[s3fs.S3FileSystem, dict]:
    """
    Créer une connexion à RustFS.

    Parameters
    ----------
    config_path : str ou pathlib.Path, default="config.yaml"
        chemin vers le fichier de configuration YAML. Il doit définir "rustfs.endpoint".

    Returns
    -------
    tuple
        Un tuple contenant l'objet S3FileSystem et le dictionnaire de configuration.

    Raises
    ------
    FileNotFoundError
        si le fichier de configuration n'est pas trouvé.
    ValueError
        si l'endpoint, la clé d'accès ou la clé secrète sont manquants.
    """
    load_dotenv()

    config_file = Path(config_path)
    if not config_file.is_file():
        raise FileNotFoundError(f"Configuration file not found: {config_file}")

    with config_file.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file) or {}

    rustfs_config = config.get("rustfs", {})
    endpoint = rustfs_config.get("endpoint")
    access_key = os.getenv("S3_ACCESS_KEY")
    secret_key = os.getenv("S3_SECRET_KEY")

    missing_values = []
    if not endpoint:
        missing_values.append("rustfs.endpoint in config.yaml")
    if not access_key:
        missing_values.append("S3_ACCESS_KEY in .env")
    if not secret_key:
        missing_values.append("S3_SECRET_KEY in .env")
    if missing_values:
        raise ValueError("Missing configuration: " + ", ".join(missing_values))

    filesystem = s3fs.S3FileSystem(
        key=access_key,
        secret=secret_key,
        client_kwargs={"endpoint_url": endpoint},
        config_kwargs={
            "signature_version": "s3v4",
            "s3": {"addressing_style": "path"},
        },
    )

    return filesystem, config


def load_data_from_rustfs(
    config_path: str | Path = "config.yaml"
) -> pd.DataFrame:
    """
    Load and concatenate all Parquet files from the RustFS processed folder

    Parameters
    ----------
    config_path : str ou pathlib.Path, default="config.yaml"
        chemin vers le fichier de configuration YAML

    Returns
    -------
    pandas.DataFrame
        données concaténées de tous les fichiers Parquet trouvés dans le dossier RustFS configuré

    Raises
    ------
    ValueError
        si le fichier de configuration est manquant ou si les paramètres requis sont absents
    FileNotFoundError
        si aucun fichier Parquet n'est trouvé dans le dossier RustFS configuré
    """
    filesystem, config = create_rustfs_filesystem(config_path)
    rustfs_config = config.get("rustfs", {})

    bucket = rustfs_config.get("bucket_name")
    processed_dir = rustfs_config.get("processed_dir")
    if not bucket or not processed_dir:
        raise ValueError(
            "config.yaml must define rustfs.bucket_name and rustfs.processed_dir"
        )

    prefix = f"{bucket}/{processed_dir}".strip("/")
    parquet_files = sorted(
        path
        for path in filesystem.find(prefix)
        if path.lower().endswith(".parquet")
    )

    if not parquet_files:
        raise FileNotFoundError(
            f"No Parquet files found in RustFS folder: {prefix}"
        )

    print(f"Found {len(parquet_files)} Parquet file(s) in RustFS.")

    dataframes = [
        pd.read_parquet(path, engine="pyarrow", filesystem=filesystem)
        for path in parquet_files
    ]
    dataframe = pd.concat(dataframes, ignore_index=True)

    print(f"Loaded {len(dataframe):,} rows and {len(dataframe.columns)} columns.")
    return dataframe


def preprocess_data(
    dataframe: pd.DataFrame,
    drop_columns: Sequence[str] = DEFAULT_DROP_COLUMNS
) -> pd.DataFrame:
    """
    Ajouter des colonnes dérivées, puis supprimer les colonnes inutiles

    Parameters
    ----------
    dataframe : pandas.DataFrame
        données brutes
    drop_columns : sequence of str, default=DEFAULT_DROP_COLUMNS
        colonnes à supprimer

    Returns
    -------
    pandas.DataFrame
        copy du dataframe avec les colonnes dérivées ajoutées et les colonnes inutiles supprimées

    Raises
    ------
    KeyError
        si les colonnes requises sont absentes du dataframe
    """
    required_columns = {
        "tpep_pickup_datetime",
        "tpep_dropoff_datetime",
        "trip_distance",
    }
    missing_columns = required_columns.difference(dataframe.columns)
    if missing_columns:
        raise KeyError(
            "Missing required columns: " + ", ".join(sorted(missing_columns))
        )

    result = dataframe.copy()

    pickup = pd.to_datetime(result["tpep_pickup_datetime"], errors="coerce")
    dropoff = pd.to_datetime(result["tpep_dropoff_datetime"], errors="coerce")

    result["year"] = pickup.dt.year
    result["month"] = pickup.dt.month
    result["day"] = pickup.dt.day
    result["weekday"] = pickup.dt.weekday
    result["hour"] = pickup.dt.hour
    result["minute"] = pickup.dt.minute

    result["duration"] = (dropoff - pickup).dt.total_seconds() / 60

    valid_duration = result["duration"].where(result["duration"] > 0)
    result["mean_speed"] = result["trip_distance"] / valid_duration
    result["mean_speed"] = result["mean_speed"].replace([np.inf, -np.inf], np.nan)

    result = result.drop(columns=list(drop_columns), errors="ignore")
    return result


def split_data(
    dataframe: pd.DataFrame,
    target_column: str = "total_amount",
    test_size: float = 0.20,
    validation_size: float = 0.10,
    random_state: int = 42,
    drop_features: Sequence[str] = DEFAULT_TARGET_COMPONENT_COLUMNS
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series, pd.Series, pd.Series]:
    """
    séparer les données en ensembles d'entraînement, de validation et de test

    Parameters
    ----------
    dataframe : pandas.DataFrame
        données prétraitées
    target_column : str, default="total_amount"
        nom de la colonne cible
    test_size : float, default=0.20
        proportion de l'ensemble de données complet réservée pour l'ensemble de test
    validation_size : float, default=0.10
        proportion de l'ensemble de données complet réservée pour l'ensemble de validation
    random_state : int, default=42
        seed pour la reproductibilité du fractionnement
    drop_features : sequence of str, default=DEFAULT_TARGET_COMPONENT_COLUMNS
        colonnes à exclure des caractéristiques (features)

    Returns
    -------
    tuple
        "X_train, X_val, X_test, y_train, y_val, y_test"

    Raises
    ------
    KeyError
        si la colonne cible n'est pas trouvée dans le dataframe
    ValueError
        si test_size ou validation_size ne sont pas valide
    """
    if target_column not in dataframe.columns:
        raise KeyError(f"Target column not found: {target_column}")

    if not (0 < test_size < 1 and 0 < validation_size < 1):
        raise ValueError("test_size and validation_size must be between 0 and 1")
    if test_size + validation_size >= 1:
        raise ValueError("test_size + validation_size must be less than 1")

    data = dataframe.dropna(subset=[target_column]).copy()
    if data.empty:
        raise ValueError(f"No rows with a non-null target: {target_column}")

    y = data[target_column]
    X = data.drop(columns=[target_column, *drop_features], errors="ignore")

    if X.empty:
        raise ValueError("No feature columns remain after excluding the target and drop_features")

    X_train_val, X_test, y_train_val, y_test = train_test_split(
        X,
        y,
        test_size=test_size,
        random_state=random_state,
        shuffle=True,
    )

    validation_fraction_of_remaining = validation_size / (1 - test_size)

    X_train, X_val, y_train, y_val = train_test_split(
        X_train_val,
        y_train_val,
        test_size=validation_fraction_of_remaining,
        random_state=random_state,
        shuffle=True,
    )

    output_dir = Path("data/model_input")

    if output_dir.exists():
        shutil.rmtree(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)

    datasets = {
        "X_train": X_train,
        "X_val": X_val,
        "X_test": X_test,
        "y_train": y_train,
        "y_val": y_val,
        "y_test": y_test,
    }

    for name, data in datasets.items():
        if isinstance(data, pd.Series):
            data = data.to_frame()

        data.to_csv(output_dir / f"{name}.csv", index=True)

    return X_train, X_val, X_test, y_train, y_val, y_test


def main() -> None:
    raw_data = load_data_from_rustfs()
    processed_data = preprocess_data(raw_data)

    X_train, X_val, X_test, y_train, y_val, y_test = split_data(
        processed_data,
        target_column="total_amount",
    )

    print("\nSplit completed:")
    print(f"Train:      X={X_train.shape}, y={y_train.shape}")
    print(f"Validation: X={X_val.shape}, y={y_val.shape}")
    print(f"Test:       X={X_test.shape}, y={y_test.shape}")


if __name__ == "__main__":
    main()
