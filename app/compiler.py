import operator
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from app.schemas import AgentConfig, Workflow
from app.tools.excel_tool import fabrique_excel
from app.tools.fs_tool import fabrique_fs

FABRIQUES = {
    "excel_tool": fabrique_excel,
    "fs_tool": fabrique_fs,
}

OUTILS_ECRITURE = {
    "excel_ecrire_cellules",
    "excel_ajouter_feuille",
    "excel_creer_classeur",
    "fs_ecrire_texte",
    "fs_creer_dossier",
    "fs_deplacer",
    "fs_supprimer",
}


class Etat(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    iterations: Annotated[int, operator.add]
    decision_refusee: bool


def valider_workflow(wf: Workflow) -> list[dict[str, str]]:
    """Verifie la coherence du workflow et renvoie la liste des erreurs par bloc."""
    erreurs: list[dict[str, str]] = []
    agents = [n for n in wf.nodes if n.type == "agent"]

    if len(agents) == 0:
        erreurs.append({"node_id": "global", "message": "Aucun bloc Agent dans le workflow."})
        return erreurs
    if len(agents) > 1:
        for a in agents[1:]:
            erreurs.append({"node_id": a.id, "message": "Un seul bloc Agent est autorise."})

    agent = agents[0]
    agent_cfg: AgentConfig = agent.data
    if not agent_cfg.model.strip():
        erreurs.append({"node_id": agent.id, "message": "Aucun modele selectionne sur l'Agent."})

    outils_relies = {n.id for n in wf.relies_a(agent.id, poignee="tools")}
    for n in wf.nodes:
        if n.type in FABRIQUES:
            if n.id not in outils_relies:
                erreurs.append(
                    {
                        "node_id": n.id,
                        "message": "Outil non relie a la poignee 'tools' de l'Agent.",
                    }
                )
            racine = Path(n.data.root)
            if not racine.exists() or not racine.is_dir():
                erreurs.append(
                    {
                        "node_id": n.id,
                        "message": f"Dossier racine inexistant : {n.data.root}",
                    }
                )

    entrees_reliees = {e.source for e in wf.edges if e.target == agent.id}
    for n in wf.nodes:
        if n.type == "input" and n.id not in entrees_reliees:
            erreurs.append({"node_id": n.id, "message": "Bloc Entree non relie a l'Agent."})

    sorties_reliees = {e.target for e in wf.edges if e.source == agent.id}
    for n in wf.nodes:
        if n.type == "output" and n.id not in sorties_reliees:
            erreurs.append({"node_id": n.id, "message": "Bloc Sortie non relie a l'Agent."})

    return erreurs


def creer_modele(config: AgentConfig) -> BaseChatModel:
    """Instancie le LLM decrit par le bloc Agent (Gemini par defaut, ou Ollama)."""
    nom = config.model.strip()
    if nom.startswith("ollama:"):
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=nom.removeprefix("ollama:"),
            temperature=config.temperature,
        )

    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=nom,
        temperature=config.temperature,
    )


def compiler(
    wf: Workflow,
    checkpointer: Any = None,
    llm: BaseChatModel | None = None,
):
    """Compile un Workflow JSON valide en StateGraph LangGraph executable."""
    agent = wf.noeud_unique("agent")
    agent_cfg: AgentConfig = agent.data

    blocs_outils = wf.relies_a(agent.id, poignee="tools")
    outils = []
    outils_avec_validation: set[str] = set()

    for bloc in blocs_outils:
        outils_bloc = FABRIQUES[bloc.type](bloc.data)
        outils.extend(outils_bloc)
        if getattr(bloc.data, "human_review", False):
            for outil in outils_bloc:
                if outil.name in OUTILS_ECRITURE:
                    outils_avec_validation.add(outil.name)

    modele_base = llm if llm is not None else creer_modele(agent_cfg)
    modele = modele_base.bind_tools(outils) if outils else modele_base

    def appeler_modele(state: Etat) -> dict[str, Any]:
        messages = state["messages"]
        if agent_cfg.system_prompt:
            messages = [SystemMessage(content=agent_cfg.system_prompt)] + list(messages)
        reponse = modele.invoke(messages)
        return {"messages": [reponse], "iterations": 1, "decision_refusee": False}

    def aiguiller(state: Etat) -> Literal["validation", "__end__"]:
        dernier = state["messages"][-1]
        if (
            isinstance(dernier, AIMessage)
            and dernier.tool_calls
            and state.get("iterations", 0) < agent_cfg.max_iterations
        ):
            return "validation"
        return END

    def valider_ecritures(state: Etat) -> dict[str, Any]:
        dernier = state["messages"][-1]
        if not isinstance(dernier, AIMessage) or not dernier.tool_calls:
            return {"decision_refusee": False}

        appels_sensibles = [
            tc for tc in dernier.tool_calls if tc["name"] in outils_avec_validation
        ]
        if not appels_sensibles:
            return {"decision_refusee": False}

        decision = interrupt(
            {
                "type": "human_review",
                "tool_calls": [
                    {"id": tc["id"], "name": tc["name"], "args": tc["args"]}
                    for tc in appels_sensibles
                ],
            }
        )
        approuve = bool(decision.get("approved", False)) if isinstance(decision, dict) else bool(decision)
        if approuve:
            return {"decision_refusee": False}

        messages_refus = [
            ToolMessage(
                tool_call_id=tc["id"],
                content=f"Action '{tc['name']}' refusee par l'utilisateur.",
            )
            for tc in dernier.tool_calls
        ]
        return {"messages": messages_refus, "decision_refusee": True}

    def apres_validation(state: Etat) -> Literal["outils", "modele"]:
        if state.get("decision_refusee"):
            return "modele"
        return "outils"

    graphe = StateGraph(Etat)
    graphe.add_node("modele", appeler_modele)
    graphe.add_node("validation", valider_ecritures)
    graphe.add_node("outils", ToolNode(outils))

    graphe.add_edge(START, "modele")
    graphe.add_conditional_edges("modele", aiguiller, ["validation", END])
    graphe.add_conditional_edges("validation", apres_validation, ["outils", "modele"])
    graphe.add_edge("outils", "modele")

    return graphe.compile(checkpointer=checkpointer)
