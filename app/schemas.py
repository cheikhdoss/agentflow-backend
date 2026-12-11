from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator


class Position(BaseModel):
    x: float
    y: float


class InputConfig(BaseModel):
    welcome_message: str = ""


class OutputConfig(BaseModel):
    format: Literal["text", "markdown"] = "markdown"


class AgentConfig(BaseModel):
    model: str = "gemini-2.5-flash"
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    system_prompt: str = "Tu es un assistant utile."
    max_iterations: int = Field(default=10, ge=1, le=50)
    memory: bool = True


class ExcelConfig(BaseModel):
    root: str
    allow_write: bool = False
    human_review: bool = True


class FsConfig(BaseModel):
    root: str
    extensions: list[str] = Field(default_factory=lambda: [".xlsx", ".csv", ".txt"])
    allow_write: bool = False
    allow_delete: bool = False
    human_review: bool = True


CONFIG_PAR_TYPE: dict[str, type[BaseModel]] = {
    "input": InputConfig,
    "output": OutputConfig,
    "agent": AgentConfig,
    "excel_tool": ExcelConfig,
    "fs_tool": FsConfig,
}


class Node(BaseModel):
    id: str
    type: Literal["input", "output", "agent", "excel_tool", "fs_tool"]
    position: Position
    data: Any = Field(default_factory=dict)

    @model_validator(mode="after")
    def valider_data_selon_type(self) -> "Node":
        modele_config = CONFIG_PAR_TYPE[self.type]
        if isinstance(self.data, modele_config):
            return self
        self.data = modele_config.model_validate(self.data or {})
        return self


class Edge(BaseModel):
    source: str
    target: str
    targetHandle: str | None = None


class Workflow(BaseModel):
    id: str
    name: str
    nodes: list[Node]
    edges: list[Edge]

    def noeud_unique(self, type_bloc: str) -> Node:
        """Retourne l'unique noeud du type demande ou leve une ValueError."""
        correspondances = [n for n in self.nodes if n.type == type_bloc]
        if len(correspondances) != 1:
            raise ValueError(
                f"Le workflow doit contenir exactement 1 bloc '{type_bloc}' "
                f"(trouve : {len(correspondances)})."
            )
        return correspondances[0]

    def relies_a(self, node_id: str, poignee: str | None = None) -> list[Node]:
        """Retourne les noeuds sources relies a node_id (optionnellement sur une poignee)."""
        sources_ids = {
            e.source
            for e in self.edges
            if e.target == node_id and (poignee is None or e.targetHandle == poignee)
        }
        return [n for n in self.nodes if n.id in sources_ids]
