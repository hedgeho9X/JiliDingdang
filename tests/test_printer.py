from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app import main
from server.app.db import Database
from server.app.printer import PrintResult, PrinterBridge, build_text_payload
from server.app.schemas import PrinterPrintTextRequest


class FakePrinter(PrinterBridge):
    def __init__(self, *, succeed: bool = True) -> None:
        self.succeed = succeed

    @property
    def backend_name(self) -> str:
        return "fake"

    async def print_text(self, text: str, *, font_size: int = 1) -> PrintResult:
        return self.print_text_sync(text, font_size=font_size)

    def print_text_sync(self, text: str, *, font_size: int = 1) -> PrintResult:
        del font_size
        if self.succeed:
            return PrintResult(success=True, backend=self.backend_name, detail=f"printed: {text}")
        return PrintResult(
            success=False,
            backend=self.backend_name,
            detail="printer rejected payload",
            error="printer rejected payload",
        )

    async def print_image_base64(self, b64_data: str) -> PrintResult:
        del b64_data
        return PrintResult(success=False, backend=self.backend_name, detail="not implemented", error="not implemented")

    async def get_status(self) -> dict[str, object]:
        return self.get_status_sync()

    def get_status_sync(self) -> dict[str, object]:
        return {
            "backend": self.backend_name,
            "ready": self.succeed,
            "port": "/dev/fake",
            "baud": 115200,
            "width": 576,
            "feed_lines": 3,
            "font_size": 24,
            "dependencies_ready": True,
            "issues": [] if self.succeed else ["fake_failure"],
            "last_error": None if self.succeed else "fake failure",
            "detail": "fake ready" if self.succeed else "fake failure",
        }


def patch_runtime_state(monkeypatch: pytest.MonkeyPatch, tmp_path, *, succeed: bool = True) -> FakePrinter:
    test_db = Database(tmp_path / "test.db")
    test_db.initialize()
    fake_printer = FakePrinter(succeed=succeed)
    monkeypatch.setattr(main, "db", test_db)
    monkeypatch.setattr(main, "printer_bridge", fake_printer)
    monkeypatch.setattr(main.toolbox, "db", test_db)
    monkeypatch.setattr(main.toolbox, "printer_bridge", fake_printer)
    return fake_printer


def test_build_text_payload_wraps_with_init_and_feed() -> None:
    payload = build_text_payload("hello world", size=24, max_width=576, feed_lines=3)
    assert payload.startswith(b"\x1b@")
    assert payload.endswith(b"\n\n\n")
    assert len(payload) > 10


def test_print_text_endpoint_returns_structured_log(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    patch_runtime_state(monkeypatch, tmp_path, succeed=True)
    response = asyncio.run(main.print_text(PrinterPrintTextRequest(text="hello printer")))
    assert response.printed is True
    assert response.backend == "fake"
    assert response.print_log.backend == "fake"
    assert response.print_log.status == "completed"
    assert response.print_log.error_message is None
    rows = main.db.list_print_logs()
    assert len(rows) == 1
    assert rows[0]["status"] == "completed"


def test_print_text_endpoint_rejects_blank_text(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    patch_runtime_state(monkeypatch, tmp_path, succeed=True)
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(main.print_text(PrinterPrintTextRequest(text="   ")))
    assert exc_info.value.status_code == 422
    assert "text must not be empty" in str(exc_info.value.detail)
    rows = main.db.list_print_logs()
    assert len(rows) == 1
    assert rows[0]["status"] == "failed"


def test_printer_status_endpoint_uses_printer_bridge(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    fake_printer = patch_runtime_state(monkeypatch, tmp_path, succeed=False)
    status = asyncio.run(main.get_printer_status())
    assert status.backend == fake_printer.backend_name
    assert status.ready is False
    assert status.issues == ["fake_failure"]
