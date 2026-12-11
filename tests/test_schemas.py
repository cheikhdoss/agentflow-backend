import pytest
from pydantic import ValidationError

from app.schemas import AgentConfig, ExcelConfig, FsConfig, Workflow


def exemple_workflow_valide() -> dict:
    return {
        "id": "wf-notes",
        "name": "Rapport de notes M2GL",
        "nodes": [
            {"id": "in", "type": "input", "position": {"x": 40, "y": 120}, "data": {}},
            {
                "id": "agent",
                "type": "agent",
                "position": {"x": 320, "y": 120},
                "data": {
                    "model": "gemini-2.5-flash",
                    "temperature": 0,
                    "system_prompt": "Tu es l'assistant de la scolarite.",
                    "max_iterations": 10,
                    "memory": True,
                },
            },
            {
                "id": "excel",
                "type": "excel_tool",
                "position": {"x": 240, "y": 320},
                "data": {"root": "workspace/data", "allow_write": True, "human_review": True},
            },
            {
                "id": "fs",
                "type": "fs_tool",
                "position": {"x": 440, "y": 320},
                "data": {
                    "root": "workspace",
                    "extensions": [".xlsx", ".csv", ".txt"],
                    "allow_write": True,
                    "allow_delete": False,
                    "human_review": True,
                },
            },
            {"id": "out", "type": "output", "position": {"x": 600, "y": 120}, "data": {}},
        ],
        "edges": [
            {"source": "in", "target": "agent"},
            {"source": "excel", "target": "agent", "targetHandle": "tools"},
            {"source": "fs", "target": "agent", "targetHandle": "tools"},
            {"source": "agent", "target": "out"},
        ],
    }


def test_workflow_valide_et_navigation():
    wf = Workflow.model_validate(exemple_workflow_valide())

    agent = wf.noeud_unique("agent")
    assert isinstance(agent.data, AgentConfig)
    assert agent.data.system_prompt == "Tu es l'assistant de la scolarite."

    outils = wf.relies_a(agent.id, poignee="tools")
    assert len(outils) == 2
    assert isinstance(outils[0].data, (ExcelConfig, FsConfig))


def test_erreur_si_pas_de_bloc_agent():
    data = exemple_workflow_valide()
    data["nodes"] = [n for n in data["nodes"] if n["type"] != "agent"]
    wf = Workflow.model_validate(data)

    with pytest.raises(ValueError, match="exactement 1 bloc 'agent'"):
        wf.noeud_unique("agent")


def test_erreur_si_excel_sans_root():
    data = exemple_workflow_valide()
    data["nodes"][2]["data"] = {"allow_write": True}

    with pytest.raises(ValidationError):
        Workflow.model_validate(data)
