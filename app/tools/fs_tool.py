import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.tools import BaseTool, tool

from app.schemas import FsConfig
from app.tools.sandbox import chemin_sur, journaliser_appel, verifier_extension

MAX_OCTETS_LECTURE = 20 * 1024  # 20 Ko


def fabrique_fs(config: FsConfig) -> list[BaseTool]:
    """Construit les outils de gestion de fichiers lies au bac a sable."""
    racine = Path(config.root)
    extensions = config.extensions

    @tool
    def fs_lister(dossier: str = ".", motif: str = "*") -> str:
        """Liste les fichiers et dossiers dans un sous-dossier selon un motif (ex. *.xlsx)."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, dossier)
            if not cible.exists() or not cible.is_dir():
                raise ValueError(f"Dossier introuvable : {dossier}")
            elements = []
            for item in sorted(cible.glob(motif)):
                stat = item.stat()
                elements.append(
                    {
                        "nom": item.name,
                        "type": "dossier" if item.is_dir() else "fichier",
                        "taille": stat.st_size,
                        "modifie_le": datetime.fromtimestamp(
                            stat.st_mtime, tz=timezone.utc
                        ).isoformat(),
                    }
                )
            res = json.dumps(elements, ensure_ascii=False)
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel("fs_lister", {"dossier": dossier, "motif": motif}, debut, res)
        return res

    @tool
    def fs_lire_texte(fichier: str) -> str:
        """Lit un fichier texte dans le bac a sable (limite a 20 Ko)."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, extensions)
            if not cible.exists() or not cible.is_file():
                raise ValueError(f"Fichier introuvable : {fichier}")
            donnees = cible.read_bytes()
            tronque = len(donnees) > MAX_OCTETS_LECTURE
            texte = donnees[:MAX_OCTETS_LECTURE].decode("utf-8", errors="replace")
            if tronque:
                texte += "\n... [contenu tronque a 20 Ko]"
            res = texte
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel("fs_lire_texte", {"fichier": fichier}, debut, res)
        return res

    @tool
    def fs_ecrire_texte(fichier: str, contenu: str) -> str:
        """Ecrit du texte dans un fichier autorise du bac a sable."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, extensions)
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(contenu, encoding="utf-8")
            res = f"Fichier ecrit : {fichier}"
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel(
            "fs_ecrire_texte", {"fichier": fichier, "taille": len(contenu)}, debut, res
        )
        return res

    @tool
    def fs_creer_dossier(dossier: str) -> str:
        """Cree un dossier (et ses parents) dans le bac a sable."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, dossier)
            cible.mkdir(parents=True, exist_ok=True)
            res = f"Dossier cree : {dossier}"
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel("fs_creer_dossier", {"dossier": dossier}, debut, res)
        return res

    @tool
    def fs_deplacer(source: str, destination: str) -> str:
        """Deplace un fichier ou dossier vers une destination dans le bac a sable."""
        debut = time.perf_counter()
        try:
            src = chemin_sur(racine, source)
            dst = chemin_sur(racine, destination)
            if not src.exists():
                raise ValueError(f"Source introuvable : {source}")
            if src.is_file():
                verifier_extension(src, extensions)
                verifier_extension(dst, extensions)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            res = f"Deplace : {source} -> {destination}"
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel(
            "fs_deplacer", {"source": source, "destination": destination}, debut, res
        )
        return res

    @tool
    def fs_supprimer(fichier: str) -> str:
        """Supprime un fichier autorise (desactive par defaut)."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, extensions)
            if not cible.exists() or not cible.is_file():
                raise ValueError(f"Fichier introuvable : {fichier}")
            cible.unlink()
            res = f"Fichier supprime : {fichier}"
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel("fs_supprimer", {"fichier": fichier}, debut, res)
        return res

    outils: list[BaseTool] = [fs_lister, fs_lire_texte]
    if config.allow_write:
        outils.extend([fs_ecrire_texte, fs_creer_dossier, fs_deplacer])
    if config.allow_delete:
        outils.append(fs_supprimer)
    return outils
