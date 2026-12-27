from typing import Any, Literal

from pydantic import BaseModel, Field

AppState = Literal["idle", "listening", "paused", "degraded", "error"]


class Component(BaseModel):
    status: Literal[
        "found", "missing", "idle", "not_loaded", "loading", "ready", "error"
    ]
    detail: str | None = None


class Health(BaseModel):
    version: str
    state: AppState
    components: dict[str, Component]


class Event(BaseModel):
    type: str
    ts: float
    data: dict[str, Any]


class TranscriptSegment(BaseModel):
    id: int
    speaker: Literal["YOU", "PEER"]
    text: str
    t_start: float
    t_end: float


class Config(BaseModel):
    repo_path: str | None = None
    mouse_button: Literal["x1", "x2"] | None = None
    warm_enabled: bool = False
    provider: str | None = None
    model: str | None = None
    effort: str | None = None
    speech_model: str | None = None


class ConnectorInfo(BaseModel):
    id: str
    label: str
    installed: bool
    supported: bool
    signed_in: bool | None
    detail: str | None
    note: str | None


class Models(BaseModel):
    models: list[str]
    efforts: dict[str, list[str]] = {}


class QueryRequest(BaseModel):
    question: str | None = Field(default=None, max_length=500)


class QueryStarted(BaseModel):
    query_id: str


class ShareRequest(BaseModel):
    query_id: str = Field(max_length=64)


class Shared(BaseModel):
    path: str


class Transcript(BaseModel):
    segments: list[TranscriptSegment]
