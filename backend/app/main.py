"""FastAPI application factory."""

import asyncio
import secrets
import shutil
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from starlette.types import ASGIApp, Receive, Scope, Send

from .context.code_search import find_rg
from .core import Core
from .harnesses.registry import Connector
from .hub import EventHub
from .schemas import (
    Component,
    Config,
    ConnectorInfo,
    Event,
    Health,
    Models,
    QueryRequest,
    QueryStarted,
    Shared,
    ShareRequest,
    Transcript,
)
from .session import Session

VERSION = "0.1.0"


class LocalAuth:
    """Require the launch token and a loopback Host on every HTTP and WebSocket request."""

    def __init__(self, app: ASGIApp, token: str, port: int) -> None:
        self.app = app
        self.authorization = f"Bearer {token}".encode()
        self.host = f"127.0.0.1:{port}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        allowed = headers.get(b"host") == self.host and secrets.compare_digest(
            headers.get(b"authorization", b""), self.authorization
        )
        if allowed:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            # Closing before accept makes the server answer the handshake with 403.
            await send({"type": "websocket.close", "code": 1008})
            return
        await send({"type": "http.response.start", "status": 401, "headers": []})
        await send({"type": "http.response.body", "body": b""})


def _tool(path: str | None) -> Component:
    return Component(status="found" if path else "missing", detail=path)


def check_tools() -> dict[str, Component]:
    return {"rg": _tool(find_rg()), "git": _tool(shutil.which("git"))}


def create_app(
    token: str, port: int, session: Session | None = None, connectors: dict[str, Connector] | None = None
) -> FastAPI:
    hub = EventHub()

    def event(kind: str, data: dict) -> dict:
        return Event(type=kind, ts=time.time(), data=data).model_dump()

    def emit(kind: str, data: dict) -> None:
        hub.publish(event(kind, data))

    core = Core(emit, session, connectors)
    session, queries, connectors = core.session, core.queries, core.connectors

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        core.start()
        yield
        core.close()

    app = FastAPI(
        title="unfogme", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.add_middleware(LocalAuth, token=token, port=port)

    @app.get("/health")
    def health() -> Health:
        components = {"audio": session.audio, "stt": session.stt(), **check_tools()}
        return Health(version=VERSION, state=session.state, components=components)

    @app.post("/session/start", status_code=204)
    @app.post("/session/resume", status_code=204)
    def start() -> None:
        try:
            session.start()
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/session/pause", status_code=204)
    def pause() -> None:
        session.pause()

    @app.post("/session/stop", status_code=204)
    def stop() -> None:
        session.stop()

    @app.delete("/session/buffer", status_code=204)
    def clear() -> None:
        session.clear()

    @app.get("/transcript")
    def transcript(seconds: float = Query(90, gt=0, le=90)) -> Transcript:
        return Transcript(segments=[s.to_dict() for s in session.buffer.slice(seconds)])

    @app.get("/config")
    def get_config() -> Config:
        return Config(
            repo_path=str(queries.repo) if queries.repo else None,
            mouse_button=core.mouse.button,
            warm_enabled=core.warm.enabled,
            speech_model=core.speech_model,
            **core.selected,
        )

    @app.put("/config", status_code=204)
    def put_config(config: Config) -> None:
        """Changes only the fields that are sent."""
        sent = config.model_fields_set
        try:
            if config.speech_model:
                core.set_speech_model(config.speech_model)
            if sent & {"provider", "model", "effort"}:
                core.set_model(config.provider, config.model, config.effort)
            if config.repo_path:
                core.set_repo(config.repo_path)
            if "warm_enabled" in sent:
                core.set_warm(config.warm_enabled)
            if "mouse_button" in sent:
                core.set_mouse_button(config.mouse_button)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

    def connector(connector_id: str) -> Connector:
        if connector_id not in connectors:
            raise HTTPException(404, "Unknown connector")
        return connectors[connector_id]

    @app.get("/connectors")
    def list_connectors() -> list[ConnectorInfo]:
        return [ConnectorInfo(**c.describe()) for c in connectors.values()]

    @app.get("/connectors/{connector_id}/models")
    def list_models(connector_id: str) -> Models:
        found = connector(connector_id)
        return Models(models=found.models(), efforts=found.efforts())

    @app.post("/connectors/{connector_id}/login", status_code=204)
    def login(connector_id: str) -> None:
        try:
            connector(connector_id).sign_in()
        except (ValueError, OSError) as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/query", status_code=202)
    def query(request: QueryRequest) -> QueryStarted:
        return QueryStarted(query_id=queries.start(request.question))

    @app.delete("/query/{query_id}", status_code=204)
    def cancel_query(query_id: str) -> None:
        queries.cancel(query_id)

    @app.post("/share")
    def share(request: ShareRequest) -> Shared:
        # No destination is accepted: a window can only save into the shares folder.
        try:
            return Shared(path=str(queries.share(request.query_id)))
        except ValueError as error:
            raise HTTPException(404, str(error)) from error
        except OSError as error:
            raise HTTPException(500, f"Could not save the file: {error.strerror or error}") from error

    @app.websocket("/events")
    async def events(socket: WebSocket) -> None:
        await socket.accept()
        client = hub.subscribe()
        _, queue = client

        async def forward() -> None:
            while True:
                await socket.send_json(await queue.get())

        await socket.send_json(event("state", {"state": session.state}))
        sender = asyncio.create_task(forward())
        try:
            while True:
                await socket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            hub.unsubscribe(client)

    return app
