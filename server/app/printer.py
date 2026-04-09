"""PrinterBridge — 本地 MY-638 热敏打印机驱动与状态抽象."""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_PRINTER_PORT = "/dev/ttyUSB0"
DEFAULT_PRINTER_BAUD = 115200
DEFAULT_PRINTER_WIDTH = 576
DEFAULT_PRINTER_FEED_LINES = 3
DEFAULT_PRINTER_FONT_SIZE = 24
DEFAULT_CHUNK_SIZE = 128
DEFAULT_CHUNK_DELAY_S = 0.006

try:
    import serial  # type: ignore
except ImportError:  # pragma: no cover
    serial = None

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = ImageDraw = ImageFont = None


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def u16le(value: int) -> bytes:
    if not 0 <= value <= 0xFFFF:
        raise ValueError(f"value out of range for u16: {value}")
    return bytes((value & 0xFF, (value >> 8) & 0xFF))


def build_pos_init_cmd() -> bytes:
    return b"\x1B\x40"


def build_pos_feed_cmd(lines: int) -> bytes:
    if lines < 0:
        raise ValueError("lines must be >= 0")
    return b"\n" * lines


def build_pos_raster_image_cmd(width: int, height: int, data: bytes, mode: int = 0) -> bytes:
    if width <= 0 or height <= 0:
        raise ValueError("width/height must be positive")
    if mode not in (0, 1, 2, 3, 48, 49, 50, 51):
        raise ValueError("invalid GS v 0 mode")
    width_bytes = (width + 7) // 8
    expected = width_bytes * height
    if len(data) != expected:
        raise ValueError(
            f"bitmap data len mismatch for pos raster: got={len(data)}, expected={expected}"
        )
    return bytes((0x1D, 0x76, 0x30, mode)) + u16le(width_bytes) + u16le(height) + data


def _load_font(size: int):
    """加载字体，支持中文（整合 print_chinese.py 的改进）"""
    if ImageFont is None:
        raise RuntimeError("Pillow is required. Please install with: pip install Pillow")

    font_size = int(max(8, size) * 0.88)
    candidates = [
        # Ubuntu / RDK X5 (apt install fonts-noto-cjk)
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        # Debian/Ubuntu 通用
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        # macOS（开发机调试）
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, font_size)
        except (OSError, IOError):
            continue
    logger.warning("No CJK font found, using default. Install fonts: sudo apt install fonts-noto-cjk -y")
    return ImageFont.load_default()


def _measure_char(ch: str, font, draw) -> int:
    bbox = draw.textbbox((0, 0), ch, font=font)
    return max(1, bbox[2] - bbox[0])


