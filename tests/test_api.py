import json
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from openpyxl import Workbook

from app.main import app
from tests.test_compiler import ModeleSimule


def creer_notes(dossier: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Maths"
    ws.append(["Nom", "Note"])
    ws.append(["Awa", 16])
    wb.save(dossier / "notes_M2GL.xlsx")
    wb.close()


def test_api_workflow_run_sse_et_decision(tmp_path: Path):
    creer_notes(tmp_path)
    app.state.db_path = tmp_path / "test.db"
    app.state.checkpoint_db_path = tmp_path / "checkpoints.db"
    app.state.llm_override = ModeleSimule(
        reponses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "fs_ecrire_texte",
                        "args": {"fichier": "bilan.txt", "contenu": "Fait"},
                    }
                ],
            ),
            AIMessage(content="Termine."),
        ]
    )

    client = TestClient(app)
    wf_payload = {
        "id": "wf-api",
        "name": "Test API",
        "nodes": [
            {"id": "in", "type": "input", "position": {"x": 0, "y": 0}, "data": {}},
            {"id": "agent", "type": "agent", "position": {"x": 200, "y": 0}, "data": {}},
            {
                "id": "fs",
                "type": "fs_tool",
                "position": {"x": 200, "y": 200},
                "data": {
                    "root": str(tmp_path),
                    "extensions": [".xlsx", ".txt"],
                    "allow_write": True,
                    "human_review": True,
                },
            },
            {"id": "out", "type": "output", "position": {"x": 400, "y": 0}, "data": {}},
        ],
        "edges": [
            {"source": "in", "target": "agent"},
            {"source": "fs", "target": "agent", "targetHandle": "tools"},
            {"source": "agent", "target": "out"},
        ],
    }

    r_create = client.post("/workflows", json=wf_payload)
    assert r_create.status_code == 200

    r_val = client.post("/workflows/wf-api/validate")
    assert r_val.json()["valid"] is True

    r_run = client.post("/workflows/wf-api/runs", json={"message": "Ecris bilan.txt"})
    assert r_run.status_code == 200
    run_id = r_run.json()["run_id"]

    # On attend que l'interruption arrive puis on approuve
    import time

    for _ in range(30):
        runs = client.get("/workflows/wf-api/runs").json()
        if runs[0]["status"] == "waiting_approval":
            break
        time.sleep(0.05)

    r_dec = client.post(f"/runs/{run_id}/decision", json={"approved": True})
    assert r_dec.status_code == 200

    # Lire le flux SSE complet jusqu'a 'end'
    with client.stream("GET", f"/runs/{run_id}/events") as resp:
        lignes = [ligne for ligne in resp.iter_lines() if ligne]

    texte_sse = "\n".join(lignes)
    assert "event: interrupt" in texte_sse
    assert "event: tool_result" in texte_sse
    assert "event: end" in texte_sse
    assert (tmp_path / "bilan.txt").read_text(encoding="utf-8") == "Fait"
