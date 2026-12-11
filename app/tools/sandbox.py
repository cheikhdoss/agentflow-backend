import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger("agentflow.tools")


def chemin_sur(racine: Path, relatif: str) -> Path:
    """Resout un chemin relatif sous racine et bloque toute sortie du bac a sable."""
    racine_resolue = racine.resolve()
    cible = (racine_resolue / relatif).resolve()
    if not cible.is_relative_to(racine_resolue):
        raise ValueError(f"Chemin hors du dossier autorise : {relatif}")
    return cible


def verifier_extension(chemin: Path, extensions_autorisees: list[str]) -> None:
    """Verifie que l'extension du fichier figure dans la liste blanche."""
    ext = chemin.suffix.lower()
    autorisees = [e.lower() for e in extensions_autorisees]
    if ext not in autorisees:
        raise ValueError(
            f"Extension '{ext}' refusee. Extensions autorisees : {autorisees}"
        )


def journaliser_appel(
    fonction: str,
    arguments: dict[str, Any],
    debut: float,
    resultat: str,
    workflow_id: str = "-",
    run_id: str = "-",
) -> None:
    """Journalise chaque appel d'outil avec sa duree et un apercu du resultat."""
    duree_ms = round((time.perf_counter() - debut) * 1000, 2)
    apercu = resultat[:120].replace("\n", " ")
    logger.info(
        "workflow=%s run=%s tool=%s args=%s duree_ms=%s resultat=%s",
        workflow_id,
        run_id,
        fonction,
        arguments,
        duree_ms,
        apercu,
    )