def _image_to_bitmap(img) -> bytes:
    width, height = img.size
    row_bytes = (width + 7) // 8
    data = bytearray(row_bytes * height)
    pixels = img.load()
    for row in range(height):
        for col in range(width):
            if pixels[col, row] == 0:
                data[row * row_bytes + col // 8] |= 1 << (7 - col % 8)
    return bytes(data)


def text_to_line_bitmaps(text: str, size: int, max_width: int) -> list[tuple[int, int, bytes]]:
    if Image is None or ImageDraw is None:
        raise RuntimeError("Pillow is required. Please install with: pip install Pillow")

    if max_width <= 0:
        raise ValueError("max_width must be positive")

    font = _load_font(size)
    tmp = Image.new("1", (1, 1), 1)
    tmp_draw = ImageDraw.Draw(tmp)
    char_widths = [_measure_char(ch, font, tmp_draw) for ch in text]

    lines_text: list[str] = []
    index = 0
    while index < len(text):
        line_width = 0
        start = index
        while index < len(text):
            char_width = char_widths[index]
            if line_width + char_width > max_width and index > start:
                break
            line_width += char_width
            index += 1
        lines_text.append(text[start:index])

    results: list[tuple[int, int, bytes]] = []
    for line in lines_text:
        bbox = tmp_draw.textbbox((0, 0), line, font=font)
        line_width = max(1, bbox[2] - bbox[0])
        img = Image.new("1", (line_width, size), 1)
        draw = ImageDraw.Draw(img)
        baseline_y = (size - (bbox[3] - bbox[1])) // 2 - bbox[1]
        draw.text((-bbox[0], baseline_y), line, font=font, fill=0)
        results.append((line_width, size, _image_to_bitmap(img)))
    return results


def split_raster_bands(width: int, height: int, bitmap: bytes, band_height: int = 8) -> list[bytes]:
    row_bytes = (width + 7) // 8
    bands: list[bytes] = []
    for y in range(0, height, band_height):
        slice_height = min(band_height, height - y)
        band_data = bitmap[y * row_bytes : (y + slice_height) * row_bytes]
        bands.append(build_pos_raster_image_cmd(width, slice_height, band_data, 0))
    return bands


def build_text_payload(text: str, size: int, max_width: int, feed_lines: int, align: int = 0) -> bytes:
    """
    构建文字打印 payload。
    align: 0=左对齐, 1=居中, 2=右对齐
    """
    body = bytearray()
    for width, height, bitmap in text_to_line_bitmaps(text, size, max_width):
        # 计算水平偏移
        if align == 1:  # 居中
            offset = max(0, (max_width - width) // 2)
        elif align == 2:  # 右对齐
            offset = max(0, max_width - width)
        else:  # 左对齐
            offset = 0
        
        # 设置水平偏移 (ESC $ nL nH)
        if offset > 0:
            body += bytes([0x1D, 0x4C, offset & 0xff, (offset >> 8) & 0xff])
        
        for band in split_raster_bands(width, height, bitmap):
            body += band
        
        # 重置水平偏移
        if offset > 0:
            body += bytes([0x1D, 0x4C, 0x00, 0x00])
    
    return build_pos_init_cmd() + bytes(body) + build_pos_feed_cmd(feed_lines)


def build_divider_payload(char: str = "─", count: int = 24, size: int = 24, max_width: int = DEFAULT_PRINTER_WIDTH) -> bytes:
    """构建分割线 payload（整合 print_chinese.py 功能）"""
    return build_text_payload(char * count, size, max_width, feed_lines=0, align=1)


def _read_reply_bytes(ser: "serial.Serial", max_wait_s: float, quiet_wait_s: float) -> bytes:
    if max_wait_s <= 0:
        return b""
    data = bytearray()
    start = time.monotonic()
    last_data_at = start
    while True:
        now = time.monotonic()
        if now - start > max_wait_s:
            break
        waiting = ser.in_waiting
        if waiting > 0:
            data += ser.read(waiting)
            last_data_at = now
            continue
        if data and (now - last_data_at) >= quiet_wait_s:
            break
        time.sleep(0.01)
    return bytes(data)


def _query_rt_status(ser: "serial.Serial", n: int, timeout_s: float) -> int | None:
    if n not in (1, 2, 3, 4):
        raise ValueError("n must be in (1,2,3,4)")
    old_timeout = ser.timeout
    try:
        ser.timeout = timeout_s
        ser.write(bytes((0x10, 0x04, n)))
        ser.flush()
        resp = ser.read(1)
        if len(resp) != 1:
            return None
        return resp[0]
    finally:
        ser.timeout = old_timeout


def _decode_status(status_n: int, val: int) -> dict[str, Any]:
    if status_n == 1:
        return {
            "raw": val,
            "online": not bool(val & 0x08),
            "cash_drawers_closed": bool(val & 0x04),
            "paper_torn_away": not bool(val & 0x80),
        }
    if status_n == 2:
        return {
            "raw": val,
            "cover_open": bool(val & 0x04),
            "feed_key_pressed": bool(val & 0x08),
            "paper_out": bool(val & 0x20),
            "error_present": bool(val & 0x40),
        }
    if status_n == 3:
        return {
            "raw": val,
            "cutter_error": bool(val & 0x08),
            "unrecoverable_error": bool(val & 0x20),
            "head_temp_or_voltage_error": bool(val & 0x40),
        }
    if status_n == 4:
        paper_sensor_bits_2_3 = val & 0x0C
        paper_sensor_bits_5_6 = val & 0x60
        return {
            "raw": val,
            "paper_sensor_bits_2_3": paper_sensor_bits_2_3,
            "paper_sensor_bits_5_6": paper_sensor_bits_5_6,
            "paper_sensor_2_3_text": {
                0x00: "paper_sufficient",
                0x04: "paper_taken_away",
                0x0C: "paper_near_end",
            }.get(paper_sensor_bits_2_3, "paper_sensor_unknown"),
            "paper_sensor_5_6_text": {
                0x00: "paper_present",
                0x60: "paper_out",
            }.get(paper_sensor_bits_5_6, "paper_sensor_unknown"),
            "paper_out": paper_sensor_bits_5_6 == 0x60,
        }
    raise ValueError(f"unsupported status_n={status_n}")


def _summarize_printer_health(decoded_status: dict[int, dict[str, Any]]) -> tuple[bool, list[str]]:
    issues: list[str] = []
    s1 = decoded_status.get(1)
    s2 = decoded_status.get(2)
    s3 = decoded_status.get(3)
    s4 = decoded_status.get(4)
    if s1 is not None and not s1["online"]:
        issues.append("printer_offline")
    if s2 is not None:
        if s2["cover_open"]:
            issues.append("cover_open")
        if s2["paper_out"]:
            issues.append("paper_out(n2)")
        if s2["error_present"]:
            issues.append("error_present(n2)")
    if s3 is not None:
        if s3["cutter_error"]:
            issues.append("cutter_error")
        if s3["unrecoverable_error"]:
            issues.append("unrecoverable_error")
        if s3["head_temp_or_voltage_error"]:
            issues.append("head_temp_or_voltage_error")
    if s4 is not None and s4["paper_out"]:
        issues.append("paper_out(n4)")
    return len(issues) == 0, issues


def send_serial(
    *,
    port: str,
    baudrate: int,
    payload: bytes,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_delay_s: float = DEFAULT_CHUNK_DELAY_S,
    write_timeout_s: float = 30.0,
    write_retry: int = 1,
    reply_wait_s: float = 0.2,
    reply_quiet_s: float = 0.05,
    status_delay_s: float = 0.1,
    status_timeout_s: float = 0.3,
) -> dict[str, Any]:
    if serial is None:
        raise RuntimeError("pyserial is required. Please install with: pip install pyserial")
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    result: dict[str, Any] = {
        "sent_bytes": len(payload),
        "reply_bytes": b"",
        "status_raw": {},
        "status_decoded": {},
        "healthy": None,
        "issues": [],
    }

    with serial.Serial(
        port=port,
        baudrate=baudrate,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=3,
        write_timeout=write_timeout_s,
        xonxoff=False,
        rtscts=False,
        dsrdtr=False,
    ) as ser:
        for i in range(0, len(payload), chunk_size):
            chunk = payload[i : i + chunk_size]
            for attempt in range(write_retry + 1):
                try:
                    offset = 0
                    while offset < len(chunk):
                        written = ser.write(chunk[offset:])
                        if not written:
                            raise serial.SerialTimeoutException("write returned 0 bytes")
                        offset += written
                    break
                except serial.SerialTimeoutException:
                    if attempt >= write_retry:
                        raise
                    time.sleep(max(0.01, chunk_delay_s))
            if chunk_delay_s > 0:
                time.sleep(chunk_delay_s)
        ser.flush()

        result["reply_bytes"] = _read_reply_bytes(
            ser=ser,
            max_wait_s=reply_wait_s,
            quiet_wait_s=reply_quiet_s,
        )

        if status_delay_s > 0:
            time.sleep(status_delay_s)
        raw: dict[int, int | None] = {}
        decoded: dict[int, dict[str, Any]] = {}
        for n in (1, 2, 3, 4):
            val = _query_rt_status(ser=ser, n=n, timeout_s=status_timeout_s)
            raw[n] = val
            if val is not None:
                decoded[n] = _decode_status(status_n=n, val=val)
        result["status_raw"] = {str(k): v for k, v in raw.items()}
        result["status_decoded"] = {str(k): v for k, v in decoded.items()}
        if decoded:
            healthy, issues = _summarize_printer_health(decoded)
            result["healthy"] = healthy
            result["issues"] = issues
    return result


@dataclass
class PrintResult:
    success: bool
    backend: str
    detail: str = ""
    error: str | None = None
    timestamp: str = field(default_factory=_utc_now)


class PrinterBridge(ABC):
    """打印机抽象接口."""

    @property
    @abstractmethod
    def backend_name(self) -> str: ...

    @abstractmethod
    async def print_text(self, text: str, *, font_size: int = 1, align: int = 0) -> PrintResult: ...

    @abstractmethod
    def print_text_sync(self, text: str, *, font_size: int = 1, align: int = 0) -> PrintResult: ...

    @abstractmethod
    async def print_image_base64(self, b64_data: str) -> PrintResult: ...

    @abstractmethod
    async def get_status(self) -> dict[str, Any]: ...

    @abstractmethod
    def get_status_sync(self) -> dict[str, Any]: ...


class MockPrinter(PrinterBridge):
    """不连接真实打印机，只记录日志."""

    def __init__(self, *, detail: str = "mock printer enabled") -> None:
        self.detail = detail

    @property
    def backend_name(self) -> str:
        return "mock"

    async def print_text(self, text: str, *, font_size: int = 1, align: int = 0) -> PrintResult:
        return self.print_text_sync(text, font_size=font_size, align=align)

    def print_text_sync(self, text: str, *, font_size: int = 1, align: int = 0) -> PrintResult:
        align_str = ["left", "center", "right"][align] if align in (0, 1, 2) else "unknown"
        logger.info("[MockPrinter] print_text: %s (font_size=%d, align=%s)", text[:80], font_size, align_str)
        return PrintResult(success=True, backend=self.backend_name, detail=f"logged: {text[:80]}")

    async def print_image_base64(self, b64_data: str) -> PrintResult:
        size = len(b64_data)
        logger.info("[MockPrinter] print_image_base64: %d chars", size)
        return PrintResult(success=False, backend=self.backend_name, detail="image printing not implemented")

    async def get_status(self) -> dict[str, Any]:
        return self.get_status_sync()

    def get_status_sync(self) -> dict[str, Any]:
        return {
            "backend": self.backend_name,
            "ready": True,
            "port": None,
            "baud": None,
            "width": None,
            "feed_lines": None,
            "font_size": None,
            "dependencies_ready": True,
            "issues": [],
            "last_error": None,
            "detail": self.detail,
        }


class DirectSerialPrinter(PrinterBridge):
    """通过 USB 转串口直连 MY-638 热敏打印机，发送文本栅格 payload."""

    def __init__(
        self,
        port: str = DEFAULT_PRINTER_PORT,
        baud: int = DEFAULT_PRINTER_BAUD,
        *,
        max_width: int = DEFAULT_PRINTER_WIDTH,
        feed_lines: int = DEFAULT_PRINTER_FEED_LINES,
        text_font_size: int = DEFAULT_PRINTER_FONT_SIZE,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_delay_s: float = DEFAULT_CHUNK_DELAY_S,
    ) -> None:
        self.port = port
        self.baud = baud
        self.max_width = max_width
        self.feed_lines = feed_lines
        self.text_font_size = text_font_size
        self.chunk_size = chunk_size
        self.chunk_delay_s = chunk_delay_s
        self._last_error: str | None = None

    @property
    def backend_name(self) -> str:
        return "direct_serial"

    async def print_text(self, text: str, *, font_size: int = 1, align: int = 0) -> PrintResult:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: self.print_text_sync(text, font_size=font_size, align=align))

    def print_text_sync(self, text: str, *, font_size: int = 1, align: int = 0) -> PrintResult:
        """
        打印文字。
        font_size: 字号倍数（实际大小 = text_font_size * font_size）
        align: 0=左对齐, 1=居中, 2=右对齐
        """
        normalized = text.strip()
        if not normalized:
            self._last_error = "text must not be empty"
            return PrintResult(
                success=False,
                backend=self.backend_name,
                detail="print request rejected",
                error=self._last_error,
            )

        try:
            size = self.text_font_size * max(1, font_size)
            payload = build_text_payload(
                normalized,
                size=size,
                max_width=self.max_width,
                feed_lines=self.feed_lines,
                align=align,
            )
            send_result = send_serial(
                port=self.port,
                baudrate=self.baud,
                payload=payload,
                chunk_size=self.chunk_size,
                chunk_delay_s=self.chunk_delay_s,
            )
        except Exception as exc:
            self._last_error = str(exc)
            return PrintResult(
                success=False,
                backend=self.backend_name,
                detail="printer send failed",
                error=self._last_error,
            )

        healthy = send_result.get("healthy")
        issues = list(send_result.get("issues") or [])
        if healthy is False:
            self._last_error = ", ".join(issues) or "printer reported unhealthy status"
            return PrintResult(
                success=False,
                backend=self.backend_name,
                detail="printer reported unhealthy status after write",
                error=self._last_error,
            )

        self._last_error = None
        return PrintResult(
            success=True,
            backend=self.backend_name,
            detail=f"printed {len(normalized)} chars ({send_result['sent_bytes']} bytes)",
        )

    async def print_image_base64(self, b64_data: str) -> PrintResult:
        try:
            base64.b64decode(b64_data, validate=True)
        except Exception:
            pass
        return PrintResult(
            success=False,
            backend=self.backend_name,
            detail="image printing not implemented in v1",
            error="image printing not implemented",
        )

    def print_formatted_sync(
        self,
        lines: list[tuple[str, int, int]],
        *,
        add_header: bool = True,
        add_footer: bool = True,
    ) -> PrintResult:
        """
        打印格式化内容（整合 print_chinese.py 的 build_payload 功能）。
        
        Args:
            lines: [(text, font_size, align), ...]  align: 0=左, 1=居中, 2=右
            add_header: 是否添加初始化指令
            add_footer: 是否添加走纸
        """
        try:
            body = bytearray()
            if add_header:
                body += build_pos_init_cmd()
            
            for text, font_size, align in lines:
                if not text.strip():
                    continue
                size = self.text_font_size * max(1, font_size)
                payload = build_text_payload(
                    text.strip(),
                    size=size,
                    max_width=self.max_width,
                    feed_lines=1,
                    align=align,
                )
                # 去掉开头的 init 指令（除了第一行）
                if not add_header and body:
                    payload = payload[len(build_pos_init_cmd()):]
                body += payload
            
            if add_footer:
                body += build_pos_feed_cmd(self.feed_lines)
            
            send_result = send_serial(
                port=self.port,
                baudrate=self.baud,
                payload=bytes(body),
                chunk_size=self.chunk_size,
                chunk_delay_s=self.chunk_delay_s,
            )
        except Exception as exc:
            self._last_error = str(exc)
            return PrintResult(
                success=False,
                backend=self.backend_name,
                detail="printer send failed",
                error=self._last_error,
            )

        healthy = send_result.get("healthy")
        issues = list(send_result.get("issues") or [])
        if healthy is False:
            self._last_error = ", ".join(issues) or "printer reported unhealthy status"
            return PrintResult(
                success=False,
                backend=self.backend_name,
                detail="printer reported unhealthy status after write",
                error=self._last_error,
            )

        self._last_error = None
        return PrintResult(
            success=True,
            backend=self.backend_name,
            detail=f"printed {len(lines)} lines ({send_result['sent_bytes']} bytes)",
        )

    async def print_formatted(self, lines: list[tuple[str, int, int]], **kwargs) -> PrintResult:
        """异步版本的 print_formatted_sync"""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: self.print_formatted_sync(lines, **kwargs))

    async def get_status(self) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.get_status_sync)

    def get_status_sync(self) -> dict[str, Any]:
        status = {
            "backend": self.backend_name,
            "ready": False,
            "port": self.port,
            "baud": self.baud,
            "width": self.max_width,
            "feed_lines": self.feed_lines,
            "font_size": self.text_font_size,
            "dependencies_ready": serial is not None and Image is not None,
            "issues": [],
            "last_error": self._last_error,
            "detail": "",
        }
        if serial is None:
            status["detail"] = "pyserial not installed"
            status["issues"] = ["pyserial_missing"]
            return status
        if Image is None:
            status["detail"] = "Pillow not installed"
            status["issues"] = ["pillow_missing"]
            return status
        if not Path(self.port).exists():
            status["detail"] = f"serial device not found: {self.port}"
            status["issues"] = ["port_missing"]
            return status

        try:
            with serial.Serial(
                port=self.port,
                baudrate=self.baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=1,
                write_timeout=3,
                xonxoff=False,
                rtscts=False,
                dsrdtr=False,
            ) as ser:
                raw: dict[int, int | None] = {}
                decoded: dict[int, dict[str, Any]] = {}
                for n in (1, 2, 3, 4):
                    val = _query_rt_status(ser=ser, n=n, timeout_s=0.2)
                    raw[n] = val
                    if val is not None:
                        decoded[n] = _decode_status(n, val)
                status["status_raw"] = {str(k): v for k, v in raw.items()}
                status["status_decoded"] = {str(k): v for k, v in decoded.items()}
                if decoded:
                    healthy, issues = _summarize_printer_health(decoded)
                    status["ready"] = healthy
                    status["issues"] = issues
                    status["detail"] = "printer ready" if healthy else "printer reported issues"
                else:
                    status["ready"] = True
                    status["detail"] = "serial port reachable; realtime status unavailable"
        except Exception as exc:
            self._last_error = str(exc)
            status["last_error"] = self._last_error
            status["detail"] = f"status probe failed: {exc}"
            status["issues"] = ["status_probe_failed"]
            return status

        if status["ready"]:
            self._last_error = None
            status["last_error"] = None
        return status


def create_printer(
    *,
    mode: str = "serial",
    serial_port: str = DEFAULT_PRINTER_PORT,
    serial_baud: int = DEFAULT_PRINTER_BAUD,
    text_width: int = DEFAULT_PRINTER_WIDTH,
    feed_lines: int = DEFAULT_PRINTER_FEED_LINES,
    text_font_size: int = DEFAULT_PRINTER_FONT_SIZE,
) -> PrinterBridge:
    mode_value = mode.strip().lower() or "serial"
    if mode_value == "mock":
        logger.info("PrinterBridge: using MockPrinter")
        return MockPrinter()
    if mode_value != "serial":
        raise ValueError(f"Unsupported printer mode: {mode_value}")
    logger.info("PrinterBridge: using DirectSerialPrinter (%s @ %s)", serial_port, serial_baud)
    return DirectSerialPrinter(
        port=serial_port,
        baud=serial_baud,
        max_width=text_width,
        feed_lines=feed_lines,
        text_font_size=text_font_size,
    )
