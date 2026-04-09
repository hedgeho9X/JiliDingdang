from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: str | None = None


class ToolTrace(BaseModel):
    id: int | None = None
    name: str
    arguments: dict[str, Any]
    status: Literal["completed", "failed"] = "completed"
    result: dict[str, Any]
    created_at: str | None = None
    finished_at: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    user_message_id: int
    assistant_message_id: int
    assistant_message: str
    tool_calls: list[ToolTrace]


class SessionSummary(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int
    last_message: str | None = None


class MessageRecord(BaseModel):
    id: int
    session_id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: str
    tool_calls: list[ToolTrace] = Field(default_factory=list)


class SessionMessagesResponse(BaseModel):
    session: SessionSummary
    messages: list[MessageRecord]


class CronJobCreate(BaseModel):
    name: str = Field(min_length=1)
    schedule_type: Literal["once", "interval", "cron"]
    schedule_expr: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    enabled: bool = True


class CronJobUpdate(BaseModel):
    name: str | None = None
    schedule_type: Literal["once", "interval", "cron"] | None = None
    schedule_expr: str | None = None
    prompt: str | None = None
    enabled: bool | None = None


class CronJobRecord(BaseModel):
    id: int
    name: str
    schedule_type: Literal["once", "interval", "cron"]
    schedule_expr: str
    prompt: str
    enabled: bool
    next_run_at: str | None = None
    last_run_at: str | None = None
    created_at: str
    updated_at: str


class CronRunRecord(BaseModel):
    id: int
    job_id: int
    job_name: str
    trigger_source: str
    status: str
    output: str
    created_at: str
    session_id: str | None = None
    user_message_id: int | None = None
    assistant_message_id: int | None = None


class CronRunDetail(BaseModel):
    run: CronRunRecord
    assistant_messages: list[MessageRecord] = Field(default_factory=list)


class StatusResponse(BaseModel):
    runtime: dict[str, Any]
    scheduler: dict[str, Any]
    storage: dict[str, Any]
    devices: dict[str, Any]


class DashboardItem(BaseModel):
    type: str
    title: str
    summary: str
    created_at: str


class DashboardResponse(BaseModel):
    today: str
    counts: dict[str, int]
    recent_activity: list[DashboardItem]
    timeline: list[DashboardItem]


class PrinterPrintTextRequest(BaseModel):
    text: str = Field(min_length=1)


class PrintLogRecord(BaseModel):
    id: int
    content: str
    backend: str
    status: str
    detail: str | None = None
    error_message: str | None = None
    created_at: str
    finished_at: str


class PrinterPrintTextResponse(BaseModel):
    printed: bool
    backend: str
    detail: str | None = None
    error: str | None = None
    print_log: PrintLogRecord


class PrinterStatusResponse(BaseModel):
    backend: str
    ready: bool
    port: str | None = None
    baud: int | None = None
    width: int | None = None
    feed_lines: int | None = None
    font_size: int | None = None
    dependencies_ready: bool
    issues: list[str] = Field(default_factory=list)
    last_error: str | None = None
    detail: str
    status_raw: dict[str, Any] | None = None
    status_decoded: dict[str, Any] | None = None


class TimelineCaptureRegister(BaseModel):
    storage_path: str = Field(min_length=1)
    captured_at: str
    source_type: str = Field(default="manual")
    mime_type: str = Field(default="image/jpeg")
    width: int | None = None
    height: int | None = None
    source_meta: dict[str, Any] = Field(default_factory=dict)


class TimelineCaptureRecord(BaseModel):
    id: int
    source_type: str
    storage_path: str
    mime_type: str
    captured_at: str
    width: int | None = None
    height: int | None = None
    sha256: str
    source_meta: dict[str, Any] = Field(default_factory=dict)
    status: Literal["captured", "failed"] = "captured"
    error_message: str | None = None
    created_at: str


class CameraCaptureRequest(BaseModel):
    reason: str | None = None
    source: str = "manual"
    register_timeline: bool = True


class CameraCaptureResponse(BaseModel):
    captured: bool
    capture_id: int | None = None
    filename: str | None = None
    storage_path: str | None = None
    mime_type: str | None = None
    captured_at: str | None = None
    width: int | None = None
    height: int | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    source_type: str | None = None
    source_meta: dict[str, Any] = Field(default_factory=dict)
    timeline_capture: dict[str, Any] | None = None
    reason: str | None = None


class CameraStatusResponse(BaseModel):
    enabled: bool
    running: bool
    ready: bool
    opencv_installed: bool
    camera_open: bool
    device_index: int
    device_path: str
    interval_seconds: int
    frame_width: int | None = None
    frame_height: int | None = None
    jpeg_quality: int
    captures_dir: str
    last_error: str | None = None
    last_capture: dict[str, Any] | None = None


class ObservationRecord(BaseModel):
    id: int
    batch_id: int
    start_at: str
    end_at: str
    summary: str
    detail: str
    confidence: float | None = None
    raw_json: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class TimelineEntryRecord(BaseModel):
    id: int
    start_at: str
    end_at: str
    title: str
    summary: str
    category: str
    confidence: float | None = None
    source_window_start_at: str
    source_window_end_at: str
    is_deleted: bool = False
    superseded_by_run_id: int | None = None
    created_at: str


class TimelineRunRecord(BaseModel):
    id: int
    trigger_batch_id: int
    window_start_at: str
    window_end_at: str
    status: Literal["processing", "completed", "failed"]
    error_message: str | None = None
    created_at: str
    finished_at: str | None = None


class AnalysisBatchRecord(BaseModel):
    id: int
    start_at: str
    end_at: str
    capture_count: int
    status: Literal["pending", "processing", "completed", "skipped_short", "failed"]
    skip_reason: str | None = None
    error_message: str | None = None
    observation_run_started_at: str | None = None
    observation_run_finished_at: str | None = None
    created_at: str
    updated_at: str


class AnalysisBatchDetail(BaseModel):
    batch: AnalysisBatchRecord
    captures: list[TimelineCaptureRecord]
    observations: list[ObservationRecord]


class TimelineEntriesResponse(BaseModel):
    date: str
    counts: dict[str, int]
    entries: list[TimelineEntryRecord]


class TimelineBatchListResponse(BaseModel):
    date: str | None = None
    batches: list[AnalysisBatchRecord]


class TimelineObservationListResponse(BaseModel):
    date: str | None = None
    observations: list[ObservationRecord]


class TimelineEntryDetailResponse(BaseModel):
    entry: TimelineEntryRecord
    observations: list[ObservationRecord]


class TimelineCapturePreview(BaseModel):
    id: int
    captured_at: str
    image_url: str
    source_type: str
    width: int | None = None
    height: int | None = None
    source_meta: dict[str, Any] = Field(default_factory=dict)


class TimelineFeedEntry(BaseModel):
    entry: TimelineEntryRecord
    observations: list[ObservationRecord] = Field(default_factory=list)
    captures: list[TimelineCapturePreview] = Field(default_factory=list)


class TimelineFeedResponse(BaseModel):
    date: str
    counts: dict[str, int]
    entries: list[TimelineFeedEntry] = Field(default_factory=list)
    recent_captures: list[TimelineCapturePreview] = Field(default_factory=list)
    status: dict[str, Any] = Field(default_factory=dict)


class TimelineStatusResponse(BaseModel):
    running: bool
    configured: bool
    provider: str | None = None
    observation_model: str | None = None
    text_model: str | None = None
    last_capture_at: str | None = None
    last_batch_at: str | None = None
    last_analysis_at: str | None = None
    last_recompute_at: str | None = None
    last_error: str | None = None
    counts: dict[str, int]


class TimelineTickResponse(BaseModel):
    batches_created: int
    batches_processed: int
    recomputes_completed: int


class TimelineRecomputeResponse(BaseModel):
    run: TimelineRunRecord
    entries: list[TimelineEntryRecord]
