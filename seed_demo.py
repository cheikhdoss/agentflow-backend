from pathlib import Path
from openpyxl import Workbook


def main() -> None:
    dossier = Path("workspace")
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / "notes_M2GL.xlsx"

    wb = Workbook()
    ws_maths = wb.active
    ws_maths.title = "Maths"
    ws_maths.append(["Etudiant", "Note"])
    ws_maths.append(["Awa Diop", 16])
    ws_maths.append(["Moussa Ndiaye", 13])
    ws_maths.append(["Fatou Fall", 18])

    ws_ia = wb.create_sheet("Agents_IA")
    ws_ia.append(["Etudiant", "Note"])
    ws_ia.append(["Awa Diop", 17])
    ws_ia.append(["Moussa Ndiaye", 15])
    ws_ia.append(["Fatou Fall", 19])

    ws_gl = wb.create_sheet("Genie_Logiciel")
    ws_gl.append(["Etudiant", "Note"])
    ws_gl.append(["Awa Diop", 15])
    ws_gl.append(["Moussa Ndiaye", 14])
    ws_gl.append(["Fatou Fall", 17])

    wb.save(cible)
    wb.close()
    print(f"Fichier de demonstration cree : {cible.resolve()}")


if __name__ == "__main__":
    main()
