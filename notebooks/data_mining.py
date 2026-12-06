import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo

    return (mo,)


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # Data Mining

    Ce marimo a pour but d'explorer les données afin de choisir les features utiles pour la prédiction des prix.

    La consigne nous indique de prédire le prix payé. Parmi les features qui concernent le prix, nous avons:
    - fare_amount: prix de course par rapport au temps et distance
    - tip_amount: pourboire
    - tolls_amount: prix de péage
    - total_amount: prix total
    - d'autres frais et charges

    Les 2 features les plus intéressantes sont fare_amount et total_amount, elles vont être nos objectifs.
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    Connexion à RustFS
    """)
    return


@app.cell
def _():
    import os
    import yaml
    import s3fs
    import pandas as pd
    import matplotlib.pyplot as plt

    from dotenv import load_dotenv

    load_dotenv()

    with open("config.yaml", "r") as f:
        config = yaml.safe_load(f)

    fs = s3fs.S3FileSystem(
        key=os.getenv("AWS_ACCESS_KEY"),
        secret=os.getenv("AWS_SECRET_KEY"),
        client_kwargs={
            "endpoint_url": config["rustfs"]["endpoint"],
        },
        config_kwargs={
            "signature_version": "s3v4",
            "s3": {
                "addressing_style": "path"
            }
        }
    )

    print("Connexion à RustFS configurée.")
    return config, fs, pd, plt


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    Récuperer le dernier parquet et transformer en DataFrame
    """)
    return


@app.cell
def _(config, fs, pd):
    bucket = config["rustfs"]["bucket_name"]
    processed_dir = config["rustfs"]["processed_dir"]

    prefix = f"{bucket}/{processed_dir}"

    parquet_files = [
        path
        for path in fs.find(prefix)
        if path.endswith(".parquet")
    ]


    if not parquet_files:
        raise FileNotFoundError("Aucun fichier Parquet trouvé dans RustFS.")

    dataframes = [pd.read_parquet(path, engine="pyarrow", filesystem=fs) for path in parquet_files]

    df = pd.concat(dataframes, ignore_index=True)
    return (df,)


@app.cell
def _(df):
    df.head()
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    Séparer les colonnes temporelles en colonnes: year, month, day, weekday, hour and minute.
    Ajout des colonnes: duration, mean_speed
    """)
    return


@app.cell
def _(df):
    df["year"] = df["tpep_pickup_datetime"].dt.year
    df["month"] = df["tpep_pickup_datetime"].dt.month
    df["day"] = df["tpep_pickup_datetime"].dt.day
    df["weekday"] = df["tpep_pickup_datetime"].dt.weekday
    df["hour"] = df["tpep_pickup_datetime"].dt.hour
    df["minute"] = df["tpep_pickup_datetime"].dt.minute

    df["duration"] = (df["tpep_dropoff_datetime"] - df["tpep_pickup_datetime"]).dt.total_seconds() / 60
    df["mean_speed"] = df["trip_distance"] / df["duration"]

    df.drop(columns=["tpep_pickup_datetime", "tpep_dropoff_datetime", "store_and_fwd_flag", "VendorID", "request_source", "row_id"], inplace=True)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # Résumé des données
    """)
    return


@app.cell
def _(df):
    df.head()
    return


@app.cell
def _(df):
    df.info()
    return


@app.cell
def _(df):
    df.describe().round(2)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # Matrice de corrélation
    """)
    return


@app.cell
def _(df, plt):
    # Sélectionner uniquement les colonnes numériques
    df_corr = df.copy()

    corr = df_corr.corr(numeric_only=True)

    # Affichage
    _fig, _ax = plt.subplots(figsize=(12, 8))

    im = _ax.imshow(corr, cmap="coolwarm", vmin=-1, vmax=1)

    # Noms des variables
    _ax.set_xticks(range(len(corr.columns)))
    _ax.set_yticks(range(len(corr.columns)))

    _ax.set_xticklabels(corr.columns, rotation=45, ha="right")
    _ax.set_yticklabels(corr.columns)

    # Afficher les coefficients dans les cases
    for i in range(len(corr.columns)):
        for j in range(len(corr.columns)):
            _ax.text(j, i, f"{corr.iloc[i, j]:.2f}",
                    ha="center", va="center", fontsize=8)

    # Barre de couleur
    _fig.colorbar(im, ax=_ax, label="Coefficient de corrélation")

    _ax.set_title("Matrice de corrélation des données NYC Taxi")
    _fig.tight_layout()

    plt.show()
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    La plupart des colonnes ont peu de corrélation entre eux
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    # Taxi Fare
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Standard rate
    """)
    return


@app.cell
def _(df, plt):
    _df = df[df["RatecodeID"] == 1]

    _fig, _ax = plt.subplots(figsize=(10, 5))

    _ax.hist(df["total_amount"].dropna(), bins=30, edgecolor="black")

    _ax.set_title("Distribution du montant total des courses")
    _ax.set_xlabel("Total amount ($)")
    _ax.set_ylabel("Nombre de courses")

    _ax.grid(axis="y", alpha=0.3)

    _fig
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## JFK (John F.Kennedy Airport)

    si pick up à LaGuardia ou JFK, airport_fee: 2$

    si trajet entre Manhattan et JFK:
    - fare_amount: 70$
    - mta_tax: 0.5$
    - improvement_surcharge: 1$
    - si horaires de rush surcharge: extra + 5$
    - congestion_fee: 2.5$
    - cbd_congestion_fee: 0.75$
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Newark

    calcul standard de fare_amount

    extra: + 20$
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Nassau or Westchester
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Negoriated fare
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Group ride
    """)
    return


@app.cell(hide_code=True)
def _(mo):
    mo.md(r"""
    ## Null/unknown
    """)
    return


if __name__ == "__main__":
    app.run()
