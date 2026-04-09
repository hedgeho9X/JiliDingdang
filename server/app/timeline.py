from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import mimetypes
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib import error, request

from .config import Settings
from .db import Database
from .events import EventBroker


def _parse_iso(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat()


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()
    return stripped


def _sample_evenly(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if len(items) <= limit:
        return items
    if limit <= 1:
        return [items[0]]
    indexes = {
        round(index * (len(items) - 1) / (limit - 1))
        for index in range(limit)
    }
    return [item for idx, item in enumerate(items) if idx in indexes]


@dataclass
class TimelineTickResult:
    batches_created: int = 0
    batches_processed: int = 0
    recomputes_completed: int = 0


class SiliconFlowTimelineClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def is_configured(self) -> tuple[bool, str]:
        if not self.settings.timeline_base_url:
            return False, "JILIGULU_TIMELINE_BASE_URL is not set"
        if not self.settings.timeline_api_key:
            return False, "JILIGULU_TIMELINE_API_KEY is not set"
        if not self.settings.timeline_observation_model:
            return False, "JILIGULU_TIMELINE_OBSERVATION_MODEL is not set"
        if not self.settings.timeline_text_model:
            return False, "JILIGULU_TIMELINE_TEXT_MODEL is not set"
        return True, "configured"

    def analyze_batch(self, captures: list[dict[str, Any]]) -> list[dict[str, Any]]:
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个时间线观察提取器。你会读取一组按时间排序的图片，"
                    "输出 JSON 对象，格式必须是 "
                    '{"observations":[{"start_at":"ISO8601","end_at":"ISO8601","summary":"...","detail":"...","confidence":0.0}]}. '
                    "不要输出 markdown，不要输出多余解释。"
                ),
            },
            {
                "role": "user",
                "content": self._build_observation_content(captures),
            },
        ]
        payload = self._post_chat(
            model=self.settings.timeline_observation_model,
            messages=messages,
        )
        observations = payload.get("observations")
        if not isinstance(observations, list) or not observations:
            raise ValueError("Observation model returned no observations")
        normalized: list[dict[str, Any]] = []
        for item in observations:
            if not isinstance(item, dict):
                raise ValueError("Observation item is not an object")
            start_at = str(item.get("start_at", "")).strip()
            end_at = str(item.get("end_at", "")).strip()
            summary = str(item.get("summary", "")).strip()
            detail = str(item.get("detail", "")).strip() or summary
            if not start_at or not end_at or not summary:
                raise ValueError("Observation item missing required fields")
            normalized.append(
                {
                    "start_at": _iso(_parse_iso(start_at)),
                    "end_at": _iso(_parse_iso(end_at)),
                    "summary": summary,
                    "detail": detail,
                    "confidence": float(item["confidence"]) if item.get("confidence") is not None else None,
                    "raw_json": item,
                }
            )
        return normalized

    def summarize_window(
        self,
        *,
        observations: list[dict[str, Any]],
        existing_entries: list[dict[str, Any]],
        window_start_at: str,
        window_end_at: str,
    ) -> list[dict[str, Any]]:
        observation_lines = []
        for item in observations:
            observation_lines.append(
                {
                    "id": item["id"],
                    "start_at": item["start_at"],
                    "end_at": item["end_at"],
                    "summary": item["summary"],
                    "detail": item["detail"],
                }
            )
        existing_lines = []
        for item in existing_entries:
            existing_lines.append(
                {
                    "id": item["id"],
                    "start_at": item["start_at"],
                    "end_at": item["end_at"],
                    "title": item["title"],
                    "summary": item["summary"],
                    "category": item["category"],
                }
            )
        messages = [
            {
                "role": "system",
                "content": (
                    "你是一个活动时间线整理器。"
                    "请基于 observations 和已有 timeline entries，输出 JSON 对象，格式必须是 "
                    '{"entries":[{"start_at":"ISO8601","end_at":"ISO8601","title":"...","summary":"...","category":"...","confidence":0.0,"observation_ids":[1,2]}]}. '
                    "允许合并连续活动。不要输出 markdown，不要输出解释。"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "window_start_at": window_start_at,
                        "window_end_at": window_end_at,
                        "observations": observation_lines,
                        "existing_entries": existing_lines,
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        payload = self._post_chat(
            model=self.settings.timeline_text_model,
            messages=messages,
        )
        entries = payload.get("entries")
        if not isinstance(entries, list):
            raise ValueError("Timeline model returned invalid entries")
        normalized: list[dict[str, Any]] = []
        for item in entries:
            if not isinstance(item, dict):
                raise ValueError("Timeline entry is not an object")
            start_at = str(item.get("start_at", "")).strip()
            end_at = str(item.get("end_at", "")).strip()
            title = str(item.get("title", "")).strip()
            summary = str(item.get("summary", "")).strip() or title
            category = str(item.get("category", "")).strip() or "unknown"
            if not start_at or not end_at or not title:
                raise ValueError("Timeline entry missing required fields")
            observation_ids = item.get("observation_ids") or []
            if not isinstance(observation_ids, list):
                observation_ids = []
            normalized.append(
                {
                    "start_at": _iso(_parse_iso(start_at)),
                    "end_at": _iso(_parse_iso(end_at)),
                    "title": title,
                    "summary": summary,
                    "category": category,
                    "confidence": float(item["confidence"]) if item.get("confidence") is not None else None,
                    "observation_ids": [int(value) for value in observation_ids if str(value).isdigit()],
                }
            )
        return normalized

    def _build_observation_content(self, captures: list[dict[str, Any]]) -> list[dict[str, Any]]:
        content: list[dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    "下面是一组时间有序的图片。请根据画面内容推断这段时间的连续活动，"
                    "输出 observations JSON。每条 observation 的时间必须落在提供的 captured_at 范围内。"
                ),
            }
        ]
        for item in captures:
            image_path = Path(item["storage_path"])
            mime_type = item.get("mime_type") or mimetypes.guess_type(str(image_path))[0] or "image/jpeg"
            encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            data_url = f"data:{mime_type};base64,{encoded}"
            content.append(
                {
                    "type": "text",
                    "text": f"capture_id={item['id']} captured_at={item['captured_at']}",
                }
            )
            content.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": data_url,
                        "detail": "low",
                    },
                }
            )
        return content

    def _post_chat(self, *, model: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        url = self.settings.timeline_base_url.rstrip("/") + "/chat/completions"
        body = {
            "model": model,
            "messages": messages,
            "response_format": {"type": "json_object"},
        }
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {self.settings.timeline_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.settings.timeline_request_timeout_seconds) as response:
                response_body = response.read().decode("utf-8")
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"SiliconFlow HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise RuntimeError(f"SiliconFlow request failed: {exc}") from exc

        data = json.loads(response_body)
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("SiliconFlow returned no choices")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, list):
            text = "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict)
            )
        else:
            text = str(content or "")
        parsed = json.loads(_strip_code_fence(text))
        if not isinstance(parsed, dict):
            raise ValueError("SiliconFlow response is not a JSON object")
        return parsed


