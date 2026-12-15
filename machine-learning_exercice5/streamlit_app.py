"""interface streamlit pour comparer les modèles de prédiction
des tarifs nyc taxi"""

from __future__ import annotations

from pathlib import Path
from typing import Any
import math
import sys

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st
from matplotlib.ticker import FormatStrFormatter
from sklearn.metrics import mean_squared_error
from sklearn.tree import plot_tree


def find_project_paths() -> tuple[Path, Path]:
    """trouver la racine du projet et le dossier contenant le pipeline"""
    search_locations = [Path.cwd(), Path(__file__).resolve().parent]
    visited: set[Path] = set()

    for location in search_locations:
        for candidate in (location, *location.parents):
            candidate = candidate.resolve()
            if candidate in visited:
                continue
            visited.add(candidate)

            # le pipeline peut être à la racine ou dans machine-learning_exercice5
            possible_pipeline_dirs = [
                candidate,
                candidate / "machine-learning_exercice5",
                Path(__file__).resolve().parent,
            ]
            for pipeline_dir in possible_pipeline_dirs:
                if (
                    (candidate / "data").is_dir()
                    and (pipeline_dir / "model_pipeline.py").is_file()
                ):
                    return candidate, pipeline_dir.resolve()

    locations = ", ".join(str(path.resolve()) for path in search_locations)
    raise FileNotFoundError(
        "Impossible de trouver la racine du projet. "
        "Il faut un dossier data/ et model_pipeline.py à la racine "
        "ou dans machine-learning_exercice5/. "
        f"Emplacements examinés : {locations}"
    )


# résoudre les chemins depuis la racine du projet, et non depuis le dossier courant
PROJECT_DIR, PIPELINE_DIR = find_project_paths()
for import_dir in (PROJECT_DIR, PIPELINE_DIR):
    if str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))

import model_pipeline as pipeline  # noqa: E402


MODEL_DIR = PROJECT_DIR / "data" / "model"
MODEL_INPUT_DIR = PROJECT_DIR / "data" / "model_input"
FEATURE_MEANS_FILE = MODEL_DIR / pipeline.FEATURE_MEANS_FILENAME

MODEL_LABELS = {
    "mean": "Baseline",
    "taxi_rules": "Standard Metered Fare",
    "linear": "Régression linéaire",
    "random_forest": "Random Forest",
}

MEAN_FEATURES = {"trip_distance", "duration", "mean_speed"}
TAXI_ZONE_LOOKUP_URL = (
    "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
)
PAYMENT_TYPE_LABELS = {
    0: "Flex fare",
    1: "Credit card",
    2: "Cash",
    3: "No charge",
    4: "Dispute",
    5: "Unknown",
    6: "Voided trip",
}
RATE_CODE_LABELS = {
    1: "Standard rate",
    2: "JFK",
    3: "Newark",
    4: "Nassau or Westchester",
    5: "Negotiated fare",
    6: "Group ride",
    99: "Null / unknown",
}
FEATURE_LABELS = {
    "payment_type": "Mode de paiement",
    "RatecodeID": "Type de tarif",
    "PULocationID": "Zone de départ",
    "DOLocationID": "Zone d'arrivée",
}


@st.cache_data(show_spinner=False)
def load_taxi_zone_lookup() -> dict[int, str]:
    """charger la correspondance officielle entre les ids et les zones TLC"""
    fallback = {
        1: "Newark Airport (EWR)",
        132: "JFK Airport (Queens)",
        138: "LaGuardia Airport (Queens)",
        161: "Midtown Center (Manhattan)",
    }
    try:
        zones = pd.read_csv(TAXI_ZONE_LOOKUP_URL)
        required_columns = {"LocationID", "Borough", "Zone"}
        if not required_columns.issubset(zones.columns):
            return fallback
        zones = zones.dropna(subset=["LocationID", "Zone"])
        return {
            int(row.LocationID): f"{row.Zone} ({row.Borough})"
            for row in zones.itertuples(index=False)
        }
    except Exception:
        return fallback


