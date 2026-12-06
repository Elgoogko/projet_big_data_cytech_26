package fr.cytech.integration

// Fonctions spark : spark sessions, spark SQL
import org.apache.spark.sql.SparkSession
import org.apache.spark.sql.functions._
import org.apache.spark.sql.{DataFrame, SaveMode, SparkSession}
import org.apache.hadoop.fs.{FileSystem, Path}

import org.yaml.snakeyaml.Yaml // Bibliothèque pour lire un fichier yaml facilement

// Sert a la conversion vers des chaines de charactères
import java.io.FileInputStream
import java.util.{Map => JMap}

import scala.jdk.CollectionConverters._
import io.github.cdimascio.dotenv.Dotenv // équivalent de la bibliothèque Dotenv de python
import fr.cytech.integration.utils._
import scopt.OParser

import java.net.URI

import fr.cytech.integration.data_processing._
import fr.cytech.integration.utils._

/** Structure recevant les arguments de la ligne de commande.
  */
case class CliArgs(
    configPath: String = "default_config.yaml",
    envPath: String = ".env",
    verbose: String = "M",
    branch: String = "1"
)

/** Classe principal. Elle est le point d'entrée de l'exercice sur le traitement
  * et la validation des données. Pour changer sa configuration, il faut changer
  * le default_config.yaml ou lui donnée une configuration personalisé en lui
  * donnant un config.yaml
  */
object Main extends AppLogger {

  def main(args: Array[String]): Unit = {
    val builder = OParser.builder[CliArgs]
    val parser = {
      import builder._
      OParser.sequence(
        programName("nettoyage-validation-exo2"),
        head("Nettoyage et Validation des données", "1.0"),

        opt[String]('c', "config")
          .valueName("<fichier>")
          .action((x, c) => c.copy(configPath = x))
          .text("Chemin vers le fichier YAML (défaut: config.yaml)"),

        opt[String]('e', "env")
          .valueName("<fichier>")
          .action((x, c) => c.copy(envPath = x))
          .text("Chemin vers le fichier .env (défaut: .env local)"),

        opt[String]('v', "verbose")
          .action((x, c) => c.copy(verbose = x))
          .text(
            "Active les logs de débogage (peut mener a des performances dégradées en raison des prints incessants"
          ),

        opt[String]('b', "branch")
          .action((x, c) => c.copy(branch = x))
          .text("Lance la branche 1 ou 2"),

        help("help").text("Montre l'aide")
      )
    }
    // Exécution du parsing
    OParser.parse(parser, args, CliArgs()) match {
      case Some(cli) =>
        Config.init(cli.configPath) // initialisation de Config
        LogConfig.setVerbosity(cli.verbose)
        MainProcessing.ready(cli.envPath)

      case _ =>
        sys.exit(1)
    }
  }
}
