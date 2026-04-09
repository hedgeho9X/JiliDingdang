"""CameraService — 本地 USB 摄像头采集，喂给 Timeline Pipeline."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .timeline import TimelinePipelineService

logger = logging.getLogger(__name__)


class CameraService:
    """定时从 USB 摄像头采集 JPEG，存盘并注册到 timeline pipeline."""

    def __init__(
        self,
        data_dir: Path,
        timeline: TimelinePipelineService | None = None,
        *,
        enabled: bool = True,
        device_index: int = 0,
        interval_seconds: int = 10,
        jpeg_quality: int = 85,
        frame_width: int | None = None,
        frame_height: int | None = None,
        warmup_frames: int = 2,
    ) -> None:
        self.data_dir = data_dir
        self.captures_dir = data_dir / "captures"
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        self.timeline = timeline
        self.enabled = enabled
        self.device_index = device_index
        self.interval_seconds = interval_seconds
        self.jpeg_quality = jpeg_quality
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.warmup_frames = warmup_frames
        self._task: asyncio.Task | None = None
        self._cap = None  # cv2.VideoCapture, lazy init
        self._running = False
        self._capture_lock = asyncio.Lock()
        self._last_error: str | None = None
        self._last_capture: dict | None = None

    # -- lifecycle --

    async def start(self) -> None:
        if self._running:
            return
        if not self.enabled:
            logger.info("CameraService disabled; scheduler loop will not start")
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("CameraService started (device=%s, interval=%ss)", self.device_index, self.interval_seconds)

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._close_camera()
        logger.info("CameraService stopped")

    # -- 核心循环 --

    async def _loop(self) -> None:
        while self._running:
            try:
                result = await self.capture(source="camera_service")
                if result and result.get("captured"):
                    logger.debug("Captured %s", result.get("filename"))
            except Exception:
                logger.exception("CameraService capture error")
            await asyncio.sleep(self.interval_seconds)

    # -- 单次拍照 --

    async def capture(
        self,
        *,
        reason: str | None = None,
        source: str = "manual",
        register_timeline: bool = True,
    ) -> dict:
        """拍一张照片，存盘，注册到 timeline. 返回 capture 信息."""
        async with self._capture_lock:
            loop = asyncio.get_running_loop()
            capture = await loop.run_in_executor(None, self._capture_sync, reason, source)
            if not capture.get("captured"):
                self._last_error = str(capture.get("reason") or "unknown camera error")
                return capture

            if register_timeline and self.timeline:
                try:
                    timeline_capture = await self.timeline.register_capture(
                        storage_path=str(capture["storage_path"]),
                        captured_at=str(capture["captured_at"]),
                        source_type=str(capture["source_type"]),
                        mime_type=str(capture["mime_type"]),
                        width=int(capture["width"]) if capture.get("width") is not None else None,
                        height=int(capture["height"]) if capture.get("height") is not None else None,
                        source_meta=dict(capture.get("source_meta") or {}),
                    )
                except Exception as exc:
                    self._last_error = f"timeline registration failed: {exc}"
                    logger.exception("CameraService timeline registration failed")
                    return {
                        **capture,
                        "captured": False,
                        "reason": self._last_error,
                    }
                capture["timeline_capture"] = timeline_capture
                capture["capture_id"] = timeline_capture["id"]

            self._last_error = None
            self._last_capture = deepcopy(capture)
            return capture

    def _capture_sync(self, reason: str | None, source: str) -> dict:
        device_path = self._device_path()
        if not device_path.exists():
            return {"captured": False, "reason": f"camera device not found: {device_path}"}

        try:
            import cv2
        except ImportError:
            return {"captured": False, "reason": "opencv-python not installed"}

        cap = self._ensure_camera_open(cv2)
        if cap is None:
            return {"captured": False, "reason": f"cannot open /dev/video{self.device_index}"}

        ret, frame = cap.read()
        if not ret or frame is None:
            self._close_camera()
            cap = self._ensure_camera_open(cv2)
            if cap is None:
                return {"captured": False, "reason": f"cannot reopen /dev/video{self.device_index}"}
            ret, frame = cap.read()
        if not ret or frame is None:
            return {"captured": False, "reason": "failed to read frame"}

        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality])
        if not ok:
            return {"captured": False, "reason": "JPEG encode failed"}

        jpeg_bytes = buf.tobytes()
        sha256 = hashlib.sha256(jpeg_bytes).hexdigest()
        ts = datetime.now(UTC)
        filename = f"{ts.strftime('%Y%m%d_%H%M%S')}_{sha256[:16]}.jpg"
        filepath = self.captures_dir / filename
        filepath.write_bytes(jpeg_bytes)
        height, width = frame.shape[:2]
        source_type = "agent_capture" if source == "agent" else "camera_service"
        source_meta = {
            "source": source,
            "device_index": self.device_index,
        }
        if reason:
            source_meta["reason"] = reason

        return {
            "captured": True,
            "filename": filename,
            "storage_path": str(filepath),
            "size_bytes": len(jpeg_bytes),
            "mime_type": "image/jpeg",
            "sha256": sha256,
            "captured_at": ts.replace(microsecond=0).isoformat(),
            "width": width,
            "height": height,
            "source_type": source_type,
            "source_meta": source_meta,
            "capture_id": None,
            "timeline_capture": None,
        }

    def _ensure_camera_open(self, cv2):
        if self._cap is not None and self._cap.isOpened():
            return self._cap
        self._close_camera()
        if not self._device_path().exists():
            return None
        cap = cv2.VideoCapture(self.device_index)
        if not cap.isOpened():
            cap.release()
            return None
        if self.frame_width:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.frame_width)
        if self.frame_height:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.frame_height)
        for _ in range(max(self.warmup_frames, 0)):
            cap.read()
        self._cap = cap
        return self._cap

    def _close_camera(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    # -- 状态 --

    def get_status(self) -> dict:
        probe = self._probe_device()
        return {
            "enabled": self.enabled,
            "running": self._running,
            "device_index": self.device_index,
            "device_path": str(self._device_path()),
            "interval_seconds": self.interval_seconds,
            "ready": probe["ready"],
            "opencv_installed": probe["opencv_installed"],
            "camera_open": probe["camera_open"],
            "frame_width": self.frame_width,
            "frame_height": self.frame_height,
            "jpeg_quality": self.jpeg_quality,
            "captures_dir": str(self.captures_dir),
            "last_error": self._last_error,
            "last_capture": deepcopy(self._last_capture),
        }

    def _probe_device(self) -> dict:
        try:
            import cv2
        except ImportError:
            return {
                "opencv_installed": False,
                "camera_open": False,
                "ready": False,
            }

        if not self._device_path().exists():
            return {
                "opencv_installed": True,
                "camera_open": False,
                "ready": False,
            }

        if self._cap is not None and self._cap.isOpened():
            return {
                "opencv_installed": True,
                "camera_open": True,
                "ready": True,
            }

        probe = cv2.VideoCapture(self.device_index)
        ready = probe.isOpened()
        probe.release()
        return {
            "opencv_installed": True,
            "camera_open": False,
            "ready": ready,
        }

    def _device_path(self) -> Path:
        return Path(f"/dev/video{self.device_index}")