def display_feature_name(feature_name: str) -> str:
    """retourner un nom lisible pour une feature"""
    return FEATURE_LABELS.get(feature_name, feature_name)


def format_feature_value(
    feature_name: str,
    value: float,
    zone_lookup: dict[int, str],
) -> str:
    """afficher les codes catégoriels avec leur libellé"""
    numeric_value = float(value)
    if not math.isfinite(numeric_value):
        return str(value)

    if feature_name in {"payment_type", "RatecodeID", "PULocationID", "DOLocationID"}:
        code = int(round(numeric_value))
        if feature_name == "payment_type":
            label = PAYMENT_TYPE_LABELS.get(code, "Code inconnu")
        elif feature_name == "RatecodeID":
            label = RATE_CODE_LABELS.get(code, "Code inconnu")
        else:
            label = zone_lookup.get(code, "Zone inconnue")
        return f"{code} — {label}"

    return f"{numeric_value:g}"


def categorical_options(
    feature_name: str,
    default_value: float,
    zone_lookup: dict[int, str],
) -> list[int]:
    """construire les choix possibles pour les features catégorielles"""
    if feature_name == "payment_type":
        options = list(PAYMENT_TYPE_LABELS)
    elif feature_name == "RatecodeID":
        options = list(RATE_CODE_LABELS)
    elif feature_name in {"PULocationID", "DOLocationID"}:
        options = list(zone_lookup)
    else:
        return []

    default_code = int(round(float(default_value)))
    if default_code not in options:
        options.append(default_code)
    return sorted(set(options))


# vérifier les fichiers nécessaires avant de lancer les calculs

def get_file_signature(paths: list[Path]) -> tuple[tuple[str, int, int], ...]:
    """retourner une signature pour invalider le cache"""
    signature = []
    for path in paths:
        if path.exists():
            stat = path.stat()
            signature.append((str(path), stat.st_mtime_ns, stat.st_size))
        else:
            signature.append((str(path), -1, -1))
    return tuple(signature)


@st.cache_resource(show_spinner=False)
def load_artifacts(
    model_dir: str,
    signature: tuple[tuple[str, int, int], ...],
) -> dict[str, dict[str, Any]]:
    """charger les modèles entraînés"""
    del signature
    directory = Path(model_dir)
    return {
        model_name: joblib.load(directory / filename)
        for model_name, filename in pipeline.MODEL_FILENAMES.items()
    }


@st.cache_resource(show_spinner=False)
def load_feature_means(
    means_path: str,
    signature: tuple[tuple[str, int, int], ...],
) -> dict[str, Any]:
    """charger les moyennes des features calculées sur le train"""
    del signature
    return joblib.load(means_path)


@st.cache_data(show_spinner=False)
def load_validation_data(
    input_dir: str,
    signature: tuple[tuple[str, int, int], ...],
) -> tuple[pd.DataFrame, pd.Series]:
    """charger les features et la cible de validation"""
    del signature
    directory = Path(input_dir)
    X_val = pd.read_csv(directory / "X_val.csv", index_col=0)
    y_val_frame = pd.read_csv(directory / "y_val.csv", index_col=0)
    if y_val_frame.shape[1] == 0:
        raise ValueError("le fichier y_val.csv ne contient aucune colonne")
    y_val = pd.to_numeric(y_val_frame.iloc[:, 0], errors="coerce")
    valid = y_val.notna() & np.isfinite(y_val.to_numpy(dtype=float))
    X_valid = X_val.loc[valid].copy()
    y_valid = y_val.loc[valid].astype(float).rename("total_amount")
    return X_valid, y_valid


