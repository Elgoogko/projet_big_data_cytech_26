"""Point d'entrée du pipeline de données."""

from data_processing import load_data_from_rustfs, preprocess_data
from data_splitting import save_split, split_data
from logger import setup_logging


def main() -> None:
    """
    Charger, transformer, découper et sauvegarder les données.
    """
    setup_logging()
    # aucune référence au DataFrame complet n'est gardée pendant la sauvegarde
    save_split(*split_data(preprocess_data(load_data_from_rustfs())))


if __name__ == "__main__":
    main()
