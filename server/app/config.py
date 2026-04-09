from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel


DEFAULT_HERMES_MODEL = "Pro/moonshotai/Kimi-K2.5"
DEFAULT_HERMES_PROVIDER = "custom"
DEFAULT_HERMES_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_HERMES_API_KEY = "sk-mfavawxiayxfnvfbylwdbqlqexvxuveuvftznjvcmskilqhc"
DEFAULT_HERMES_API_MODE = "chat_completions"
DEFAULT_TIMELINE_OBSERVATION_MODEL = "Qwen/Qwen3.5-122B-A10B"
DEFAULT_ASR_API_KEY = "sk-13bc5923714f465c9bc1f56d312b038b"
DEFAULT_TTS_API_KEY = "sk-api-CNhIB_V9OBxk17C74lEBHdVRrN8XpL6R__uapB8XGL7uoZFtWFbZZBgzeh9NDjVt4Qyz9LjEZHrA4jIzFqEJhfrFMWxko2KqriEdtNscDqGp-dIw4-yAE3s"
_camera_frame_width = os.getenv("JILIGULU_CAMERA_FRAME_WIDTH", "").strip()
_camera_frame_height = os.getenv("JILIGULU_CAMERA_FRAME_HEIGHT", "").strip()
_printer_mode = os.getenv("JILIGULU_PRINTER_MODE", "serial").strip()


class Settings(BaseModel):
    project_name: str = "叽里咕噜"
    repo_root: Path = Path(__file__).resolve().parents[2]
    data_dir: Path = Path(__file__).resolve().parents[1] / "data"
    db_path: Path = Path(__file__).resolve().parents[1] / "data" / "app.db"
    static_dir: Path = Path(__file__).resolve().parent / "static"
    console_static_dir: Path = Path(__file__).resolve().parent / "console-static"
    scheduler_poll_seconds: int = 5
    shell_timeout_seconds: int = 20
    printer_mode: str = _printer_mode or "serial"
    printer_port: str = os.getenv("JILIGULU_PRINTER_PORT", "/dev/ttyUSB0").strip()
    printer_baud: int = int(os.getenv("JILIGULU_PRINTER_BAUD", "115200"))
    printer_width: int = int(os.getenv("JILIGULU_PRINTER_WIDTH", "576"))
    printer_feed_lines: int = int(os.getenv("JILIGULU_PRINTER_FEED_LINES", "3"))
    printer_font_size: int = int(os.getenv("JILIGULU_PRINTER_FONT_SIZE", "24"))
    camera_enabled: bool = os.getenv("JILIGULU_CAMERA_ENABLED", "1").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    camera_device_index: int = int(os.getenv("JILIGULU_CAMERA_DEVICE_INDEX", "0"))
    camera_interval_seconds: int = int(os.getenv("JILIGULU_CAMERA_INTERVAL_SECONDS", "5"))
    camera_jpeg_quality: int = int(os.getenv("JILIGULU_CAMERA_JPEG_QUALITY", "85"))
    camera_warmup_frames: int = int(os.getenv("JILIGULU_CAMERA_WARMUP_FRAMES", "2"))
    camera_frame_width: int | None = int(_camera_frame_width) if _camera_frame_width else None
    camera_frame_height: int | None = int(_camera_frame_height) if _camera_frame_height else None
    hermes_model: str = os.getenv("JILIGULU_HERMES_MODEL", DEFAULT_HERMES_MODEL).strip()
    hermes_provider: str = os.getenv("JILIGULU_HERMES_PROVIDER", DEFAULT_HERMES_PROVIDER).strip()
    hermes_base_url: str = os.getenv("JILIGULU_HERMES_BASE_URL", DEFAULT_HERMES_BASE_URL).strip()
    hermes_api_key: str = os.getenv("JILIGULU_HERMES_API_KEY", DEFAULT_HERMES_API_KEY).strip()
    hermes_api_mode: str = os.getenv("JILIGULU_HERMES_API_MODE", DEFAULT_HERMES_API_MODE).strip()
    timeline_provider: str = os.getenv("JILIGULU_TIMELINE_PROVIDER", "").strip() or DEFAULT_HERMES_PROVIDER
    timeline_base_url: str = os.getenv("JILIGULU_TIMELINE_BASE_URL", "").strip() or DEFAULT_HERMES_BASE_URL
    timeline_api_key: str = os.getenv("JILIGULU_TIMELINE_API_KEY", "").strip() or DEFAULT_HERMES_API_KEY
    timeline_api_mode: str = os.getenv("JILIGULU_TIMELINE_API_MODE", "").strip() or DEFAULT_HERMES_API_MODE
    timeline_observation_model: str = os.getenv(
        "JILIGULU_TIMELINE_OBSERVATION_MODEL",
        DEFAULT_TIMELINE_OBSERVATION_MODEL,
    ).strip()
    timeline_text_model: str = os.getenv("JILIGULU_TIMELINE_TEXT_MODEL", "").strip() or DEFAULT_HERMES_MODEL
    timeline_batch_target_minutes: int = int(os.getenv("JILIGULU_TIMELINE_BATCH_TARGET_MINUTES", "15"))
    timeline_batch_max_gap_minutes: int = int(os.getenv("JILIGULU_TIMELINE_BATCH_MAX_GAP_MINUTES", "2"))
    timeline_batch_min_minutes: int = int(os.getenv("JILIGULU_TIMELINE_BATCH_MIN_MINUTES", "5"))
    timeline_batch_capture_count: int = int(os.getenv("JILIGULU_TIMELINE_BATCH_CAPTURE_COUNT", "3"))
    timeline_batch_settle_seconds: int = int(os.getenv("JILIGULU_TIMELINE_BATCH_SETTLE_SECONDS", "8"))
    timeline_batch_max_gap_seconds: int = int(os.getenv("JILIGULU_TIMELINE_BATCH_MAX_GAP_SECONDS", "20"))
    timeline_lookback_minutes: int = int(os.getenv("JILIGULU_TIMELINE_LOOKBACK_MINUTES", "20"))
    timeline_max_images_per_batch: int = int(os.getenv("JILIGULU_TIMELINE_MAX_IMAGES_PER_BATCH", "8"))
    timeline_poll_seconds: int = int(os.getenv("JILIGULU_TIMELINE_POLL_SECONDS", "5"))
    timeline_request_timeout_seconds: int = int(os.getenv("JILIGULU_TIMELINE_REQUEST_TIMEOUT_SECONDS", "300"))
    hermes_force_dev: bool = os.getenv("JILIGULU_HERMES_FORCE_DEV", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


settings = Settings()
