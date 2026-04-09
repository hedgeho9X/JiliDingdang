from __future__ import annotations

import asyncio
import json
import shlex
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .db import Database
from .printer import PrinterBridge

try:
    from .camera import CameraService
except ImportError:  # pragma: no cover - import cycle safety for type checkers/runtime startup
    CameraService = Any  # type: ignore[assignment]


@dataclass
class ToolExecution:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    status: str = "completed"
    created_at: str | None = None
    finished_at: str | None = None


class DeviceToolbox:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        camera_service: CameraService | None = None,
        printer_bridge: PrinterBridge | None = None,
        scheduler_running_provider=None,
        timeline_status_provider=None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.camera_service = camera_service
        self.printer_bridge = printer_bridge
        self._scheduler_running_provider = scheduler_running_provider or (lambda: False)
        self._timeline_status_provider = timeline_status_provider or (lambda: None)

    def shell_exec(self, command: str) -> ToolExecution:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        try:
            completed = subprocess.run(
                ["zsh", "-lc", command],
                cwd=self.settings.repo_root,
                capture_output=True,
                text=True,
                timeout=self.settings.shell_timeout_seconds,
            )
            result = {
                "command": command,
                "returncode": completed.returncode,
                "stdout": completed.stdout[-4000:],
                "stderr": completed.stderr[-2000:],
            }
            status = "completed" if completed.returncode == 0 else "failed"
        except subprocess.TimeoutExpired:
            result = {
                "command": command,
                "returncode": -1,
                "stdout": "",
                "stderr": f"Command timed out after {self.settings.shell_timeout_seconds}s",
            }
            status = "failed"

        finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        return ToolExecution(
            name="shell_exec",
            arguments={"command": command},
            result=result,
            status=status,
            created_at=started,
            finished_at=finished,
        )

    def get_device_snapshot(
        self,
        *,
        scheduler_running: bool,
        timeline_status: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        timeline_payload = timeline_status or {}
        camera_payload = self.camera_service.get_status() if self.camera_service else None
        if camera_payload is None:
            camera = {
                "wired": False,
                "status": "not_wired",
                "detail": "Camera capture endpoint is not wired to hardware yet.",
            }
        else:
            if camera_payload.get("ready"):
                camera_status = "ready"
                camera_detail = "Camera device is ready."
            elif camera_payload.get("last_error"):
                camera_status = "error"
                camera_detail = str(camera_payload["last_error"])
            elif not camera_payload.get("opencv_installed"):
                camera_status = "opencv_missing"
                camera_detail = "opencv-python is not installed."
            elif not camera_payload.get("ready"):
                camera_status = "device_missing"
                camera_detail = f"Camera device not found: {camera_payload['device_path']}"
            else:
                camera_status = "not_ready"
                camera_detail = f"Cannot open /dev/video{camera_payload['device_index']}"
            camera = {
                "wired": True,
                "status": camera_status,
                "detail": camera_detail,
                **camera_payload,
            }
        printer = self.get_printer_snapshot()
        return {
            "printer": printer,
            "camera": camera,
            "timeline": {
                "status": "running" if timeline_payload.get("running") else "idle",
                "configured": bool(timeline_payload.get("configured")),
                "last_capture_at": timeline_payload.get("last_capture_at"),
                "last_analysis_at": timeline_payload.get("last_analysis_at"),
                "last_recompute_at": timeline_payload.get("last_recompute_at"),
                "counts": timeline_payload.get("counts", {}),
            },
            "scheduler": {
                "running": scheduler_running,
                "job_count": self.db.count_table("cron_jobs"),
            },
            "database": {
                "path": str(self.db.path),
                "sessions": self.db.count_table("sessions"),
                "messages": self.db.count_table("messages"),
                "tool_calls": self.db.count_table("tool_calls"),
            },
        }

    def device_get_status(self) -> ToolExecution:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        result = self.get_device_snapshot(
            scheduler_running=bool(self._scheduler_running_provider()),
            timeline_status=self._timeline_status_provider(),
        )
        finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        return ToolExecution(
            name="device_get_status",
            arguments={},
            result=result,
            created_at=started,
            finished_at=finished,
        )

    async def device_print_text(self, text: str) -> ToolExecution:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        normalized = text.strip()
        if self.printer_bridge is None:
            result = {
                "printed": False,
                "backend": "unconfigured",
                "detail": "printer service unavailable",
                "error": "printer service unavailable",
            }
            status = "failed"
            finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        elif not normalized:
            result = {
                "printed": False,
                "backend": self.printer_bridge.backend_name,
                "detail": "print request rejected",
                "error": "text must not be empty",
            }
            status = "failed"
            finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        else:
            print_result = await self.printer_bridge.print_text(normalized)
            result = {
                "printed": print_result.success,
                "backend": print_result.backend,
                "detail": print_result.detail,
                "error": print_result.error,
            }
            status = "completed" if print_result.success else "failed"
            finished = print_result.timestamp
        log = self.db.create_print_log(
            content=normalized or text,
            backend=str(result["backend"]),
            status=status,
            detail=str(result.get("detail") or ""),
            error_message=str(result["error"]) if result.get("error") else None,
            created_at=started,
            finished_at=finished,
        )
        result["print_log"] = log
        return ToolExecution(
            name="device_print_text",
            arguments={"text": text},
            result=result,
            status=status,
            created_at=started,
            finished_at=finished,
        )

    def device_print_text_sync(self, text: str) -> ToolExecution:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        normalized = text.strip()
        if self.printer_bridge is None:
            result = {
                "printed": False,
                "backend": "unconfigured",
                "detail": "printer service unavailable",
                "error": "printer service unavailable",
            }
            status = "failed"
            finished = started
        elif not normalized:
            result = {
                "printed": False,
                "backend": self.printer_bridge.backend_name,
                "detail": "print request rejected",
                "error": "text must not be empty",
            }
            status = "failed"
            finished = started
        else:
            print_result = self.printer_bridge.print_text_sync(normalized)
            result = {
                "printed": print_result.success,
                "backend": print_result.backend,
                "detail": print_result.detail,
                "error": print_result.error,
            }
            status = "completed" if print_result.success else "failed"
            finished = print_result.timestamp
        log = self.db.create_print_log(
            content=normalized or text,
            backend=str(result["backend"]),
            status=status,
            detail=str(result.get("detail") or ""),
            error_message=str(result["error"]) if result.get("error") else None,
            created_at=started,
            finished_at=finished,
        )
        result["print_log"] = log
        return ToolExecution(
            name="device_print_text",
            arguments={"text": text},
            result=result,
            status=status,
            created_at=started,
            finished_at=finished,
        )

    def device_get_timeline(self) -> ToolExecution:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        today = datetime.now(UTC).date().isoformat()
        timeline = self.db.get_timeline_entries_for_date(today)
        finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        return ToolExecution(
            name="device_get_timeline",
            arguments={},
            result=timeline,
            created_at=started,
            finished_at=finished,
        )

    async def device_capture_photo(
        self,
        *,
        reason: str | None = None,
        source: str = "agent",
    ) -> ToolExecution:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        if self.camera_service is None:
            result = {
                "captured": False,
                "reason": "camera service unavailable",
            }
            status = "failed"
        else:
            result = await self.camera_service.capture(reason=reason, source=source)
            status = "completed" if result.get("captured") else "failed"
        finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        return ToolExecution(
            name="device_capture_photo",
            arguments={"reason": reason, "source": source},
            result=result,
            status=status,
            created_at=started,
            finished_at=finished,
        )

    def device_capture_photo_sync(
        self,
        *,
        reason: str | None = None,
        source: str = "agent",
    ) -> ToolExecution:
        return asyncio.run(self.device_capture_photo(reason=reason, source=source))

    @staticmethod
    def command_from_message(message: str) -> str | None:
        stripped = message.strip()
        if stripped.startswith("!"):
            return stripped[1:].strip()
        if "shell:" in stripped.lower():
            _, _, tail = stripped.partition(":")
            return tail.strip()
        if "```sh" in stripped or "```bash" in stripped or "```zsh" in stripped:
            chunks = stripped.split("```")
            for chunk in chunks:
                if chunk.startswith(("sh", "bash", "zsh")):
                    return "\n".join(chunk.splitlines()[1:]).strip()
        return None

    @staticmethod
    def print_text_from_message(message: str) -> str | None:
        lowered = message.lower()
        if "print " in lowered:
            index = lowered.index("print ")
            return message[index + 6 :].strip().strip('"')
        if "打印" in message:
            _, _, tail = message.partition("打印")
            return tail.strip(" ：:")
        return None

    @staticmethod
    def extract_interval_minutes(message: str) -> tuple[int, str] | None:
        tokens = message.lower().replace("-", " ").split()
        for idx, token in enumerate(tokens):
            if token.isdigit():
                if idx + 1 < len(tokens) and tokens[idx + 1].startswith("minute"):
                    reminder = " ".join(tokens[idx + 2 :]).strip() or "check in"
                    return int(token), reminder
        if "每" in message and "分钟" in message:
            digits = "".join(ch for ch in message if ch.isdigit())
            if digits:
                _, _, tail = message.partition("分钟")
                return int(digits), tail.strip(" ，,:：") or "提醒一下"
        return None

    @staticmethod
    def short_json(data: dict[str, Any]) -> str:
        return json.dumps(data, ensure_ascii=False, indent=2)

    def get_printer_snapshot(self) -> dict[str, Any]:
        if self.printer_bridge is None:
            return {
                "wired": False,
                "status": "unconfigured",
                "detail": "Printer bridge is unavailable.",
                "backend": "unconfigured",
                "ready": False,
                "print_log_count": self.db.count_table("print_logs"),
            }
        payload = self.printer_bridge.get_status_sync()
        printer_status = "ready" if payload.get("ready") else "error" if payload.get("issues") else "not_ready"
        return {
            "wired": self.printer_bridge.backend_name != "mock",
            "status": printer_status,
            "print_log_count": self.db.count_table("print_logs"),
            **payload,
        }

    @staticmethod
    def shell_summary(tool: ToolExecution) -> str:
        command = tool.arguments["command"]
        result = tool.result
        stdout = (result.get("stdout") or "").strip()
        stderr = (result.get("stderr") or "").strip()
        lines = [f"执行了 shell 命令 `{command}`。"]
        if stdout:
            lines.append(f"stdout 摘要:\n{stdout[:600]}")
        if stderr:
            lines.append(f"stderr 摘要:\n{stderr[:300]}")
        if not stdout and not stderr:
            lines.append("命令执行完成，没有输出。")
        return "\n\n".join(lines)
