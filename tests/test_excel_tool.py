import json
from pathlib import Path

from openpyxl import Workbook

from app.schemas import ExcelConfig
from app.tools.excel_tool import fabrique_excel


def creer_notes_test(dossier: Path) -> Path:
    chemin = dossier / "notes.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Maths"
    ws.append(["Etudiant", "Note"])
    ws.append(["Awa", 16])
    ws.append(["Moussa", 14])
    wb.save(chemin)
    wb.close()
    return chemin


def test_lecture_et_liste_feuilles(tmp_path: Path):
    creer_notes_test(tmp_path)
    outils = {o.name: o for o in fabrique_excel(ExcelConfig(root=str(tmp_path), allow_write=False))}

    # Quand allow_write=False, seules les 2 fonctions de lecture sont exposees
    assert set(outils.keys()) == {"excel_lister_feuilles", "excel_lire_plage"}

    feuilles = json.loads(outils["excel_lister_feuilles"].invoke({"fichier": "notes.xlsx"}))
    assert feuilles[0]["feuille"] == "Maths"
    assert feuilles[0]["lignes"] == 3

    plage = json.loads(
        outils["excel_lire_plage"].invoke({"fichier": "notes.xlsx", "feuille": "Maths", "plage": "A1:B3"})
    )
    assert plage == [["Etudiant", "Note"], ["Awa", 16], ["Moussa", 14]]


def test_ecriture_ajout_et_creation(tmp_path: Path):
    creer_notes_test(tmp_path)
    outils = {o.name: o for o in fabrique_excel(ExcelConfig(root=str(tmp_path), allow_write=True))}
    assert len(outils) == 5

    res_ecrit = outils["excel_ecrire_cellules"].invoke(
        {"fichier": "notes.xlsx", "feuille": "Maths", "cellules": {"C1": "Mention", "C2": "TB"}}
    )
    assert "2 cellule(s)" in res_ecrit

    res_ajout = outils["excel_ajouter_feuille"].invoke(
        {"fichier": "notes.xlsx", "nom": "Physique", "en_tetes": ["Etudiant", "Note"]}
    )
    assert "ajoutee" in res_ajout

    res_creer = outils["excel_creer_classeur"].invoke(
        {"fichier": "resultats.xlsx", "feuilles": {"Classement": ["Rang", "Etudiant", "Moyenne"]}}
    )
    assert "Classeur cree" in res_creer
    assert (tmp_path / "resultats.xlsx").exists()


def test_bac_a_sable_bloque_evasion(tmp_path: Path):
    creer_notes_test(tmp_path)
    outils = {o.name: o for o in fabrique_excel(ExcelConfig(root=str(tmp_path), allow_write=True))}

    # Tentative via ../
    res_parent = outils["excel_lister_feuilles"].invoke({"fichier": "../secret.xlsx"})
    assert res_parent.startswith("Erreur : Chemin hors du dossier autorise")

    # Tentative via chemin absolu
    res_absolu = outils["excel_lire_plage"].invoke(
        {"fichier": "C:/Windows/win.ini", "feuille": "Maths", "plage": "A1:A1"}
    )
    assert res_absolu.startswith("Erreur : Chemin hors du dossier autorise")

    # Feuille inconnue -> message lisible, pas de crash
    res_feuille = outils["excel_lire_plage"].invoke(
        {"fichier": "notes.xlsx", "feuille": "Inconnue", "plage": "A1:A2"}
    )
    assert "Feuille inconnue : Inconnue" in res_feuille
