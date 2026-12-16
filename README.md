# Projet Big Data

[![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docs.docker.com/get-docker/)
[![Scala](https://camo.githubusercontent.com/4c5defcefcbd7655de2f634c451a4434ad29ba85095e96b268310373546eb33a/68747470733a2f2f696d672e736869656c64732e696f2f62616467652f7363616c612d2532334443333232462e7376673f7374796c653d666f722d7468652d6261646765266c6f676f3d7363616c61266c6f676f436f6c6f723d7768697465)](https://www.scala-lang.org/download/2.13.18.html)

[![Python](https://img.shields.io/badge/python-%3E3.10-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/release/python-3110/)
[![uv](https://img.shields.io/badge/uv-package%20manager-DE5FE9?style=flat-square&logo=uv&logoColor=white)](https://docs.astral.sh/uv/getting-started/installation/)
[![sbt](https://img.shields.io/badge/sbt-build%20tool-DC322F?style=flat-square&logo=scala&logoColor=white)](https://www.scala-sbt.org/download/)

## Sommaire
<img src="https://upload.wikimedia.org/wikipedia/commons/f/f8/CY_Tech.svg" align="right"
     alt="Logo CY Tech" width="170">

* [Présentation](#présentation) : Présentation du projet et de ses membres
* [Environnement](#environnement) : Installation des dépendances
* [Lancer le projet](#lancer-le-projet) : Instructions pour lancer le projet

## Présentation
Projet Big Data de l'année 2026-2027 de CY Tech réalisé par : 
- Bari-Joris BOICOS
- Baptiste LAMBERT
- Florianne PAN
- Jonathan NGO
- Junjie (Eric) SHAO

## Environnement

- Java 17
- Python 3.10
- Scala 2.13.17
- RustFS

## Lancer le projet

Avant tout, veillez d'abord lancer les conteneurs docker :

```bash
docker compose up
```

Et ajouter le .env :

```bash
cp .env.example .env
cp .env.example spark_data_integration/.env
cp .env.example spark_data_integration_exercice2/.env
```

### Ouvrir RustFS
RustFS peut être accédé sur `http://localhost:9001` en s'authentifiant avec:  
**Account** : `rustfsadmin`  
**Key** : `rustfsadmin`


### Téléchargement des données - _Exercice 1_
Pour télécharger les fichiers parquet des N derniers mois disponibles (par défaut à 3) dans RustFS :

```bash
cd spark_data_integration
sbt "run --nb-months <N>"
```

### Validation et intégration des données dans le DataWarhouse - _Exercice 2_

#### Traitement des données
Les conditions suivantes sont nécessaires avant d'exécuter le traitement des données :

- RustFS est en cours d'exécution
- PostgresSQL est en cours d'exécution
- Le pipeline complet du Data warehouse a été exécuté (les scripts ``creation.sql`` et ``insertion.sql``)
- Les fichiers `.parquet` sont bien inclus dans RustFS
- <Optionel> une copie du ``.env`` est disponible dans le dossier ``spark_data_integration_exercice2`` (ou est fournit
  dans la commande, voir plus bas)

##### Quickstart

```bash
cd spark_data_integration_exercice2
sbt "run --config <chemin absolu vers le fichier de config .yaml>"
```

Explication de la commande complète :
```bash
cd spark_data_integration_exercice2
sbt "run --config <nom de la config dans ressources> --env <Chemin vers le .env> --verbose <N,M,F>"
```

Avec:

- `--config` (raccourci `-c`) : le nom de la configuration. Par défaut, se redirige vers `default_config.yaml` dans le
  fichier `spark_data_integration_exercice2/src/main/ressources`
- `--env` <Obligatoire> (raccourci `-e`) : si vous avez copié le ``.env`` dans le dossier
  ``spark_data_integration_exercice2``. Sinon fournir le chemin absolu depuis la racine du disque.
- `--verbose` <optionel> (raccourci `-v`) : active les logs de débogage (et affiche toutes les erreurs quel que soit le
  mode).
    - `N` : Seulement le début et la fin du programme seront affichés
    - `M` : Affiche les logs d'étapes (normalisation, validation, lecture...)
    - `F` : Affiche tous les logs possibles.
- `--branch` <Optionel> (raccourci `-b`) : choix de la branche à exécuter
    - `1` : Exécute la validation des données (RustFS Seulement)
    - `2` : Exécute l'intégration des données vers PostgresSQL (RustFS et PostgresSQL)
    - `3` : Exécute les deux branches, l'une après l'autre (RustFS et PostgresSQL)


#### Intégration à la base de données PostgresSQL

L'intégration des données sert à transformer les fichiers `.parquet` créés plus tôt et stockés sur le DataLake RustFS,
pour les intégrer à la base de données PostgresSQL.

Avant l'exécution du script, vérifier que :

- Les scripts de l'exercice 3 ont été lancés avant (`creation.sql` et `insertion.sql`,
  voir [Data Warehouse PostgreSQL (Modèle en flocon) - _Exercice
  3_](###data-warehouse-postgresql-modèle-en-flocon---exercice-3)))
- RustFS est en cours d'exécution
- PostgresSQL est en cours d'exécution

Sur Docker Desktop, vous devriez voir les deux conteneurs en cours d'exécution.
![Docker Desktop Exemple](./reports/images/docker_desktop_exemple.png)

### Data Warehouse PostgreSQL (Modèle en flocon) - _Exercice 3_
#### 1. Démarrer PostgreSQL
Pour démarrer uniquement la base de données :

```bash
docker compose up -d postgres
```

Attendre que la base soit prête avant de lancer les scripts

_Linux_

```bash
until docker compose exec postgres pg_isready -U postgres -d nyc_taxi; do sleep 2; done
```

_Windows_

```bash
while (-not (docker compose exec postgres pg_isready -U postgres -d nyc_taxi)) { Start-Sleep -Seconds 2 }
```
#### 2. Créer les tables du modèle en flocon et leurs contraintes

_Linux_
```bash
docker compose exec -T postgres psql -U postgres -d nyc_taxi -v ON_ERROR_STOP=1 < spark_data_integration_exercice3/creation.sql
```

_Windows_
```bash
Get-Content spark_data_integration_exercice3\creation.sql | docker compose exec -T postgres psql -U postgres -d nyc_taxi -v ON_ERROR_STOP=1
```

#### 3. Insérer les données de référence (vendeurs, zones, dates, heures).

_Linux_
```bash
docker compose exec -T postgres psql -U postgres -d nyc_taxi -v ON_ERROR_STOP=1 < spark_data_integration_exercice3/insertion.sql
```

_Windows_
```bash
Get-Content spark_data_integration_exercice3\insertion.sql | docker compose exec -T postgres psql -U postgres -d nyc_taxi -v ON_ERROR_STOP=1
```

#### Informations de connexion 
- **Base** : `nyc_taxi`
- **Utilisateur** : `postgres`
- **Mot de passe** : `postgres`
- **URL JDBC** : `jdbc:postgresql://postgres:5432/nyc_taxi`


### Visualisation et exploration des données - _Exercice 4_

Permet d'explorer et de visualiser les courses de taxis jaunes via un tableau de bord interactif **Streamlit** et un notebook **Marimo**.

#### Prérequis

- Le Data Warehouse **PostgreSQL** est démarré et alimenté (table de faits `fact_trip` et tables de dimensions `dim_location` et `dim_payment_type` issues des exercices 2 et 3).
- Le fichier `.env` est configuré à la racine du projet (`POSTGRES_USERNAME`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`).

#### 1. Lancer le dashboard interactif (Streamlit)

```bash
uv run streamlit run dataviz_exercice4/app.py
```

Le tableau de bord est ensuite accessible sur `http://localhost:8501`.

#### 2. Lancer le notebook d'exploration (Marimo)

```bash
uv run marimo edit notebooks/eda_nyc_taxi.py
```

### Implémentation d’un modèle de machine learning - _Exercice 5_

Les conditions suivantes sont nécessaires avant d'exécuter l'entrainement du modèle :

- RustFS est en cours d'exécution
- Les fichiers `.parquet` sont bien inclus dans RustFS avec l'exercice 1
- Les données dans RustFS ont été traités avec l'exercice 2

#### 1. Prétraitement des données

Ajouts de features supplémentaires ainsi que la suppression des features pas prise en compte. 
Split et sauvegarde des données dans `data\model_input`. 

Depuis la racine du projet, exécuter: 

_Windows_
```bash
uv run machine-learning_exercice5\data_pipeline.py
```
_Linux_
```bash
uv run machine-learning_exercice5/data_pipeline.py
```

#### 2. Entraînement des modèles

4 modèles: 
- prédire toujours la moyenne
- prédiction basé seulement sur la distance et l'heure, suivant la logique de stadard metered fare
- régression linéaire
- forêt aléatoire

Depuis la racine du projet, exécuter: 

_Windows_
```bash
uv run machine-learning_exercice5\model_pipeline.py
```
_Linux_
```bash
uv run machine-learning_exercice5/model_pipeline.py
```

Il est possible de changer le nombre d'abre, la limite de la profondeur et la limite de la proportion des features. Un exemple avec les valeurs par défaut: 
```bash
uv run machine-learning_exercice5\model_pipeline.py --n-estimators 10 --max-depth 5 --max-features 0.5
```

#### 3. Visualisation avec streamlit

Depuis la racine du projet, exécuter: 

_Windows_
```bash
uv run streamlit run machine-learning_exercice5\streamlit_app.py
```
_Linux_
```bash
uv run streamlit run machine-learning_exercice5/streamlit_app.py
```
