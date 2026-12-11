# AgentFlow — Context & API Contract for Front-End AI (Google AI Studio)

You are building the **Front-End** of **AgentFlow**, a visual no-code AI agent builder (in the spirit of n8n / Langflow) for an academic project (ISI M2GL — Ingénierie Logicielle AI-Native 2).

The **Back-End** (Python + FastAPI + LangChain + LangGraph + SQLite) is **already implemented and running** on `http://localhost:8000` (with CORS enabled for `*`). Your job is to build a clean, responsive, production-grade **React + TypeScript + Vite + `@xyflow/react` (React Flow) + Zustand + Tailwind CSS** interface that connects to this exact backend.

---

## 1. Tech Stack for Front-End
- **Framework**: React + TypeScript + Vite
- **Canvas**: `@xyflow/react` (React Flow)
- **State Management**: `zustand`
- **Styling**: Tailwind CSS
- **Icons**: `lucide-react`

---

## 2. Exact Workflow JSON Contract (`toObject()` compatible)

The backend validates every workflow with Pydantic (`app/schemas.py`). The JSON sent to and received from the API **must** follow this exact structure:

```json
{
  "id": "wf-notes",
  "name": "Rapport de notes M2GL",
  "nodes": [
    {
      "id": "in",
      "type": "input",
      "position": { "x": 40, "y": 140 },
      "data": { "welcome_message": "Pret pour traiter notes_M2GL.xlsx" }
    },
    {
      "id": "agent",
      "type": "agent",
      "position": { "x": 320, "y": 120 },
      "data": {
        "model": "gemini-2.5-flash",
        "temperature": 0,
        "system_prompt": "Tu es l'assistant de la scolarite M2GL...",
        "max_iterations": 12,
        "memory": true
      }
    },
    {
      "id": "excel",
      "type": "excel_tool",
      "position": { "x": 200, "y": 340 },
      "data": {
        "root": "workspace",
        "allow_write": true,
        "human_review": true
      }
    },
    {
      "id": "fs",
      "type": "fs_tool",
      "position": { "x": 460, "y": 340 },
      "data": {
        "root": "workspace",
        "extensions": [".xlsx", ".csv", ".txt"],
        "allow_write": true,
        "allow_delete": false,
        "human_review": true
      }
    },
    {
      "id": "out",
      "type": "output",
      "position": { "x": 640, "y": 140 },
      "data": { "format": "markdown" }
    }
  ],
  "edges": [
    { "source": "in", "target": "agent" },
    { "source": "excel", "target": "agent", "targetHandle": "tools" },
    { "source": "fs", "target": "agent", "targetHandle": "tools" },
    { "source": "agent", "target": "out" }
  ]
}
```

### Node Types & Configurable `data` Fields

| `type` | Role | Configurable `data` fields & defaults |
| :--- | :--- | :--- |
| `"input"` | User chat entry | `welcome_message: string` (`""`) |
| `"agent"` | LLM ReAct agent (only 1 allowed) | `model: string` (`"gemini-2.5-flash"`, or `"ollama:<model>"`), `temperature: number` (`0.0`, 0–2), `system_prompt: string`, `max_iterations: number` (`10`, 1–50), `memory: boolean` (`true`) |
| `"excel_tool"` | Tool01 — Excel (`openpyxl`) | `root: string` (required, e.g. `"workspace"`), `allow_write: boolean` (`false`), `human_review: boolean` (`true`) |
| `"fs_tool"` | Tool02 — Filesystem | `root: string` (required, e.g. `"workspace"`), `extensions: string[]` (`[".xlsx", ".csv", ".txt"]`), `allow_write: boolean` (`false`), `allow_delete: boolean` (`false`), `human_review: boolean` (`true`) |
| `"output"` | Final answer display | `format: "markdown" \| "text"` (`"markdown"`) |

### Edge Connection Rules (CRITICAL)
- `input` → `agent` (standard target handle)
- `agent` → `output` (standard source/target handle)
- `excel_tool` / `fs_tool` → `agent` **MUST** set `targetHandle: "tools"` on the edge! The `AgentNode` component must expose a `<Handle id="tools" type="target" position={Position.Bottom} />`.

---

## 3. Complete Backend API Reference (`http://localhost:8000`)

### Workflow CRUD & Validation
- **`GET /workflows`** → Returns `[{ id, name, updated_at }]`
- **`POST /workflows`** (Body: `Workflow`) → Creates/replaces workflow in SQLite, returns `Workflow`
- **`GET /workflows/{id}`** → Returns `Workflow` JSON (or `404`)
- **`PUT /workflows/{id}`** (Body: `Workflow`) → Saves/updates workflow in SQLite, returns `Workflow`
- **`POST /workflows/{id}/validate`** (Optional Body: `Workflow`, otherwise loads from DB) → Returns:
  ```json
  {
    "valid": false,
    "errors": [
      { "node_id": "fs", "message": "Outil non relie a la poignee 'tools' de l'Agent." },
      { "node_id": "excel", "message": "Dossier racine inexistant : bad/path" }
    ]
  }
  ```

