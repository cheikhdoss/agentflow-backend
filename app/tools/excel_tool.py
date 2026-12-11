import json
import time
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool, tool
from openpyxl import Workbook, load_workbook

from app.schemas import ExcelConfig
from app.tools.sandbox import chemin_sur, journaliser_appel, verifier_extension

MAX_LIGNES_LECTURE = 500


def fabrique_excel(config: ExcelConfig) -> list[BaseTool]:
    """Construit les outils Excel lies au dossier racine du bloc."""
    racine = Path(config.root)

    @tool
    def excel_lister_feuilles(fichier: str) -> str:
        """Liste les feuilles d'un classeur .xlsx et leurs dimensions."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, [".xlsx"])
            classeur = load_workbook(cible, data_only=True, read_only=True)
            try:
                infos = [
                    {
                        "feuille": nom,
                        "lignes": classeur[nom].max_row,
                        "colonnes": classeur[nom].max_column,
                    }
                    for nom in classeur.sheetnames
                ]
            finally:
                classeur.close()
            res = json.dumps(infos, ensure_ascii=False)
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel("excel_lister_feuilles", {"fichier": fichier}, debut, res)
        return res

    @tool
    def excel_lire_plage(fichier: str, feuille: str, plage: str) -> str:
        """Lit une plage de cellules (ex. A1:F40), valeurs en cache uniquement (data_only=True)."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, [".xlsx"])
            classeur = load_workbook(cible, data_only=True, read_only=True)
            try:
                if feuille not in classeur.sheetnames:
                    raise ValueError(f"Feuille inconnue : {feuille}")
                ws = classeur[feuille]
                valeurs = [[c.value for c in ligne] for ligne in ws[plage]]
            finally:
                classeur.close()
            res = json.dumps(valeurs[:MAX_LIGNES_LECTURE], default=str, ensure_ascii=False)
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel(
            "excel_lire_plage",
            {"fichier": fichier, "feuille": feuille, "plage": plage},
            debut,
            res,
        )
        return res

    @tool
    def excel_ecrire_cellules(
        fichier: str, feuille: str, cellules: dict[str, Any]
    ) -> str:
        """Ecrit des valeurs dans des cellules precises (ex. {'G2': 14.5})."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, [".xlsx"])
            classeur = load_workbook(cible)
            try:
                if feuille not in classeur.sheetnames:
                    raise ValueError(f"Feuille inconnue : {feuille}")
                ws = classeur[feuille]
                for ref, valeur in cellules.items():
                    ws[ref] = valeur
                classeur.save(cible)
            finally:
                classeur.close()
            res = f"{len(cellules)} cellule(s) ecrite(s) dans {fichier} ({feuille})."
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel(
            "excel_ecrire_cellules",
            {"fichier": fichier, "feuille": feuille, "nb_cellules": len(cellules)},
            debut,
            res,
        )
        return res

    @tool
    def excel_ajouter_feuille(
        fichier: str, nom: str, en_tetes: list[str]
    ) -> str:
        """Ajoute une nouvelle feuille avec ses en-tetes dans un classeur existant."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, [".xlsx"])
            classeur = load_workbook(cible)
            try:
                if nom in classeur.sheetnames:
                    raise ValueError(f"La feuille '{nom}' existe deja.")
                ws = classeur.create_sheet(title=nom)
                if en_tetes:
                    ws.append(en_tetes)
                classeur.save(cible)
            finally:
                classeur.close()
            res = f"Feuille '{nom}' ajoutee dans {fichier}."
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel(
            "excel_ajouter_feuille",
            {"fichier": fichier, "nom": nom, "en_tetes": en_tetes},
            debut,
            res,
        )
        return res

    @tool
    def excel_creer_classeur(
        fichier: str, feuilles: dict[str, list[str]]
    ) -> str:
        """Cree un nouveau classeur .xlsx avec les feuilles et en-tetes fournis."""
        debut = time.perf_counter()
        try:
            cible = chemin_sur(racine, fichier)
            verifier_extension(cible, [".xlsx"])
            cible.parent.mkdir(parents=True, exist_ok=True)
            classeur = Workbook()
            # Supprimer la feuille par defaut si des feuilles sont fournies
            if feuilles:
                classeur.remove(classeur.active)
                for nom, en_tetes in feuilles.items():
                    ws = classeur.create_sheet(title=nom)
                    if en_tetes:
                        ws.append(en_tetes)
            classeur.save(cible)
            classeur.close()
            res = f"Classeur cree : {fichier}"
        except Exception as erreur:
            res = f"Erreur : {erreur}"
        journaliser_appel(
            "excel_creer_classeur",
            {"fichier": fichier, "feuilles": list(feuilles.keys())},
            debut,
            res,
        )
        return res

    outils: list[BaseTool] = [excel_lister_feuilles, excel_lire_plage]
    if config.allow_write:
        outils.extend(
            [excel_ecrire_cellules, excel_ajouter_feuille, excel_creer_classeur]
        )
    return outils
