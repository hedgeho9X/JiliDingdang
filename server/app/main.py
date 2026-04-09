from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .camera import CameraService
from .config import settings
from .db import Database
from .events import EventBroker
from .printer import create_printer
from .runtime import EmbeddedHermesRuntimeService
from .scheduler import CronScheduler, next_run_from
from .schemas import (
    AnalysisBatchDetail,
    AnalysisBatchRecord,
    CameraCaptureRequest,
    CameraCaptureResponse,
    CameraStatusResponse,
    ChatRequest,
    ChatResponse,
    CronJobCreate,
    CronJobRecord,
    CronRunDetail,
    CronRunRecord,
    CronJobUpdate,
    DashboardResponse,
    MessageRecord,
    ObservationRecord,
    PrintLogRecord,
    PrinterPrintTextRequest,
    PrinterPrintTextResponse,
    PrinterStatusResponse,
    SessionMessagesResponse,
    SessionSummary,
    StatusResponse,
    TimelineCaptureRecord,
    TimelineCapturePreview,
    TimelineCaptureRegister,
    TimelineFeedEntry,
    TimelineFeedResponse,
    TimelineEntriesResponse,
    TimelineEntryDetailResponse,
    TimelineEntryRecord,
    TimelineObservationListResponse,
    TimelineRecomputeResponse,
    TimelineStatusResponse,
    TimelineTickResponse,
    TimelineRunRecord,
    ToolTrace,
)
from .timeline import TimelinePipelineService
from .tools import DeviceToolbox


logger = logging.getLogger(__name__)
db = Database(settings.db_path)
broker = EventBroker()
timeline_service = TimelinePipelineService(db, settings, broker)
camera_service = CameraService(
    settings.data_dir,
    timeline_service,
    enabled=settings.camera_enabled,
    device_index=settings.camera_device_index,
    interval_seconds=settings.camera_interval_seconds,
    jpeg_quality=settings.camera_jpeg_quality,
    frame_width=settings.camera_frame_width,
    frame_height=settings.camera_frame_height,
    warmup_frames=settings.camera_warmup_frames,
)
printer_bridge = create_printer(
    mode=settings.printer_mode,
    serial_port=settings.printer_port,
    serial_baud=settings.printer_baud,
    text_width=settings.printer_width,
    feed_lines=settings.printer_feed_lines,
    text_font_size=settings.printer_font_size,
)
scheduler: CronScheduler | None = None
toolbox = DeviceToolbox(
    db,
    settings,
    camera_service=camera_service,
    printer_bridge=printer_bridge,
    scheduler_running_provider=lambda: bool(scheduler and scheduler.is_running),
    timeline_status_provider=timeline_service.get_status,
)
runtime = EmbeddedHermesRuntimeService(db, settings, toolbox)