class TimelinePipelineService:
    def __init__(self, db: Database, settings: Settings, broker: EventBroker) -> None:
        self.db = db
        self.settings = settings
        self.broker = broker
        self.client = SiliconFlowTimelineClient(settings)
        self._task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        if self._task is not None:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.tick()
            except Exception:
                # Keep the service alive; the error is surfaced via status rows.
                pass
            await asyncio.sleep(self.settings.timeline_poll_seconds)

    async def register_capture(
        self,
        *,
        storage_path: str,
        captured_at: str,
        source_type: str,
        mime_type: str,
        width: int | None,
        height: int | None,
        source_meta: dict[str, Any],
    ) -> dict[str, Any]:
        resolved = self._resolve_storage_path(storage_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"Capture file not found: {resolved}")
        sha256 = hashlib.sha256(resolved.read_bytes()).hexdigest()
        record = self.db.create_timeline_capture(
            source_type=source_type,
            storage_path=str(resolved),
            mime_type=mime_type or mimetypes.guess_type(str(resolved))[0] or "image/jpeg",
            captured_at=_iso(_parse_iso(captured_at)),
            sha256=sha256,
            width=width,
            height=height,
            source_meta=source_meta,
            status="captured",
        )
        await self.broker.publish("timeline.capture.registered", {"capture": record})
        return record

    async def tick(self) -> TimelineTickResult:
        configured, reason = self.client.is_configured()
        if not configured:
            raise RuntimeError(reason)
        result = TimelineTickResult()
        result.batches_created = await self._create_batches()
        while True:
            processed = await self._process_next_batch()
            if not processed:
                break
            result.batches_processed += 1
            result.recomputes_completed += 1
        return result

    async def reanalyze_batch(self, batch_id: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        batch = self.db.reset_analysis_batch(batch_id)
        if batch is None:
            raise ValueError(f"Unknown batch: {batch_id}")
        return await self._process_specific_batch(batch)

    async def recompute_date(self, date_value: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        batches = self.db.list_analysis_batches(date_value=date_value)
        if not batches:
            raise ValueError(f"No batches found for date {date_value}")
        latest = max(batches, key=lambda item: item["end_at"])
        return await self._recompute_for_batch(latest)

    def get_status(self) -> dict[str, Any]:
        configured, _ = self.client.is_configured()
        markers = self.db.get_latest_timeline_markers()
        return {
            "running": self._running and self._task is not None,
            "configured": configured,
            "provider": self.settings.timeline_provider or None,
            "observation_model": self.settings.timeline_observation_model or None,
            "text_model": self.settings.timeline_text_model or None,
            **markers,
        }

    async def _create_batches(self) -> int:
        captures = self.db.list_timeline_captures(unbatched_only=True)
        if not captures:
            return 0
        now = datetime.now(UTC)
        max_gap = timedelta(seconds=max(1, self.settings.timeline_batch_max_gap_seconds))
        settle_delay = timedelta(seconds=max(1, self.settings.timeline_batch_settle_seconds))
        batch_capture_count = max(1, self.settings.timeline_batch_capture_count)

        groups: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        previous_at: datetime | None = None

        for capture in captures:
            captured_at = _parse_iso(capture["captured_at"])
            if not current:
                current = [capture]
                previous_at = captured_at
                continue

            assert previous_at is not None
            if captured_at - previous_at > max_gap or len(current) >= batch_capture_count:
                groups.append(current)
                current = [capture]
            else:
                current.append(capture)
            previous_at = captured_at

        if current:
            last_at = _parse_iso(current[-1]["captured_at"])
            if len(current) >= batch_capture_count or now - last_at >= settle_delay:
                groups.append(current)

        created = 0
        for group in groups:
            first_at = _parse_iso(group[0]["captured_at"])
            last_at = _parse_iso(group[-1]["captured_at"])
            batch = self.db.create_analysis_batch(
                start_at=_iso(first_at),
                end_at=_iso(last_at),
                capture_ids=[item["id"] for item in group],
                status="pending",
                skip_reason=None,
            )
            await self.broker.publish("timeline.batch.updated", {"batch": batch})
            created += 1
        return created

    async def _process_next_batch(self) -> bool:
        batch = self.db.get_pending_analysis_batch()
        if batch is None:
            return False
        await self._process_specific_batch(batch)
        return True

    async def _process_specific_batch(self, batch: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        batch_id = int(batch["id"])
        self.db.mark_analysis_batch_processing(batch_id)
        await self.broker.publish("timeline.batch.updated", {"batch": self.db.get_analysis_batch(batch_id)})
        captures = self.db.get_batch_captures(batch_id)
        selected = _sample_evenly(captures, self.settings.timeline_max_images_per_batch)
        try:
            observations = await asyncio.to_thread(self.client.analyze_batch, selected)
            created_observations = self.db.create_observations(batch_id, observations)
            for item in created_observations:
                await self.broker.publish("timeline.observation.created", {"observation": item})
            self.db.mark_analysis_batch_completed(batch_id)
            await self.broker.publish("timeline.batch.updated", {"batch": self.db.get_analysis_batch(batch_id)})
        except Exception as exc:
            self.db.mark_analysis_batch_failed(batch_id, str(exc))
            await self.broker.publish("timeline.batch.updated", {"batch": self.db.get_analysis_batch(batch_id)})
            raise
        run, entries = await self._recompute_for_batch(self.db.get_analysis_batch(batch_id) or batch)
        return run, entries

    async def _recompute_for_batch(self, batch: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        end_at = _parse_iso(batch["end_at"])
        lookback = timedelta(minutes=self.settings.timeline_lookback_minutes)
        window_start_at = _iso(end_at - lookback)
        window_end_at = _iso(end_at)
        run = self.db.create_timeline_run(
            trigger_batch_id=int(batch["id"]),
            window_start_at=window_start_at,
            window_end_at=window_end_at,
        )
        try:
            observations = self.db.list_observations(start_at=window_start_at, end_at=window_end_at)
            existing_entries = self.db.list_timeline_entries(
                start_at=window_start_at,
                end_at=window_end_at,
                include_deleted=False,
            )
            generated_entries = await asyncio.to_thread(
                self.client.summarize_window,
                observations=observations,
                existing_entries=existing_entries,
                window_start_at=window_start_at,
                window_end_at=window_end_at,
            )
            created_entries = self.db.replace_timeline_entries_in_range(
                run_id=int(run["id"]),
                window_start_at=window_start_at,
                window_end_at=window_end_at,
                entries=generated_entries,
            )
            finished = self.db.mark_timeline_run_completed(int(run["id"])) or run
            await self.broker.publish("timeline.run.completed", {"run": finished, "entries": created_entries})
            return finished, created_entries
        except Exception as exc:
            failed = self.db.mark_timeline_run_failed(int(run["id"]), str(exc)) or run
            await self.broker.publish("timeline.run.failed", {"run": failed})
            raise

    def _resolve_storage_path(self, storage_path: str) -> Path:
        path = Path(storage_path)
        if path.is_absolute():
            return path
        return (self.settings.repo_root / path).resolve()
