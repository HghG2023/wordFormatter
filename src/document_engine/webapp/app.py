from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import secrets
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from document_engine.application.contracts import FormattingJobSpec, ReviewDecision
from document_engine.application.service import FormattingService, JobConflict


def create_app(
    state_root: str | Path,
    *,
    provider_config: dict[str, Any] | None = None,
    inline_worker: bool = False,
):
    try:
        from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
        from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
        from fastapi.staticfiles import StaticFiles
        from fastapi.templating import Jinja2Templates
    except ImportError as exc:  # pragma: no cover - exercised by optional install smoke test
        raise RuntimeError("Install the Web dependencies with: pip install -e .[web]") from exc
    # FastAPI resolves postponed annotations against module globals. The Web
    # imports stay optional, so expose only the request types after a successful
    # optional dependency import.
    globals()["Request"] = Request
    globals()["UploadFile"] = UploadFile

    package_root = Path(__file__).parent
    root = Path(state_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    upload_root = root / "uploads"
    upload_root.mkdir(exist_ok=True)
    service = FormattingService(root, provider_config=provider_config)
    secret = _load_secret(root)
    executor = None if inline_worker else ProcessPoolExecutor(max_workers=1)
    futures: dict[str, asyncio.Future[Any]] = {}
    templates = Jinja2Templates(directory=str(package_root / "templates"))

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="WordFormatter 本机工作台", version="1.0.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=str(package_root / "static")), name="static")
    app.state.service = service
    app.state.executor = executor
    app.state.futures = futures

    @app.middleware("http")
    async def local_session_and_csrf(request: Request, call_next):
        host = (request.client.host if request.client else "") or ""
        if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
            return JSONResponse({"code": "LOOPBACK_ONLY", "message": "Only loopback clients are allowed"}, status_code=403)
        session_id = request.cookies.get("wf_session")
        if not session_id or not _valid_session(session_id):
            session_id = secrets.token_urlsafe(24)
        request.state.session_id = session_id
        request.state.csrf_token = _csrf(secret, session_id)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path != "/api/v1/jobs":
            supplied = request.headers.get("x-csrf-token", "")
            if not hmac.compare_digest(supplied, request.state.csrf_token):
                return JSONResponse({"code": "CSRF_INVALID", "message": "CSRF token is missing or invalid"}, status_code=403)
        response = await call_next(request)
        response.set_cookie("wf_session", session_id, httponly=True, samesite="strict", secure=False, max_age=86400)
        response.headers["X-CSRF-Token"] = request.state.csrf_token
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'"
        return response

    @app.exception_handler(JobConflict)
    async def job_conflict_handler(_request: Request, exc: JobConflict):
        status = 501 if exc.code == "PDF_NOT_IMPLEMENTED" else 409
        return JSONResponse({"code": exc.code, "message": str(exc)}, status_code=status)

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        return templates.TemplateResponse(request, "index.html", {
            "csrf": request.state.csrf_token,
            "capabilities": service.capability_list(),
        })

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    async def job_page(job_id: str, request: Request):
        try:
            job = service.get_job(job_id, owner_session=request.state.session_id)
            event_history = service.events(job_id, owner_session=request.state.session_id)
        except KeyError as exc:
            raise HTTPException(404, "Job not found") from exc
        return templates.TemplateResponse(request, "job.html", {
            "csrf": request.state.csrf_token,
            "job": job,
            "reviews": service.reviews(job_id, owner_session=request.state.session_id),
            "event_sequence": event_history[-1]["sequence"] if event_history else 0,
        })

    @app.post("/api/v1/jobs")
    async def create_job(
        request: Request,
        document: UploadFile,
        template: UploadFile | None = None,
        recognition_policy: str = Form("deepseek-rules"),
        mode: str = Form("enterprise"),
        cloud_consent: bool = Form(False),
        capabilities: str = Form(""),
        capability_config: str = Form("{}"),
        table_width_policy: str = Form("preserve"),
        table_repeat_header: bool = Form(False),
        table_row_break_policy: str = Form("auto"),
        image_alignment: str = Form("preserve"),
        image_resize_enabled: bool = Form(False),
        image_max_width_inches: float = Form(6.0),
        image_min_effective_dpi: int = Form(150),
        caption_figure_position: str = Form("below"),
        caption_table_position: str = Form("above"),
        caption_binding_threshold: float = Form(0.72),
        caption_auto_numbering: bool = Form(False),
    ):
        form = await request.form()
        supplied = str(form.get("csrf_token", ""))
        if not hmac.compare_digest(supplied, request.state.csrf_token):
            raise HTTPException(403, "CSRF token is missing or invalid")
        filename = _safe_upload_name(document.filename or "document.docx")
        if not filename.lower().endswith(".docx"):
            raise HTTPException(400, "Only DOCX files are accepted")
        target_dir = upload_root / secrets.token_hex(12)
        target_dir.mkdir()
        target = target_dir / filename
        size = 0
        with target.open("wb") as stream:
            while chunk := await document.read(1024 * 1024):
                size += len(chunk)
                if size > 100 * 1024 * 1024:
                    target.unlink(missing_ok=True)
                    raise HTTPException(413, "DOCX exceeds 100 MiB")
                stream.write(chunk)
        template_path: str | None = None
        if template is not None and template.filename:
            template_name = _safe_upload_name(template.filename)
            if not template_name.lower().endswith(".docx"):
                raise HTTPException(400, "Only DOCX templates are accepted")
            template_target = target_dir / f"template-{template_name}"
            template_size = 0
            with template_target.open("wb") as stream:
                while chunk := await template.read(1024 * 1024):
                    template_size += len(chunk)
                    if template_size > 100 * 1024 * 1024:
                        template_target.unlink(missing_ok=True)
                        raise HTTPException(413, "Template DOCX exceeds 100 MiB")
                    stream.write(chunk)
            template_path = str(template_target)
        selected = _mode_capabilities(mode, capabilities)
        if caption_auto_numbering and "caption_numbering" not in selected:
            selected.append("caption_numbering")
        try:
            config = json.loads(capability_config or "{}")
            config = {key: dict(value) for key, value in config.items() if key in selected and isinstance(value, dict)}
            if "table_style" in selected:
                config.setdefault("table_style", {}).update({
                    "width_policy": table_width_policy,
                    "repeat_header": table_repeat_header,
                    "row_break_policy": table_row_break_policy,
                })
            if "image_layout" in selected:
                config.setdefault("image_layout", {}).update({
                    "alignment": image_alignment,
                    "resize_enabled": image_resize_enabled,
                    "max_width_inches": image_max_width_inches,
                    "preserve_aspect_ratio": True,
                    "min_effective_dpi": image_min_effective_dpi,
                })
            if "caption_style" in selected:
                config.setdefault("caption_style", {}).update({
                    "figure_position": caption_figure_position,
                    "table_position": caption_table_position,
                    "binding_threshold": caption_binding_threshold,
                })
            spec = FormattingJobSpec(
                input_path=str(target),
                template_path=template_path,
                template_type="docx-template" if template_path else "auto",
                recognition_policy=recognition_policy,
                capabilities=selected,
                capability_config=config,
                cloud_consent=bool(cloud_consent),
            )
            job = service.create_job(spec, owner_session=request.state.session_id)
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(400, str(exc)) from exc
        if "text/html" in request.headers.get("accept", ""):
            return RedirectResponse(f"/jobs/{job['job_id']}", status_code=303)
        return JSONResponse(job, status_code=201)

    @app.get("/api/v1/jobs/{job_id}")
    async def get_job(job_id: str, request: Request):
        try:
            return service.get_job(job_id, owner_session=request.state.session_id)
        except KeyError as exc:
            raise HTTPException(404, "Job not found") from exc

    async def dispatch(job_id: str, request: Request, action: str, **kwargs: Any):
        service.get_job(job_id, owner_session=request.state.session_id)
        active = futures.get(job_id)
        if active and not active.done():
            raise JobConflict("JOB_BUSY", "This job already has an active operation")
        kwargs["owner_session"] = request.state.session_id
        if inline_worker:
            result = getattr(service, action)(job_id, **kwargs)
            return JSONResponse(result)
        loop = asyncio.get_running_loop()
        from .worker import execute

        future = loop.run_in_executor(executor, execute, str(root), dict(provider_config or {}), action, job_id, kwargs)
        futures[job_id] = future
        return JSONResponse({"job_id": job_id, "operation": action, "status": "accepted"}, status_code=202)

    @app.post("/api/v1/jobs/{job_id}/plan")
    async def plan(job_id: str, request: Request):
        return await dispatch(job_id, request, "plan")

    @app.get("/api/v1/jobs/{job_id}/reviews")
    async def reviews(job_id: str, request: Request):
        return {"items": service.reviews(job_id, owner_session=request.state.session_id)}

    @app.post("/api/v1/jobs/{job_id}/reviews/{review_id}/decisions")
    async def review_decision(job_id: str, review_id: str, request: Request):
        payload = await request.json()
        try:
            decision = ReviewDecision(review_id=review_id, **payload)
            return service.decide_review(job_id, review_id, decision, owner_session=request.state.session_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/v1/jobs/{job_id}/run")
    async def run(job_id: str, request: Request):
        return await dispatch(job_id, request, "run")

    @app.post("/api/v1/jobs/{job_id}/verify")
    async def verify(job_id: str, request: Request):
        return await dispatch(job_id, request, "verify")

    @app.post("/api/v1/jobs/{job_id}/release-approval")
    async def release(job_id: str, request: Request):
        payload = await request.json()
        try:
            return service.release(
                job_id, reviewer=str(payload.get("reviewer", "")), artifact_hash=str(payload.get("artifact_hash", "")),
                owner_session=request.state.session_id,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/v1/jobs/{job_id}/cancel")
    async def cancel(job_id: str, request: Request):
        current = service.store.get_job(job_id, owner_session=request.state.session_id)
        if current["stage"] in {"cancel_requested", "cancelled"}:
            return service.get_job(job_id, owner_session=request.state.session_id)
        if current["stage"] in {"released", "failed"}:
            raise JobConflict("JOB_TERMINAL", "A terminal job cannot be cancelled")
        service.store.update_job(job_id, stage="cancel_requested", pipeline_status="blocked", release_status="not_ready")
        service.store.invalidate_approvals(job_id)
        service.store.append_event(job_id, {"stage": "job", "event": "cancel_requested", "status": "blocked"})
        return service.get_job(job_id, owner_session=request.state.session_id)

    @app.get("/api/v1/jobs/{job_id}/events")
    async def events(job_id: str, request: Request, after: int = 0):
        async def stream() -> AsyncIterator[str]:
            sequence = after
            while True:
                if await request.is_disconnected():
                    break
                events = service.events(job_id, sequence, owner_session=request.state.session_id)
                for event in events:
                    sequence = int(event["sequence"])
                    yield f"id: {sequence}\nevent: progress\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                yield ": heartbeat\n\n"
                await asyncio.sleep(1)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @app.get("/api/v1/jobs/{job_id}/artifacts/{kind}")
    async def artifact(job_id: str, kind: str, request: Request):
        try:
            path = service.artifact(job_id, kind, owner_session=request.state.session_id)
        except KeyError as exc:
            raise HTTPException(404, "Artifact not found") from exc
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document" if path.suffix == ".docx" else "application/zip"
        return FileResponse(path, media_type=media, filename=path.name)

    return app


def _load_secret(root: Path) -> bytes:
    path = root / ".web-secret"
    if path.exists():
        return path.read_bytes()
    value = secrets.token_bytes(32)
    path.write_bytes(value)
    return value


def _csrf(secret: bytes, session_id: str) -> str:
    return hmac.new(secret, session_id.encode("utf-8"), hashlib.sha256).hexdigest()


def _valid_session(value: str) -> bool:
    return 16 <= len(value) <= 128 and all(character.isalnum() or character in "-_" for character in value)


def _safe_upload_name(value: str) -> str:
    name = Path(value.replace("\\", "/")).name
    return "".join(character for character in name if character.isalnum() or character in "._- ()[]") or "document.docx"


def _mode_capabilities(mode: str, custom: str) -> list[str]:
    if mode == "headings":
        return ["heading_style"]
    if mode == "tables":
        return ["table_style"]
    if mode == "custom":
        values = [item.strip() for item in custom.split(",") if item.strip()]
        return values
    return ["heading_style", "paragraph_style", "table_style", "image_layout", "caption_style"]