def sse_event(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def persist_tool_calls(session_id: str, assistant_message_id: int, result) -> list[ToolTrace]:
    tool_records: list[ToolTrace] = []
    for tool_call in result.tool_calls:
        record = db.add_tool_call(
            session_id,
            assistant_message_id,
            tool_call.name,
            json.dumps(tool_call.arguments, ensure_ascii=False),
            tool_call.status,
            json.dumps(tool_call.result, ensure_ascii=False),
            tool_call.created_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
            tool_call.finished_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
        )
        payload_record = ToolTrace(
            id=record["id"],
            name=record["name"],
            arguments=json.loads(record["arguments_json"]),
            status=record["status"],
            result=json.loads(record["result_json"]),
            created_at=record["created_at"],
            finished_at=record["finished_at"],
        )
        tool_records.append(payload_record)
        await broker.publish("tool_call.created", {"session_id": session_id, "tool_call": payload_record.model_dump()})
    return tool_records


async def persist_agent_result(session_id: str, result) -> tuple[dict[str, Any], list[ToolTrace]]:
    assistant_message = db.add_message(session_id, "assistant", result.assistant_message)
    await broker.publish("message.created", {"session_id": session_id, "message": assistant_message})
    tool_records = await persist_tool_calls(session_id, assistant_message["id"], result)
    if result.raw_messages:
        db.save_runtime_messages(session_id, result.raw_messages)
    await broker.publish("session.updated", {"session_id": session_id})
    return assistant_message, tool_records


def message_record_from_row(row: dict[str, Any]) -> MessageRecord:
    tools = [
        ToolTrace(
            id=tool["id"],
            name=tool["name"],
            arguments=json.loads(tool["arguments_json"]),
            status=tool["status"],
            result=json.loads(tool["result_json"]),
            created_at=tool["created_at"],
            finished_at=tool["finished_at"],
        )
        for tool in row["tool_calls"]
    ]
    return MessageRecord(
        id=row["id"],
        session_id=row["session_id"],
        role=row["role"],
        content=row["content"],
        created_at=row["created_at"],
        tool_calls=tools,
    )


def timeline_capture_preview_from_row(row: dict[str, Any]) -> TimelineCapturePreview:
    return TimelineCapturePreview(
        id=int(row["id"]),
        captured_at=str(row["captured_at"]),
        image_url=f"/api/device/camera/captures/{row['id']}/image",
        source_type=str(row["source_type"]),
        width=row.get("width"),
        height=row.get("height"),
        source_meta=dict(row.get("source_meta") or {}),
    )


async def execute_cron_job(job: dict[str, Any], source: str) -> dict[str, Any]:
    now = datetime.now(UTC).replace(microsecond=0)
    session = db.get_or_create_session(None, f"[cron] {job['name']} · {now.strftime('%m-%d %H:%M:%S')}")
    history: list[dict[str, Any]] = []
    user = db.add_message(session["id"], "user", f"[cron:{source}] {job['prompt']}")
    await broker.publish("message.created", {"session_id": session["id"], "message": user})
    result = await runtime.run_turn(
        session["id"],
        job["prompt"],
        history,
    )
    assistant_message, _ = await persist_agent_result(session["id"], result)
    return {
        "output": result.assistant_message,
        "session_id": session["id"],
        "user_message_id": user["id"],
        "assistant_message_id": assistant_message["id"],
    }


async def log_startup_device_status() -> None:
    try:
        printer_status = toolbox.get_printer_snapshot()
        log_method = logger.info if printer_status.get("ready") else logger.warning
        log_method(
            "Startup printer status: backend=%s ready=%s detail=%s",
            printer_status.get("backend"),
            printer_status.get("ready"),
            printer_status.get("detail"),
        )
    except Exception:
        logger.exception("Failed to probe printer status during startup")

    try:
        camera_status = camera_service.get_status()
        log_method = logger.info if camera_status.get("ready") else logger.warning
        log_method(
            "Startup camera status: enabled=%s ready=%s device=%s detail=%s",
            camera_status.get("enabled"),
            camera_status.get("ready"),
            camera_status.get("device_path"),
            camera_status.get("last_error") or ("Camera device is ready." if camera_status.get("ready") else "camera unavailable"),
        )
    except Exception:
        logger.exception("Failed to probe camera status during startup")


@asynccontextmanager
async def lifespan(app: FastAPI):
    del app
    db.initialize()
    global scheduler
    scheduler = CronScheduler(
        db=db,
        poll_seconds=settings.scheduler_poll_seconds,
        on_trigger=execute_cron_job,
    )
    await scheduler.start()
    await timeline_service.start()
    await camera_service.start()
    await log_startup_device_status()
    yield
    await camera_service.stop()
    await timeline_service.stop()
    if scheduler is not None:
        await scheduler.stop()


app = FastAPI(title=settings.project_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(settings.static_dir / "index.html")


@app.get("/console")
async def console_index() -> FileResponse:
    return FileResponse(settings.console_static_dir / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
async def post_chat(payload: ChatRequest) -> ChatResponse:
    session = db.get_or_create_session(payload.session_id, payload.message)
    history = db.get_runtime_messages(session["id"]) or db.get_message_history_for_runtime(session["id"])
    user_message = db.add_message(session["id"], "user", payload.message)
    await broker.publish("message.created", {"session_id": session["id"], "message": user_message})
    await broker.publish("session.updated", {"session_id": session["id"]})

    result = await runtime.run_turn(session["id"], payload.message, history)
    assistant_message, tool_records = await persist_agent_result(session["id"], result)
    return ChatResponse(
        session_id=session["id"],
        user_message_id=user_message["id"],
        assistant_message_id=assistant_message["id"],
        assistant_message=result.assistant_message,
        tool_calls=tool_records,
    )


@app.post("/api/chat/stream")
async def post_chat_stream(payload: ChatRequest) -> StreamingResponse:
    session = db.get_or_create_session(payload.session_id, payload.message)
    history = db.get_runtime_messages(session["id"]) or db.get_message_history_for_runtime(session["id"])
    user_message = db.add_message(session["id"], "user", payload.message)
    await broker.publish("message.created", {"session_id": session["id"], "message": user_message})
    await broker.publish("session.updated", {"session_id": session["id"]})

    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def on_delta(delta: str) -> None:
        if delta:
            await queue.put(sse_event("delta", {"text": delta}))

    async def on_tool_event(payload: dict[str, Any]) -> None:
        await queue.put(sse_event("tool", payload))

    async def produce() -> None:
        try:
            await queue.put(
                sse_event(
                    "session",
                    {
                        "session_id": session["id"],
                        "user_message_id": user_message["id"],
                    },
                )
            )
            result = await runtime.run_turn(
                session["id"],
                payload.message,
                history,
                stream_callback=on_delta,
                tool_event_callback=on_tool_event,
            )
            assistant_message, tool_records = await persist_agent_result(session["id"], result)
            await queue.put(
                sse_event(
                    "done",
                    {
                        "session_id": session["id"],
                        "user_message_id": user_message["id"],
                        "assistant_message_id": assistant_message["id"],
                        "assistant_message": result.assistant_message,
                        "tool_calls": [record.model_dump() for record in tool_records],
                        "runtime": result.runtime,
                    },
                )
            )
        except Exception as exc:
            logger.exception("Streaming chat failed: %s", exc)
            await queue.put(sse_event("error", {"message": str(exc)}))
        finally:
            await queue.put(None)

    producer = asyncio.create_task(produce())

    async def event_stream():
        try:
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield chunk
        finally:
            if not producer.done():
                producer.cancel()
                with suppress(asyncio.CancelledError):
                    await producer

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/sessions", response_model=list[SessionSummary])
async def list_sessions() -> list[SessionSummary]:
    return [SessionSummary(**row) for row in db.list_sessions()]


@app.get("/api/sessions/{session_id}/messages", response_model=SessionMessagesResponse)
async def get_session_messages(session_id: str) -> SessionMessagesResponse:
    session = db.get_session_summary(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Unknown session")
    messages = [message_record_from_row(row) for row in db.list_messages(session_id)]
    return SessionMessagesResponse(session=SessionSummary(**session), messages=messages)


@app.get("/api/status", response_model=StatusResponse)
async def get_status() -> StatusResponse:
    runtime_status = runtime.get_status()
    timeline_status = timeline_service.get_status()
    return StatusResponse(
        runtime={
            "mode": "embedded-hermes-service",
            "provider": runtime_status["active_runtime"],
            "cwd": str(settings.repo_root),
            "shell_timeout_seconds": settings.shell_timeout_seconds,
            "hermes_configured": runtime_status["hermes_configured"],
            "hermes_model": runtime_status["hermes_model"],
            "hermes_provider": runtime_status["hermes_provider"],
            "hermes_base_url": runtime_status["hermes_base_url"],
            "hermes_api_mode": runtime_status["hermes_api_mode"],
            "reason": runtime_status["reason"],
        },
        scheduler={
            "running": bool(scheduler and scheduler.is_running),
            "poll_seconds": settings.scheduler_poll_seconds,
            "job_count": db.count_table("cron_jobs"),
        },
        storage={
            "path": str(settings.db_path),
            "sessions": db.count_table("sessions"),
            "messages": db.count_table("messages"),
            "tool_calls": db.count_table("tool_calls"),
            "runtime_messages": db.count_table("runtime_messages"),
        },
        devices=toolbox.get_device_snapshot(
            scheduler_running=bool(scheduler and scheduler.is_running),
            timeline_status=timeline_status,
        ),
    )


@app.get("/api/device/camera/status", response_model=CameraStatusResponse)
async def get_camera_status() -> CameraStatusResponse:
    return CameraStatusResponse(**camera_service.get_status())


@app.post("/api/device/camera/capture", response_model=CameraCaptureResponse)
async def capture_camera(payload: CameraCaptureRequest | None = None) -> CameraCaptureResponse:
    payload = payload or CameraCaptureRequest()
    result = await camera_service.capture(
        reason=payload.reason,
        source=payload.source,
        register_timeline=payload.register_timeline,
    )
    if not result.get("captured"):
        raise HTTPException(status_code=503, detail=str(result.get("reason") or "camera capture failed"))
    return CameraCaptureResponse(**result)


@app.get("/api/device/camera/preview")
async def preview_camera() -> Response:
    result = await camera_service.capture(
        reason="debug_console_preview",
        source="debug_preview",
        register_timeline=False,
    )
    if not result.get("captured"):
        raise HTTPException(status_code=503, detail=str(result.get("reason") or "camera preview failed"))
    storage_path = Path(str(result["storage_path"]))
    try:
        content = storage_path.read_bytes()
    finally:
        with suppress(FileNotFoundError):
            storage_path.unlink()
    return Response(
        content=content,
        media_type=str(result.get("mime_type") or "image/jpeg"),
        headers={
            "Cache-Control": "no-store",
            "X-Captured-At": str(result.get("captured_at") or ""),
        },
    )


@app.get("/api/device/camera/captures/{capture_id}/image")
async def get_camera_capture_image(capture_id: int) -> FileResponse:
    capture = db.get_timeline_capture(capture_id)
    if capture is None:
        raise HTTPException(status_code=404, detail="Unknown camera capture")
    path = Path(str(capture["storage_path"]))
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Camera capture file missing")
    return FileResponse(path, media_type=str(capture.get("mime_type") or "image/jpeg"))


@app.get("/api/device/camera/debug")
async def get_camera_debug(limit: int = 10) -> dict[str, Any]:
    safe_limit = max(1, min(limit, 20))
    recent_captures = db.list_timeline_captures(limit=safe_limit, descending=True)
    capture_payloads: list[dict[str, Any]] = []
    for capture in recent_captures:
        batch = db.get_capture_batch(int(capture["id"]))
        observations = db.list_observations(batch_id=int(batch["id"])) if batch else []
        observation_ids = [int(item["id"]) for item in observations]
        entries = db.list_timeline_entries_for_observation_ids(observation_ids) if observation_ids else []
        capture_payloads.append(
            {
                **capture,
                "image_url": f"/api/device/camera/captures/{capture['id']}/image",
                "batch": batch,
                "observations": observations,
                "timeline_entries": entries,
            }
        )

    tool_logs = [
        {
            "kind": "tool_call",
            "created_at": row["created_at"],
            "status": row["status"],
            "title": row["name"],
            "detail": row["result_json"],
            "payload": {
                "id": row["id"],
                "session_id": row["session_id"],
                "arguments": json.loads(row["arguments_json"]),
                "result": json.loads(row["result_json"]),
            },
        }
        for row in db.list_recent_tool_calls(limit=30)
        if row["name"] == "device_capture_photo"
    ]
    batch_logs = []
    for batch in db.list_analysis_batches()[:10]:
        observations = db.list_observations(batch_id=int(batch["id"]))
        batch_logs.append(
            {
                "kind": "analysis_batch",
                "created_at": batch.get("updated_at") or batch.get("created_at"),
                "status": batch["status"],
                "title": f"Batch #{batch['id']}",
                "detail": (
                    f"{batch['capture_count']} captures · "
                    f"observations {len(observations)} · "
                    f"{batch.get('error_message') or batch.get('skip_reason') or 'ok'}"
                ),
                "payload": {
                    "batch": batch,
                    "observations": observations,
                },
            }
        )
    run_logs = [
        {
            "kind": "timeline_run",
            "created_at": run.get("created_at"),
            "status": run["status"],
            "title": f"Timeline Run #{run['id']}",
            "detail": run.get("error_message") or f"{run['window_start_at']} -> {run['window_end_at']}",
            "payload": run,
        }
        for run in db.list_timeline_runs(limit=10)
    ]
    ai_logs = sorted(
        [*tool_logs, *batch_logs, *run_logs],
        key=lambda item: str(item.get("created_at") or ""),
        reverse=True,
    )[:20]
    return {
        "camera_status": camera_service.get_status(),
        "timeline_status": timeline_service.get_status(),
        "dashboard": db.get_dashboard_today(),
        "recent_captures": capture_payloads,
        "ai_logs": ai_logs,
    }


@app.get("/api/device/printer/status", response_model=PrinterStatusResponse)
async def get_printer_status() -> PrinterStatusResponse:
    return PrinterStatusResponse(**(await printer_bridge.get_status()))


@app.post("/api/device/printer/print-text", response_model=PrinterPrintTextResponse)
async def print_text(payload: PrinterPrintTextRequest) -> PrinterPrintTextResponse:
    result = await toolbox.device_print_text(payload.text)
    if not result.result.get("printed"):
        error_text = str(result.result.get("error") or result.result.get("detail") or "printer request failed")
        status_code = 422 if error_text == "text must not be empty" else 503
        raise HTTPException(status_code=status_code, detail=error_text)
    return PrinterPrintTextResponse(**result.result)


@app.get("/api/dashboard/today", response_model=DashboardResponse)
async def get_dashboard_today() -> DashboardResponse:
    return DashboardResponse(**db.get_dashboard_today())


@app.get("/api/timeline/today", response_model=TimelineEntriesResponse)
async def get_timeline_today() -> TimelineEntriesResponse:
    today = datetime.now(UTC).date().isoformat()
    return TimelineEntriesResponse(**db.get_timeline_entries_for_date(today))


@app.get("/api/timeline", response_model=TimelineEntriesResponse)
async def get_timeline(date: str) -> TimelineEntriesResponse:
    return TimelineEntriesResponse(**db.get_timeline_entries_for_date(date))


@app.get("/api/timeline/feed", response_model=TimelineFeedResponse)
async def get_timeline_feed(date: str | None = None) -> TimelineFeedResponse:
    date_value = date or datetime.now(UTC).date().isoformat()
    payload = db.get_timeline_entries_for_date(date_value)
    recent_captures = [
        timeline_capture_preview_from_row(row)
        for row in db.list_timeline_captures(date_value=date_value, descending=True, limit=18)
    ]
    entries: list[TimelineFeedEntry] = []
    for row in payload["entries"]:
        observations = [ObservationRecord(**item) for item in db.get_timeline_entry_observations(int(row["id"]))]
        capture_map: dict[int, dict[str, Any]] = {}
        for observation in observations:
            for capture in db.get_batch_captures(int(observation.batch_id)):
                capture_map[int(capture["id"])] = capture
        sorted_captures = sorted(capture_map.values(), key=lambda item: str(item["captured_at"]))
        entries.append(
            TimelineFeedEntry(
                entry=TimelineEntryRecord(**row),
                observations=observations,
                captures=[timeline_capture_preview_from_row(capture) for capture in sorted_captures],
            )
        )
    return TimelineFeedResponse(
        date=date_value,
        counts=payload["counts"],
        entries=entries,
        recent_captures=recent_captures,
        status=timeline_service.get_status(),
    )


@app.get("/api/timeline/status", response_model=TimelineStatusResponse)
async def get_timeline_status() -> TimelineStatusResponse:
    return TimelineStatusResponse(**timeline_service.get_status())


@app.get("/api/timeline/batches", response_model=list[AnalysisBatchRecord])
async def list_timeline_batches(date: str | None = None, status: str | None = None) -> list[AnalysisBatchRecord]:
    return [AnalysisBatchRecord(**row) for row in db.list_analysis_batches(date_value=date, status=status)]


@app.get("/api/timeline/batches/{batch_id}", response_model=AnalysisBatchDetail)
async def get_timeline_batch(batch_id: int) -> AnalysisBatchDetail:
    detail = db.get_analysis_batch_detail(batch_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Unknown analysis batch")
    return AnalysisBatchDetail(
        batch=AnalysisBatchRecord(**detail["batch"]),
        captures=[TimelineCaptureRecord(**row) for row in detail["captures"]],
        observations=[ObservationRecord(**row) for row in detail["observations"]],
    )


@app.get("/api/timeline/observations", response_model=TimelineObservationListResponse)
async def list_timeline_observations(date: str | None = None) -> TimelineObservationListResponse:
    return TimelineObservationListResponse(
        date=date,
        observations=[ObservationRecord(**row) for row in db.list_observations(date_value=date)],
    )


@app.get("/api/timeline/entries/{entry_id}", response_model=TimelineEntryDetailResponse)
async def get_timeline_entry(entry_id: int) -> TimelineEntryDetailResponse:
    entry = db.get_timeline_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Unknown timeline entry")
    return TimelineEntryDetailResponse(
        entry=TimelineEntryRecord(**entry),
        observations=[ObservationRecord(**row) for row in db.get_timeline_entry_observations(entry_id)],
    )


@app.post("/api/timeline/captures/register", response_model=TimelineCaptureRecord)
async def register_timeline_capture(payload: TimelineCaptureRegister) -> TimelineCaptureRecord:
    try:
        record = await timeline_service.register_capture(
            storage_path=payload.storage_path,
            captured_at=payload.captured_at,
            source_type=payload.source_type,
            mime_type=payload.mime_type,
            width=payload.width,
            height=payload.height,
            source_meta=payload.source_meta,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return TimelineCaptureRecord(**record)


@app.post("/api/timeline/pipeline/tick", response_model=TimelineTickResponse)
async def tick_timeline_pipeline() -> TimelineTickResponse:
    try:
        result = await timeline_service.tick()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return TimelineTickResponse(
        batches_created=result.batches_created,
        batches_processed=result.batches_processed,
        recomputes_completed=result.recomputes_completed,
    )


@app.post("/api/timeline/batches/{batch_id}/reanalyze", response_model=TimelineRecomputeResponse)
async def reanalyze_timeline_batch(batch_id: int) -> TimelineRecomputeResponse:
    try:
        run, entries = await timeline_service.reanalyze_batch(batch_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return TimelineRecomputeResponse(
        run=TimelineRunRecord(**run),
        entries=[TimelineEntryRecord(**item) for item in entries],
    )


@app.post("/api/timeline/recompute", response_model=TimelineRecomputeResponse)
async def recompute_timeline(date: str) -> TimelineRecomputeResponse:
    try:
        run, entries = await timeline_service.recompute_date(date)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return TimelineRecomputeResponse(
        run=TimelineRunRecord(**run),
        entries=[TimelineEntryRecord(**item) for item in entries],
    )


@app.get("/api/cron/jobs", response_model=list[CronJobRecord])
async def list_cron_jobs() -> list[CronJobRecord]:
    return [CronJobRecord(**row) for row in db.list_cron_jobs()]


@app.get("/api/cron/runs", response_model=list[CronRunRecord])
async def list_cron_runs(job_id: int | None = None, limit: int = 30) -> list[CronRunRecord]:
    safe_limit = max(1, min(limit, 100))
    return [CronRunRecord(**row) for row in db.list_job_runs(limit=safe_limit, job_id=job_id)]


@app.get("/api/cron/runs/{run_id}", response_model=CronRunDetail)
async def get_cron_run_detail(run_id: int) -> CronRunDetail:
    run = db.get_job_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Unknown cron run")
    assistant_messages: list[MessageRecord] = []
    session_id = run.get("session_id")
    if session_id:
        assistant_messages = [
            message_record_from_row(row)
            for row in db.list_messages(str(session_id))
            if row.get("role") == "assistant"
        ]
    return CronRunDetail(
        run=CronRunRecord(**run),
        assistant_messages=assistant_messages,
    )


@app.post("/api/cron/jobs", response_model=CronJobRecord)
async def create_cron_job(payload: CronJobCreate) -> CronJobRecord:
    try:
        next_run = next_run_from(payload.model_dump(), datetime.now(UTC))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid schedule_expr: {exc}") from exc
    job = db.create_cron_job(payload, next_run)
    await broker.publish("cron.updated", {"job": job})
    return CronJobRecord(**job)


@app.put("/api/cron/jobs/{job_id}", response_model=CronJobRecord)
async def update_cron_job(job_id: int, payload: CronJobUpdate) -> CronJobRecord:
    existing = db.get_cron_job(job_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Unknown cron job")
    merged = {
        **existing,
        **payload.model_dump(exclude_unset=True),
    }
    try:
        next_run = next_run_from(merged, datetime.now(UTC)) if merged.get("enabled", True) else None
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid schedule_expr: {exc}") from exc
    job = db.update_cron_job(job_id, payload, next_run)
    if job is None:
        raise HTTPException(status_code=404, detail="Unknown cron job")
    await broker.publish("cron.updated", {"job": job})
    return CronJobRecord(**job)


@app.delete("/api/cron/jobs/{job_id}")
async def delete_cron_job(job_id: int) -> dict[str, bool]:
    deleted = db.delete_cron_job(job_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Unknown cron job")
    await broker.publish("cron.deleted", {"job_id": job_id})
    return {"deleted": True}


@app.post("/api/cron/jobs/{job_id}/trigger")
async def trigger_cron_job(job_id: int) -> dict[str, Any]:
    if scheduler is None:
        raise HTTPException(status_code=500, detail="Scheduler unavailable")
    try:
        run = await scheduler.trigger_job(job_id, "manual")
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await broker.publish("cron.run", {"run": run})
    return run


@app.get("/api/tool-calls")
async def list_tool_calls() -> list[dict[str, Any]]:
    records = []
    for row in db.list_recent_tool_calls():
        records.append(
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "message_id": row["message_id"],
                "name": row["name"],
                "arguments": json.loads(row["arguments_json"]),
                "status": row["status"],
                "result": json.loads(row["result_json"]),
                "created_at": row["created_at"],
                "finished_at": row["finished_at"],
            }
        )
    return records


@app.get("/api/print-logs", response_model=list[PrintLogRecord])
async def list_print_logs() -> list[PrintLogRecord]:
    return [PrintLogRecord(**row) for row in db.list_print_logs()]


@app.websocket("/ws/events")
async def websocket_events(websocket: WebSocket) -> None:
    await websocket.accept()
    queue = await broker.subscribe()
    try:
        while True:
            event = await queue.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        await broker.unsubscribe(queue)


app.mount(
    "/console",
    StaticFiles(directory=settings.console_static_dir, html=True, check_dir=False),
    name="console",
)
app.mount(
    "/",
    StaticFiles(directory=settings.static_dir, html=True, check_dir=False),
    name="pwa",
)
