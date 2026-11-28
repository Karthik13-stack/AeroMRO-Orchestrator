"""FastAPI application factory: REST + WebSocket + built frontend served from one process."""
from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from .api.rest import DISCLAIMER, router
from .api.ws import TOPICS, Hub
from .config import Settings, get_settings
from .logging import setup_logging
from .services.runtime import Runtime
from .services.story import TELEMETRY_INTERVAL_S, SimulationService, telemetry_frame
from .services.system import System, build_system

log = logging.getLogger("aeromro")

# explicit types: the Windows registry can map .js to text/plain, which browsers refuse for modules
MEDIA_TYPES = {".js": "application/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml",
               ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".avif": "image/avif",
               ".mp4": "video/mp4", ".webm": "video/webm", ".glb": "model/gltf-binary", ".woff": "font/woff", ".woff2": "font/woff2",
               ".html": "text/html"}


def create_app(settings: Optional[Settings] = None, system: Optional[System] = None) -> FastAPI:
    settings = settings or get_settings()
    hub = Hub()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        setup_logging(settings.log_level, settings.log_json)
        sysm = system or build_system(settings, notify=hub.publish_threadsafe)
        if system is not None:
            sysm.orchestrator.d.notify = hub.publish_threadsafe
        rt = Runtime(sysm, hub)
        app.state.rt = rt
        app.state.sim_service = SimulationService(sysm)
        await rt.start()
        log.info("AeroMRO Orchestrator ready on http://%s:%s (%s)", settings.host, settings.port, DISCLAIMER)
        try:
            yield
        finally:
            await app.state.sim_service.stop()
            await rt.stop()
            if system is None:
                sysm.close()

    app = FastAPI(title="AeroMRO Orchestrator", version="1.0.0", description=DISCLAIMER, lifespan=lifespan)
    app.include_router(router)

    @app.websocket("/ws")
    async def ws(websocket: WebSocket, topics: str = ",".join(TOPICS)):
        wanted = {t.strip() for t in topics.split(",") if t.strip()}
        if not wanted or not wanted <= set(TOPICS):
            await websocket.close(code=1008, reason=f"unknown topic; valid topics: {', '.join(TOPICS)}")
            return
        await websocket.accept()
        client = hub.add(wanted)
        try:
            await websocket.send_json({"topic": "hello", "data": {"topics": sorted(wanted), "disclaimer": DISCLAIMER}})
            while not client.closed:
                if not client.q:
                    client.event.clear()
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(client.event.wait(), timeout=1.0)
                    continue
                await websocket.send_text(client.q.popleft())
            await websocket.close(code=1013, reason="slow consumer on a lossless topic")
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            hub.remove(client)

    @app.websocket("/ws/telemetry")
    async def ws_telemetry(websocket: WebSocket):
        """Story-page feed (about 2.5 Hz). Keeps sending while the simulator is paused, flagged `paused`."""
        await websocket.accept()
        rt = websocket.app.state.rt
        try:
            while True:
                await websocket.send_json(await asyncio.to_thread(telemetry_frame, rt))
                # waiting on receive (not sleep) notices a client disconnect at once
                with contextlib.suppress(asyncio.TimeoutError):
                    msg = await asyncio.wait_for(websocket.receive(), timeout=TELEMETRY_INTERVAL_S)
                    if msg["type"] == "websocket.disconnect":
                        break
        except (WebSocketDisconnect, RuntimeError):
            pass

    dist = Path(settings.frontend_dist)
    if not dist.exists() and settings.frontend_dist == "frontend/dist":  # started from another directory
        dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    dist = dist.resolve()

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def spa(full_path: str):
        """Built frontend. FileResponse honours HTTP Range requests, which video scrubbing needs."""
        top = full_path.split("/", 1)[0]
        if top in ("api", "ws"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if not dist.exists():
            return JSONResponse({"detail": "Frontend bundle not built. Run setup (npm run build in frontend/), "
                                           "or use the API at /api/health and /docs."})
        target = (dist / full_path).resolve()
        if full_path and target.is_file() and dist in target.parents:  # path-traversal guard
            return FileResponse(target, media_type=MEDIA_TYPES.get(target.suffix.lower()))
        if top in ("assets", "media", "models", "sky"):  # a missing asset is a 404, never an HTML page
            return JSONResponse({"detail": "asset not found"}, status_code=404)
        index = dist / ("console/index.html" if top == "console" else "index.html")
        if not index.is_file():
            index = dist / "index.html"
        if index.is_file():  # console deep links (/console/proposals/...) are routed by the client
            return FileResponse(index, media_type="text/html")
        return JSONResponse({"detail": f"{index.name} missing from the frontend bundle"}, status_code=404)

    return app
