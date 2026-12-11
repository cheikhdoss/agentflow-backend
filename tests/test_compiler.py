from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from openpyxl import Workbook

from app.compiler import compiler, valider_workflow
from app.schemas import Workflow


class ModeleSimule(BaseChatModel):
    """LLM simule sans reseau qui renvoie une sequence predefinie de reponses."""

    reponses: list[AIMessage]
    index: int = 0

    @property
    def _llm_type(self) -> str:
        return "modele-simule"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ModeleSimule":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        msg = self.reponses[self.index]
        self.index += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


def workflow_pour_dossier(dossier: Path, human_review: bool = True) -> Workflow:
    return Workflow.model_validate(
        {
            "id": "wf-test",
            "name": "Test compilateur",
            "nodes": [
                {"id": "in", "type": "input", "position": {"x": 0, "y": 0}, "data": {}},
                {
                    "id": "agent",
                    "type": "agent",
                    "position": {"x": 200, "y": 0},
                    "data": {"model": "gemini-2.5-flash", "max_iterations": 5},
                },
                {
                    "id": "excel",
                    "type": "excel_tool",
                    "position": {"x": 200, "y": 200},
                    "data": {
                        "root": str(dossier),
                        "allow_write": True,
                        "human_review": human_review,
                    },
                },
                {
                    "id": "fs",
                    "type": "fs_tool",
                    "position": {"x": 400, "y": 200},
                    "data": {
                        "root": str(dossier),
                        "extensions": [".xlsx", ".txt"],
                        "allow_write": True,
                        "allow_delete": False,
                        "human_review": human_review,
                    },
                },
                {"id": "out", "type": "output", "position": {"x": 400, "y": 0}, "data": {}},
            ],
            "edges": [
                {"source": "in", "target": "agent"},
                {"source": "excel", "target": "agent", "targetHandle": "tools"},
                {"source": "fs", "target": "agent", "targetHandle": "tools"},
                {"source": "agent", "target": "out"},
            ],
        }
    )


def test_validation_workflow_detecte_erreurs(tmp_path: Path):
    wf = workflow_pour_dossier(tmp_path)
    assert valider_workflow(wf) == []

    # Supprimer le lien de l'outil fs et mettre un dossier inexistant sur excel
    wf.edges = [e for e in wf.edges if e.source != "fs"]
    wf.nodes[2].data.root = str(tmp_path / "inexistant")

    erreurs = valider_workflow(wf)
    messages = {e["node_id"]: e["message"] for e in erreurs}
    assert "Dossier racine inexistant" in messages["excel"]
    assert "non relie" in messages["fs"]


def test_execution_bout_en_bout_avec_interruption_et_reprise(tmp_path: Path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Maths"
    ws.append(["Nom", "Note"])
    ws.append(["Awa", 16])
    wb.save(tmp_path / "notes.xlsx")
    wb.close()

    llm = ModeleSimule(
        reponses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "name": "excel_lister_feuilles",
                        "args": {"fichier": "notes.xlsx"},
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "tc2",
                        "name": "fs_ecrire_texte",
                        "args": {"fichier": "resume.txt", "contenu": "OK"},
                    }
                ],
            ),
            AIMessage(content="Resume ecrit dans resume.txt."),
        ]
    )

    wf = workflow_pour_dossier(tmp_path, human_review=True)
    app = compiler(wf, checkpointer=MemorySaver(), llm=llm)
    cfg = {"configurable": {"thread_id": "run-1"}}

    # 1. Execution jusqu'a l'interruption sur fs_ecrire_texte (excel_lister_feuilles passe sans pause)
    etat = app.invoke({"messages": [HumanMessage(content="Liste et ecris")]}, config=cfg)
    assert "__interrupt__" in etat
    assert not (tmp_path / "resume.txt").exists()

    # 2. Reprise apres approbation humaine
    final = app.invoke(Command(resume={"approved": True}), config=cfg)
    assert (tmp_path / "resume.txt").read_text(encoding="utf-8") == "OK"
    assert final["messages"][-1].content == "Resume ecrit dans resume.txt."