@st.cache_data(
    show_spinner="Calcul des prédictions et des métriques sur la validation..."
)
def calculate_validation_results(
    model_dir: str,
    input_dir: str,
    signature: tuple[tuple[str, int, int], ...],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """calculer les métriques et conserver les prédictions de validation"""
    del signature
    means = joblib.load(Path(model_dir) / pipeline.FEATURE_MEANS_FILENAME)
    X_val, y_val = load_validation_data(
        input_dir,
        get_file_signature(
            [Path(input_dir) / "X_val.csv", Path(input_dir) / "y_val.csv"]
        ),
    )

    metric_rows = []
    comparison = pd.DataFrame({"Prix réel moyen": y_val.to_numpy()})

    for model_name, filename in pipeline.MODEL_FILENAMES.items():
        artifact = joblib.load(Path(model_dir) / filename)
        predictions = pipeline._predict_in_batches(
            model_name,
            X_val,
            artifact,
            means,
        ).to_numpy(dtype=float)

        model_size_kb = (Path(model_dir) / filename).stat().st_size / 1024
        metric_rows.append(
            {
                "Modèle": MODEL_LABELS[model_name],
                "RMSE ($)": float(
                    np.sqrt(mean_squared_error(y_val, predictions))
                ),
                "Poids du modèle (Ko)": model_size_kb,
            }
        )
        comparison[f"{model_name}_prediction"] = predictions

    metrics = pd.DataFrame(metric_rows)
    return metrics, comparison


def build_price_buckets(
    comparison: pd.DataFrame,
    number_of_bins: int,
    binning_method: str,
) -> pd.DataFrame:
    """regrouper les prix réels et prédits selon les tranches du prix réel"""
    data = comparison.copy()
    actual = data["Prix réel moyen"]

    if actual.nunique() < 2:
        data["tranche"] = "prix unique"
    elif binning_method == "Quantiles équilibrés":
        data["tranche"] = pd.qcut(
            actual,
            q=number_of_bins,
            duplicates="drop",
        )
    else:
        minimum = float(actual.min())
        maximum = float(actual.max())
        edges = np.linspace(minimum, maximum, number_of_bins + 1)
        data["tranche"] = pd.cut(
            actual,
            bins=edges,
            include_lowest=True,
            duplicates="drop",
        )

    aggregation = {
        "Prix réel moyen": ("Prix réel moyen", "mean"),
        "Effectif": ("Prix réel moyen", "size"),
    }
    for model_name in pipeline.MODEL_FILENAMES:
        aggregation[MODEL_LABELS[model_name]] = (
            f"{model_name}_prediction",
            "mean",
        )

    summary = (
        data.groupby("tranche", observed=True)
        .agg(**aggregation)
        .reset_index()
    )
    summary["tranche"] = summary["tranche"].map(
        lambda interval: (
            f"{interval.left:.2f} – {interval.right:.2f}"
            if isinstance(interval, pd.Interval)
            else str(interval)
        )
    )
    return summary


def display_price_comparison(summary: pd.DataFrame) -> None:
    """afficher les prix moyens par tranche sous forme de graphique"""
    figure, axis = plt.subplots(figsize=(13, 6))
    positions = np.arange(len(summary))

    columns = ["Prix réel moyen", *MODEL_LABELS.values()]
    for column in columns:
        axis.plot(
            positions,
            summary[column],
            marker="o",
            linewidth=2,
            label=column,
        )

    axis.set_xticks(positions)
    axis.set_xticklabels(summary["tranche"], rotation=30, ha="right")
    axis.set_xlabel("Tranche du prix réel total_amount ($)")
    axis.set_ylabel("Prix moyen ($)")
    axis.yaxis.set_major_formatter(FormatStrFormatter("%.2f"))
    axis.set_title("Prix réel moyen et prix prédits moyens par tranche")
    axis.grid(axis="y", alpha=0.25)
    axis.legend()
    figure.tight_layout()
    st.pyplot(figure, width="stretch")
    plt.close(figure)


def display_taxi_rule() -> None:
    """expliquer la logique implémentée dans le modèle à règles"""
    st.subheader("Logique de calcul — Standard Metered Fare")
    st.markdown(
        "Le modèle estime d'abord les unités du compteur à partir de la "
        "distance, durée et vitesse moyenne. Il ajoute ensuite les "
        "composants tarifaires disponibles ou leurs valeurs par défaut."
    )

    st.latex(r"\text{Tarif compteur} = 3.00 + 0.70 \times N")
    st.latex(
        r"N = "
        r"\begin{cases}"
        r"\left\lceil \dfrac{d}{0.2} \right\rceil "
        r"& \text{si } v \geq 12 \text{ mph} \\"
        r"\left\lceil t \right\rceil & \text{sinon}"
        r"\end{cases}"
    )
    st.caption(
        "d : distance en miles · t : durée en minutes · "
        "v : vitesse moyenne en miles par heure"
    )
    st.latex(
        r"\text{Prédiction} = \text{Tarif compteur} + \text{improvement} "
        r"+ \text{MTA} + \text{extra} + \text{congestion} "
        r"+ \text{CBD} + \text{pourboire} + \text{péages}"
    )

    rule_terms = pd.DataFrame(
        [
            (
                "Tarif compteur",
                "3.00 + 0.70 × N",
                "Calculé à partir de la distance ou de la durée",
            ),
            ("improvement_surcharge", "1.00 $", "Valeur par défaut utilisée"),
            ("mta_tax", "0.50 $", "Valeur par défaut utilisée"),
            (
                "extra",
                "0.00 $, 1.00 $ ou 2.50 $",
                "Déduit de l'heure et du jour si absent",
            ),
            ("congestion_surcharge", "0.00 $", "Valeur par défaut utilisée"),
            ("cbd_congestion_fee", "0.00 $", "Valeur par défaut utilisée"),
            ("tip_amount", "0.00 $", "Valeur par défaut utilisée"),
            ("tolls_amount", "0.00 $", "Valeur par défaut utilisée"),
        ],
        columns=["Terme", "Valeur / calcul", "Règle appliquée"],
    )
    st.dataframe(rule_terms, hide_index=True, width="stretch")

    st.markdown(
        "**Calcul de `extra` lorsque la colonne est absente :** "
        "1.00 $ si l'heure est comprise entre 20 h et 6 h ; "
        "2.50 $ si le trajet a lieu un jour de semaine entre 16 h et 20 h ; "
        "0.00 $ sinon."
    )
    st.info(
        "Il s'agit de la logique d'estimation codée dans `model_pipeline.py`, "
        "pas d'une reconstitution exacte du compteur. La vitesse moyenne ne "
        "permet pas de connaître l'alternance réelle entre déplacement "
        "et attente. "
        "La colonne `Airport_fee` est exclue des features et n'est pas "
        "ajoutée "
        "par la règle actuelle."
    )


def display_linear_weights(
    artifacts: dict[str, dict[str, Any]],
    feature_columns: list[str],
) -> None:
    """afficher l'intercept et les coefficients de la régression linéaire"""
    st.subheader("Poids de la régression linéaire")
    estimator = artifacts["linear"]["estimator"]
    coefficients = np.asarray(estimator.coef_).reshape(-1)

    if len(coefficients) != len(feature_columns):
        st.warning(
            "Le nombre de coefficients et de features ne correspond pas"
        )
        return

    st.metric("Intercept", f"{float(estimator.intercept_):,.4f} $")
    weights = pd.DataFrame(
        {
            "Feature": [display_feature_name(name) for name in feature_columns],
            "Coefficient": coefficients,
            "Valeur absolue": np.abs(coefficients),
        }
    ).sort_values("Valeur absolue", ascending=False)
    st.dataframe(
        weights.style.format(
            {"Coefficient": "{:+.6f}", "Valeur absolue": "{:.6f}"}
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Chaque coefficient représente la variation prédite de `total_amount` "
        "pour une unité supplémentaire de la feature, toutes les autres "
        "étant constantes."
    )


def display_random_forest(
    artifacts: dict[str, dict[str, Any]],
    feature_columns: list[str],
) -> None:
    """afficher l'importance des features et un arbre de la forêt"""
    st.subheader("Random Forest")
    estimator = artifacts["random_forest"]["estimator"]
    trees = estimator.estimators_
    st.caption(
        f"Forêt entraînée avec {len(trees)} arbres et "
        f"{artifacts['random_forest'].get('training_rows', 'inconnu')} "
        "lignes."
    )

    importances = pd.DataFrame(
        {
            "Feature": [display_feature_name(name) for name in feature_columns],
            "Importance": estimator.feature_importances_,
        }
    ).sort_values("Importance", ascending=False)
    st.markdown("**Importance des features**")
    st.bar_chart(
        importances.head(15),
        x="Feature",
        y="Importance",
        horizontal=True,
        width="stretch",
    )

    tree_index = st.slider(
        "Arbre à afficher",
        min_value=1,
        max_value=len(trees),
        value=1,
        help="Sélectionne un arbre parmi les arbres de la forêt",
    )
    max_depth = st.slider(
        "Profondeur maximale affichée",
        min_value=1,
        max_value=6,
        value=3,
    )

    figure, axis = plt.subplots(figsize=(22, 10))
    plot_tree(
        trees[tree_index - 1],
        feature_names=feature_columns,
        filled=True,
        rounded=True,
        max_depth=max_depth,
        fontsize=8,
        ax=axis,
    )
    axis.set_title(
        f"Arbre {tree_index} — profondeur affichée : {max_depth}"
    )
    figure.tight_layout()
    st.pyplot(figure, width="stretch")
    plt.close(figure)
    st.caption(
        "Seul l'arbre sélectionné est dessiné : afficher les 100 arbres "
        "simultanément serait illisible. Augmente la profondeur pour voir "
        "davantage de niveaux."
    )


def parse_feature_values(
    raw_values: dict[str, str],
    defaults: pd.Series,
) -> pd.DataFrame:
    """remplacer les champs vides par les valeurs par défaut du train"""
    values: dict[str, float] = {}
    for feature_name, raw_value in raw_values.items():
        if raw_value.strip() == "":
            values[feature_name] = float(defaults[feature_name])
            continue

        try:
            value = float(raw_value.strip().replace(",", "."))
        except ValueError as error:
            raise ValueError(
                f"Valeur invalide pour {feature_name} : {raw_value}"
            ) from error

        if not math.isfinite(value):
            raise ValueError(f"La valeur de {feature_name} doit être finie")
        values[feature_name] = value

    return pd.DataFrame([values], columns=list(raw_values))


def display_interactive_prediction(
    artifacts: dict[str, dict[str, Any]],
    feature_defaults: dict[str, Any],
    zone_lookup: dict[int, str],
) -> None:
    """prédire en remplaçant les champs vides par la moyenne ou le mode du train"""
    st.subheader("Tester une prédiction")
    feature_columns = feature_defaults["feature_columns"]
    defaults: pd.Series = feature_defaults["defaults"].reindex(feature_columns)
    default_methods: dict[str, str] = feature_defaults["default_methods"]

    st.markdown(
        "Les champs sont volontairement vides. Une feature non renseignée "
        "reprend sa valeur par défaut calculée sur `X_train` : moyenne pour "
        "`trip_distance`, `duration` et `mean_speed`, mode pour les autres."
    )

    raw_values: dict[str, str] = {}
    with st.form("interactive_prediction_form"):
        columns = st.columns(3)
        for index, feature_name in enumerate(feature_columns):
            default_value = float(defaults[feature_name])
            with columns[index % 3]:
                if feature_name in {
                    "payment_type", "RatecodeID", "PULocationID", "DOLocationID"
                }:
                    options = categorical_options(
                        feature_name,
                        default_value,
                        zone_lookup,
                    )
                    selected_value = st.selectbox(
                        display_feature_name(feature_name),
                        options=[None, *options],
                        index=0,
                        format_func=lambda value, name=feature_name, default=default_value: (
                            f"Valeur par défaut : "
                            f"{format_feature_value(name, default, zone_lookup)}"
                            if value is None
                            else format_feature_value(name, float(value), zone_lookup)
                        ),
                        key=f"feature_input_{feature_name}",
                    )
                    raw_values[feature_name] = (
                        "" if selected_value is None else str(selected_value)
                    )
                else:
                    raw_values[feature_name] = st.text_input(
                        display_feature_name(feature_name),
                        value="",
                        placeholder=(
                            "vide = "
                            + format_feature_value(
                                feature_name,
                                default_value,
                                zone_lookup,
                            )
                        ),
                        key=f"feature_input_{feature_name}",
                    )
        submitted = st.form_submit_button("Calculer les quatre prédictions")

    if submitted:
        try:
            input_row = parse_feature_values(raw_values, defaults)
        except ValueError as error:
            st.error(str(error))
            return

        predictions = {}
        for model_name in pipeline.MODEL_FILENAMES:
            prediction = pipeline._predict_from_artifact(
                model_name,
                input_row,
                artifacts[model_name],
                feature_defaults,
            ).iloc[0]
            predictions[MODEL_LABELS[model_name]] = float(prediction)

        st.markdown("**Prix prédits**")
        result_columns = st.columns(len(predictions))
        for column, (model_label, prediction) in zip(
            result_columns, predictions.items()
        ):
            with column:
                st.metric(model_label, f"{prediction:,.2f} $")

        used_defaults = [
            feature_name
            for feature_name, raw_value in raw_values.items()
            if raw_value.strip() == ""
        ]
        st.caption(
            f"{len(used_defaults)} feature(s) ont utilisé leur valeur par défaut "
            f"du train sur {len(feature_columns)}."
        )
        with st.expander("Voir les valeurs réellement utilisées"):
            used_values = pd.DataFrame(
                {
                    "Feature": [
                        display_feature_name(name) for name in feature_columns
                    ],
                    "Valeur utilisée": [
                        format_feature_value(
                            name,
                            float(input_row.iloc[0][name]),
                            zone_lookup,
                        )
                        for name in feature_columns
                    ],
                    "Source": [
                        (
                            f"{default_methods[name]} de X_train"
                            if raw_values[name].strip() == ""
                            else "Valeur saisie"
                        )
                        for name in feature_columns
                    ],
                }
            )
            st.dataframe(used_values, hide_index=True, width="stretch")


def main() -> None:
    """afficher le tableau de bord des modèles de prédiction"""
    st.set_page_config(
        page_title="NYC Taxi — comparaison des modèles",
        page_icon="🚕",
        layout="wide",
    )
    st.title("NYC Taxi — comparaison et prédiction des tarifs")
    st.markdown(
        "Tableau de bord des modèles entraînés pour prédire `total_amount` "
        "à partir des caractéristiques d'une course."
    )

    expected_files = [
        MODEL_DIR / filename
        for filename in pipeline.MODEL_FILENAMES.values()
    ] + [FEATURE_MEANS_FILE]
    missing_files = [path for path in expected_files if not path.is_file()]
    if missing_files:
        st.error("Certains fichiers de modèles sont absents :")
        st.caption(f"Racine du projet détectée : `{PROJECT_DIR}`")
        for path in missing_files:
            st.write(f"- `{path}`")
        st.markdown(
            "Vérifie que les fichiers ont été générés dans le dossier "
            "`data/model` de cette racine. Depuis la racine du projet, exécute :"
        )
        st.code(
            "uv run python model_pipeline.py\n"
            "uv run streamlit run streamlit_app.py",
            language="powershell",
        )
        st.stop()

    model_signature = get_file_signature(expected_files)
    artifacts = load_artifacts(str(MODEL_DIR), model_signature)
    feature_defaults = load_feature_means(
        str(FEATURE_MEANS_FILE),
        get_file_signature([FEATURE_MEANS_FILE]),
    )
    zone_lookup = load_taxi_zone_lookup()

    validation_files = [
        MODEL_INPUT_DIR / "X_val.csv",
        MODEL_INPUT_DIR / "y_val.csv",
    ]
    validation_available = all(path.is_file() for path in validation_files)

    st.header("1. Évaluation des modèles")
    if validation_available:
        validation_signature = get_file_signature(
            expected_files + validation_files
        )
        try:
            metrics, comparison = calculate_validation_results(
                str(MODEL_DIR),
                str(MODEL_INPUT_DIR),
                validation_signature,
            )
            st.caption(
                f"Évaluation sur {len(comparison):,} courses de "
                "l'ensemble de validation"
            )
            st.dataframe(
                metrics.style.format(
                    {"RMSE ($)": "{:.2f}", "Poids du modèle (Ko)": "{:.2f}"}
                ),
                hide_index=True,
                width="stretch",
            )
            st.caption(
                "Le poids correspond à la taille du fichier modèle `.joblib` sauvegardé."
            )

            st.subheader("Prix moyen par tranche de prix réel")
            control_columns = st.columns(2)
            with control_columns[0]:
                number_of_bins = st.slider(
                    "Nombre de tranches",
                    min_value=5,
                    max_value=10,
                    value=5,
                )
            with control_columns[1]:
                binning_method = st.selectbox(
                    "Méthode de découpage",
                    ["Quantiles équilibrés", "Intervalles de même largeur"],
                )

            summary = build_price_buckets(
                comparison,
                number_of_bins,
                binning_method,
            )
            display_price_comparison(summary)
            price_columns = summary.select_dtypes(include="number").columns
            st.dataframe(
                summary.style.format({column: "{:.2f}" for column in price_columns}),
                hide_index=True,
                width="stretch",
            )
        except Exception as error:
            st.warning(
                "Impossible de calculer les métriques de validation : "
                f"{error}"
            )
    else:
        st.warning(
            "Les fichiers `X_val.csv` et `y_val.csv` sont nécessaires "
            "pour les métriques et le graphique. Les sections "
            "d'explication et de prédiction "
            "restent disponibles."
        )

    st.divider()
    st.header("2. Explication des modèles")
    display_taxi_rule()

    st.divider()
    display_linear_weights(artifacts, feature_defaults["feature_columns"])

    st.divider()
    display_random_forest(artifacts, feature_defaults["feature_columns"])

    st.divider()
    st.header("3. Valeurs par défaut des features")
    defaults: pd.Series = feature_defaults["defaults"].reindex(
        feature_defaults["feature_columns"]
    )
    methods: dict[str, str] = feature_defaults["default_methods"]
    defaults_table = pd.DataFrame(
        {
            "Feature": [
                display_feature_name(name)
                for name in feature_defaults["feature_columns"]
            ],
            "Méthode": [
                methods[name] for name in feature_defaults["feature_columns"]
            ],
            "Valeur par défaut": [
                format_feature_value(name, float(defaults[name]), zone_lookup)
                for name in feature_defaults["feature_columns"]
            ],
        }
    )
    st.caption(
        "Moyenne pour trip_distance, duration et mean_speed ; mode pour "
        "toutes les autres features. Les statistiques sont calculées sur X_train."
    )
    st.dataframe(defaults_table, hide_index=True, width="stretch")

    st.divider()
    display_interactive_prediction(artifacts, feature_defaults, zone_lookup)


if __name__ == "__main__":
    main()
