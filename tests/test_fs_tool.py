import json
from pathlib import Path

from app.schemas import FsConfig
from app.tools.fs_tool import fabrique_fs


def test_fs_droits_par_defaut_et_lecture(tmp_path: Path):
    (tmp_path / "rapport.txt").write_text("Bonjour M2GL", encoding="utf-8")
    (tmp_path / "notes.xlsx").write_bytes(b"fake")

    outils = {o.name: o for o in fabrique_fs(FsConfig(root=str(tmp_path)))}
    # Par defaut : allow_write=False et allow_delete=False -> 2 outils seulement
    assert set(outils.keys()) == {"fs_lister", "fs_lire_texte"}

    liste = json.loads(outils["fs_lister"].invoke({"dossier": ".", "motif": "*.txt"}))
    assert [e["nom"] for e in liste] == ["rapport.txt"]

    contenu = outils["fs_lire_texte"].invoke({"fichier": "rapport.txt"})
    assert contenu == "Bonjour M2GL"


def test_fs_limite_20_ko_et_extensions(tmp_path: Path):
    gros = tmp_path / "gros.txt"
    gros.write_text("A" * 25_000, encoding="utf-8")
    (tmp_path / "secret.py").write_text("print(1)", encoding="utf-8")

    outils = {o.name: o for o in fabrique_fs(FsConfig(root=str(tmp_path)))}

    contenu = outils["fs_lire_texte"].invoke({"fichier": "gros.txt"})
    assert "[contenu tronque a 20 Ko]" in contenu

    refus = outils["fs_lire_texte"].invoke({"fichier": "secret.py"})
    assert "Extension '.py' refusee" in refus


def test_fs_ecriture_deplacement_et_bac_a_sable(tmp_path: Path):
    outils = {
        o.name: o
        for o in fabrique_fs(
            FsConfig(root=str(tmp_path), allow_write=True, allow_delete=False)
        )
    }
    assert "fs_supprimer" not in outils
    assert {"fs_ecrire_texte", "fs_creer_dossier", "fs_deplacer"}.issubset(outils.keys())

    assert "Dossier cree" in outils["fs_creer_dossier"].invoke({"dossier": "archives"})
    assert "Fichier ecrit" in outils["fs_ecrire_texte"].invoke(
        {"fichier": "ancien.csv", "contenu": "a,b\n1,2\n"}
    )
    assert "Deplace" in outils["fs_deplacer"].invoke(
        {"source": "ancien.csv", "destination": "archives/ancien.csv"}
    )
    assert (tmp_path / "archives" / "ancien.csv").exists()

    # Tentative d'evasion
    evasion = outils["fs_deplacer"].invoke(
        {"source": "archives/ancien.csv", "destination": "../dehors.csv"}
    )
    assert evasion.startswith("Erreur : Chemin hors du dossier autorise")