### Execution, SSE Streaming & Human-in-the-Loop (HITL)
- **`POST /workflows/{id}/runs`**
  - Body: `{ "message": "Calcule la moyenne de chaque etudiant..." }`
  - Returns `200`: `{ "run_id": "a1b2c3d4e5f6", "status": "running" }` (or `400` with `{ detail: { errors: [...] } }` if invalid).
- **`GET /runs/{run_id}/events`** (`text/event-stream` SSE)
  - Emits named SSE events (`event: <type>\ndata: <json>\n\n`). Listen with `EventSource` + `source.addEventListener(...)`:
    1. `node_start`: `{ "node": "modele" | "validation" | "outils" }`
    2. `tool_call`: `{ "id": "tc1", "name": "excel_lister_feuilles", "args": { "fichier": "notes_M2GL.xlsx" } }`
    3. `tool_result`: `{ "tool_call_id": "tc1", "name": "excel_lister_feuilles", "content": "[...]" }`
    4. `interrupt`: `{ "type": "human_review", "tool_calls": [{ "id": "...", "name": "excel_ecrire_cellules", "args": { ... } }] }`
       - **Important**: The graph pauses on SQLite checkpointer until the user approves or refuses!
    5. `message`: `{ "content": "Final assistant response..." }`
    6. `end`: `{ "status": "completed" | "error", "output": "..." }` → Close `EventSource` here.
- **`POST /runs/{run_id}/decision`**
  - Body: `{ "approved": true }` or `{ "approved": false }`
  - Resumes the paused LangGraph execution and continues pushing events to the **same** `/runs/{run_id}/events` SSE stream.
- **`GET /workflows/{id}/runs`**
  - Returns execution history: `[{ id, workflow_id, message, status, created_at, output }]`.

---

## 4. Required UI Features Checklist

1. **Top Toolbar**:
   - Editable workflow name
   - **Valider** button (calls `POST /workflows/{id}/validate` and highlights invalid nodes in red with their error message)
   - **Sauvegarder** button (calls `PUT /workflows/{id}`)
   - **Exporter JSON** / **Importer JSON** buttons
   - **Chat** toggle button
2. **Left Palette**:
   - Draggable cards for all 5 block types (`input`, `agent`, `excel_tool`, `fs_tool`, `output`) that drop onto the React Flow canvas.
3. **Center React Flow Canvas**:
   - Custom node components with clear handles (especially the `"tools"` handle on `agent`).
   - Live execution highlight: when SSE emits `node_start`, highlight the corresponding node(s) (`"modele"` → `agent`, `"outils"` → `excel_tool` & `fs_tool`, `"validation"` → `agent` in amber/warning state).
   - Background grid, Controls, MiniMap.
4. **Right Side Panel 1 — Block Configuration**:
   - Opens when a node is clicked; edits `node.data` in real time in the Zustand store.
5. **Right Side Panel 2 — Live Chat, Trace & HITL Approval**:
   - Prompt input + "Run" button (auto-saves workflow via `PUT /workflows/{id}`, then calls `POST /workflows/{id}/runs`, then opens `EventSource`).
   - Live trace log showing `node_start`, `tool_call` (name + JSON args), `tool_result`, and final `message`.
   - **Approval Banner** when `interrupt` arrives: shows the pending write tool call(s) and **Approuver** / **Refuser** buttons calling `POST /runs/{run_id}/decision`.
   - **History tab** fetching `GET /workflows/{id}/runs`.

---

## 5. Imposed Demo Scenario (for testing)

The backend `workspace/` folder already contains `notes_M2GL.xlsx` (3 sheets: `Maths`, `Agents_IA`, `Genie_Logiciel`).
Default/test prompt for the demo:
> *"Calcule la moyenne de chaque étudiant, ajoute une colonne Moyenne, crée resultats.xlsx avec le classement, puis range les anciens fichiers dans un dossier archives."*

---

## 6. Running the Backend Locally

```powershell
cd agentflow-backend
# Set your Gemini API key (or use ollama:<model> in the Agent block)
$env:GOOGLE_API_KEY="YOUR_GEMINI_API_KEY"
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Run backend unit & integration tests (no network required, uses simulated LLM):
```powershell
.\.venv\Scripts\python -m pytest -v
```
