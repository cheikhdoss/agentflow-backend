import asyncio
import json
import logging
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic import BaseModel

from app.compiler import compiler, valider_workflow
from app.schemas import Workflow

DB_PATH = Path("agentflow.db")
CHECKPOINT_DB_PATH = Path("agentflow_checkpoints.db")

app = FastAPI(title="AgentFlow API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Permet d'injecter un modele simule dans les tests sans reseau
app.state.llm_override = None
app.state.db_path = DB_PATH
app.state.checkpoint_db_path = CHECKPOINT_DB_PATH

RUN_EVENTS: dict[str, list[dict[str, Any]]] = {}
RUN_LOCK = threading.Lock()
RUN_GRAPHS: dict[str, Any] = {}


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(app.state.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS workflows (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            data TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY,
            workflow_id TEXT NOT NULL,
            message TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            output TEXT
        )
        """
    )
    conn.commit()
    return conn


def push_event(run_id: str, event_type: str, data: dict[str, Any]) -> None:
    with RUN_LOCK:
        RUN_EVENTS.setdefault(run_id, []).append({"event": event_type, "data": data})


def update_run_status(run_id: str, status: str, output: str | None = None) -> None:
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE runs SET status = ?, output = COALESCE(?, output) WHERE id = ?",
            (status, output, run_id),
        )
        conn.commit()
    finally:
        conn.close()


def executer_graphe_en_flux(run_id: str, graphe: Any, entree: Any) -> None:
    config = {"configurable": {"thread_id": run_id}}
    interrompu = False
    dernier_message = ""
    try:
        for chunk in graphe.stream(entree, config=config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                interrompu = True
                val = chunk["__interrupt__"][0].value
                update_run_status(run_id, "waiting_approval")
                push_event(run_id, "interrupt", val)
                break

            for noeud, maj in chunk.items():
                push_event(run_id, "node_start", {"node": noeud})
                if not isinstance(maj, dict):
                    continue
                for msg in maj.get("messages", []):
                    if isinstance(msg, AIMessage):
                        if msg.tool_calls:
                            for tc in msg.tool_calls:
                                push_event(
                                    run_id,
                                    "tool_call",
                                    {
                                        "id": tc["id"],
                                        "name": tc["name"],
                                        "args": tc["args"],
                                    },
                                )
                        elif msg.content:
                            dernier_message = str(msg.content)
                            push_event(run_id, "message", {"content": dernier_message})
                    elif isinstance(msg, ToolMessage):
                        push_event(
                            run_id,
                            "tool_result",
                            {
                                "tool_call_id": msg.tool_call_id,
                                "name": msg.name,
                                "content": str(msg.content),
                            },
                        )

        if not interrompu:
            update_run_status(run_id, "completed", dernier_message)
            push_event(run_id, "end", {"status": "completed", "output": dernier_message})
    except Exception as erreur:
        update_run_status(run_id, "error", str(erreur))
        push_event(run_id, "end", {"status": "error", "error": str(erreur)})


class RunRequest(BaseModel):
    message: str


class DecisionRequest(BaseModel):
    approved: bool


@app.get("/workflows")
def lister_workflows():
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, name, updated_at FROM workflows ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.post("/workflows")
def creer_workflow(wf: Workflow):
    conn = get_conn()
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT OR REPLACE INTO workflows (id, name, data, updated_at) VALUES (?, ?, ?, ?)",
            (wf.id, wf.name, wf.model_dump_json(), now),
        )
        conn.commit()
        return wf.model_dump()
    finally:
        conn.close()


@app.get("/workflows/{wf_id}")
def charger_workflow(wf_id: str):
    conn = get_conn()
    try:
        row = conn.execute("SELECT data FROM workflows WHERE id = ?", (wf_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Workflow introuvable")
        return json.loads(row["data"])
    finally:
        conn.close()


@app.put("/workflows/{wf_id}")
def enregistrer_workflow(wf_id: str, wf: Workflow):
    if wf.id != wf_id:
        wf.id = wf_id
    return creer_workflow(wf)


@app.post("/workflows/{wf_id}/validate")
def valider_workflow_route(wf_id: str, wf: Workflow | None = None):
    if wf is None:
        data = charger_workflow(wf_id)
        wf = Workflow.model_validate(data)
    erreurs = valider_workflow(wf)
    return {"valid": len(erreurs) == 0, "errors": erreurs}


@app.post("/workflows/{wf_id}/runs")
def demarrer_run(wf_id: str, body: RunRequest):
    data = charger_workflow(wf_id)
    wf = Workflow.model_validate(data)
    erreurs = valider_workflow(wf)
    if erreurs:
        raise HTTPException(status_code=400, detail={"errors": erreurs})

    run_id = uuid.uuid4().hex[:12]
    conn = get_conn()
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO runs (id, workflow_id, message, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (run_id, wf_id, body.message, "running", now),
        )
        conn.commit()
    finally:
        conn.close()

    with RUN_LOCK:
        RUN_EVENTS[run_id] = []

    cp_conn = sqlite3.connect(app.state.checkpoint_db_path, check_same_thread=False)
    saver = SqliteSaver(cp_conn)
    graphe = compiler(wf, checkpointer=saver, llm=app.state.llm_override)
    RUN_GRAPHS[run_id] = graphe

    thread = threading.Thread(
        target=executer_graphe_en_flux,
        args=(run_id, graphe, {"messages": [HumanMessage(content=body.message)]}),
        daemon=True,
    )
    thread.start()
    return {"run_id": run_id, "status": "running"}


@app.post("/runs/{run_id}/decision")
def envoyer_decision(run_id: str, body: DecisionRequest):
    graphe = RUN_GRAPHS.get(run_id)
    if graphe is None:
        raise HTTPException(status_code=404, detail="Execution introuvable")

    update_run_status(run_id, "running")
    thread = threading.Thread(
        target=executer_graphe_en_flux,
        args=(run_id, graphe, Command(resume={"approved": body.approved})),
        daemon=True,
    )
    thread.start()
    return {"run_id": run_id, "approved": body.approved}


@app.get("/runs/{run_id}/events")
async def flux_sse(run_id: str):
    if run_id not in RUN_EVENTS:
        raise HTTPException(status_code=404, detail="Execution introuvable")

    async def generer():
        index = 0
        while True:
            with RUN_LOCK:
                events = RUN_EVENTS[run_id]
                events_a_envoyer = events[index:] if index < len(events) else []
                index = len(events)

            if not events_a_envoyer:
                await asyncio.sleep(0.05)
                continue

            for ev in events_a_envoyer:
                yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'], ensure_ascii=False)}\n\n"
                if ev["event"] == "end":
                    return

    return StreamingResponse(generer(), media_type="text/event-stream")


@app.get("/workflows/{wf_id}/runs")
def historique_runs(wf_id: str):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, workflow_id, message, status, created_at, output FROM runs WHERE workflow_id = ? ORDER BY created_at DESC",
            (wf_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
