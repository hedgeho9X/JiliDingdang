from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Awaitable, Callable, Protocol

from .config import Settings
from .db import Database
from .schemas import CronJobCreate
from .scheduler import next_run_from
from .tools import DeviceToolbox, ToolExecution

logger = logging.getLogger(__name__)
StreamCallback = Callable[[str], Awaitable[None]]
ToolEventCallback = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class AgentTurnResult:
    assistant_message: str
    tool_calls: list[ToolExecution] = field(default_factory=list)
    raw_messages: list[dict[str, Any]] = field(default_factory=list)
    runtime: str = "dev"


class RuntimeProtocol(Protocol):
    async def run_turn(
        self,
        session_id: str,
        message: str,
        history: list[dict[str, Any]],
        stream_callback: StreamCallback | None = None,
        tool_event_callback: ToolEventCallback | None = None,
    ) -> AgentTurnResult:
        ...


class DevHermesRuntime:
    """Development runtime with Hermes-compatible boundaries.

    This is intentionally small and deterministic so the FastAPI and console
    layers can be built immediately. The service interface matches the
    embedded-Hermes shape, so the internal implementation can later be swapped
    to a real Hermes adapter without changing API handlers or storage.
    """

    def __init__(self, db: Database, settings: Settings, toolbox: DeviceToolbox) -> None:
        self.db = db
        self.settings = settings
        self.toolbox = toolbox

    async def _emit_stream(self, text: str, stream_callback: StreamCallback | None) -> None:
        if not stream_callback or not text:
            return
        chunk_size = 12
        for start in range(0, len(text), chunk_size):
            await stream_callback(text[start : start + chunk_size])
            await asyncio.sleep(0.02)

    async def _emit_tool_event(
        self,
        payload: dict[str, Any],
        tool_event_callback: ToolEventCallback | None,
    ) -> None:
        if not tool_event_callback:
            return
        await tool_event_callback(payload)

    async def run_turn(
        self,
        session_id: str,
        message: str,
        history: list[dict[str, Any]],
        stream_callback: StreamCallback | None = None,
        tool_event_callback: ToolEventCallback | None = None,
    ) -> AgentTurnResult:
        del session_id
        tool_calls: list[ToolExecution] = []
        lowered = message.lower()
        raw_messages = list(history) + [{"role": "user", "content": message}]

        command = self.toolbox.command_from_message(message)
        if command:
            started_at = datetime.now(UTC).replace(microsecond=0).isoformat()
            await self._emit_tool_event(
                {"phase": "start", "name": "shell_exec", "arguments": {"command": command}, "created_at": started_at},
                tool_event_callback,
            )
            tool = self.toolbox.shell_exec(command)
            tool_calls.append(tool)
            await self._emit_tool_event(
                {
                    "phase": "complete",
                    "name": tool.name,
                    "arguments": tool.arguments,
                    "result": tool.result,
                    "status": tool.status,
                    "created_at": tool.created_at or started_at,
                    "finished_at": tool.finished_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
                },
                tool_event_callback,
            )
            assistant_message = self.toolbox.shell_summary(tool)
            raw_messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"dev-{tool.name}",
                                "type": "function",
                                "function": {
                                    "name": tool.name,
                                    "arguments": json.dumps(tool.arguments, ensure_ascii=False),
                                },
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "content": json.dumps(tool.result, ensure_ascii=False),
                        "tool_call_id": f"dev-{tool.name}",
                    },
                    {"role": "assistant", "content": assistant_message},
                ]
            )
            await self._emit_stream(assistant_message, stream_callback)
            return AgentTurnResult(
                assistant_message=assistant_message,
                tool_calls=tool_calls,
                raw_messages=raw_messages,
                runtime="dev",
            )

        if "status" in lowered or "状态" in message:
            started_at = datetime.now(UTC).replace(microsecond=0).isoformat()
            await self._emit_tool_event(
                {"phase": "start", "name": "device_get_status", "arguments": {}, "created_at": started_at},
                tool_event_callback,
            )
            tool = self.toolbox.device_get_status()
            tool_calls.append(tool)
            await self._emit_tool_event(
                {
                    "phase": "complete",
                    "name": tool.name,
                    "arguments": tool.arguments,
                    "result": tool.result,
                    "status": tool.status,
                    "created_at": tool.created_at or started_at,
                    "finished_at": tool.finished_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
                },
                tool_event_callback,
            )
            assistant_message = (
                "我查看了当前设备状态。\n\n"
                f"{self.toolbox.short_json(tool.result)}"
            )
            raw_messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"dev-{tool.name}",
                                "type": "function",
                                "function": {
                                    "name": tool.name,
                                    "arguments": json.dumps(tool.arguments, ensure_ascii=False),
                                },
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "content": json.dumps(tool.result, ensure_ascii=False),
                        "tool_call_id": f"dev-{tool.name}",
                    },
                    {"role": "assistant", "content": assistant_message},
                ]
            )
            await self._emit_stream(assistant_message, stream_callback)
            return AgentTurnResult(
                assistant_message=assistant_message,
                tool_calls=tool_calls,
                raw_messages=raw_messages,
                runtime="dev",
            )

        if any(token in lowered for token in ("camera", "photo", "picture")) or any(
            token in message for token in ("拍照", "拍一张", "照片", "相机", "摄像头")
        ):
            started_at = datetime.now(UTC).replace(microsecond=0).isoformat()
            await self._emit_tool_event(
                {
                    "phase": "start",
                    "name": "device_capture_photo",
                    "arguments": {"reason": message, "source": "agent"},
                    "created_at": started_at,
                },
                tool_event_callback,
            )
            tool = await self.toolbox.device_capture_photo(reason=message, source="agent")
            tool_calls.append(tool)
            await self._emit_tool_event(
                {
                    "phase": "complete",
                    "name": tool.name,
                    "arguments": tool.arguments,
                    "result": tool.result,
                    "status": tool.status,
                    "created_at": tool.created_at or started_at,
                    "finished_at": tool.finished_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
                },
                tool_event_callback,
            )
            if tool.result.get("captured"):
                assistant_message = (
                    "我触发了本地拍照。\n\n"
                    f"{self.toolbox.short_json(tool.result)}"
                )
            else:
                assistant_message = (
                    "本地拍照失败。\n\n"
                    f"{self.toolbox.short_json(tool.result)}"
                )
            raw_messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"dev-{tool.name}",
                                "type": "function",
                                "function": {
                                    "name": tool.name,
                                    "arguments": json.dumps(tool.arguments, ensure_ascii=False),
                                },
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "content": json.dumps(tool.result, ensure_ascii=False),
                        "tool_call_id": f"dev-{tool.name}",
                    },
                    {"role": "assistant", "content": assistant_message},
                ]
            )
            await self._emit_stream(assistant_message, stream_callback)
            return AgentTurnResult(
                assistant_message=assistant_message,
                tool_calls=tool_calls,
                raw_messages=raw_messages,
                runtime="dev",
            )

        if "timeline" in lowered or "看板" in message or "今天做了什么" in message:
            started_at = datetime.now(UTC).replace(microsecond=0).isoformat()
            await self._emit_tool_event(
                {"phase": "start", "name": "device_get_timeline", "arguments": {}, "created_at": started_at},
                tool_event_callback,
            )
            tool = self.toolbox.device_get_timeline()
            tool_calls.append(tool)
            await self._emit_tool_event(
                {
                    "phase": "complete",
                    "name": tool.name,
                    "arguments": tool.arguments,
                    "result": tool.result,
                    "status": tool.status,
                    "created_at": tool.created_at or started_at,
                    "finished_at": tool.finished_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
                },
                tool_event_callback,
            )
            counts = tool.result["counts"]
            recent = tool.result["entries"][:4]
            summary_lines = [
                "我读取了今天的活动看板。",
                (
                    f"timeline entries {counts['entries']} 条，"
                    f"observations {counts['observations']} 条，"
                    f"batches {counts['batches']} 个，"
                    f"captures {counts['captures']} 张。"
                ),
            ]
            for item in recent:
                summary_lines.append(f"- {item['title']}：{item['summary']}")
            assistant_message = "\n".join(summary_lines)
            raw_messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"dev-{tool.name}",
                                "type": "function",
                                "function": {
                                    "name": tool.name,
                                    "arguments": json.dumps(tool.arguments, ensure_ascii=False),
                                },
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "content": json.dumps(tool.result, ensure_ascii=False),
                        "tool_call_id": f"dev-{tool.name}",
                    },
                    {"role": "assistant", "content": assistant_message},
                ]
            )
            await self._emit_stream(assistant_message, stream_callback)
            return AgentTurnResult(
                assistant_message=assistant_message,
                tool_calls=tool_calls,
                raw_messages=raw_messages,
                runtime="dev",
            )

        print_text = self.toolbox.print_text_from_message(message)
        if print_text:
            started_at = datetime.now(UTC).replace(microsecond=0).isoformat()
            await self._emit_tool_event(
                {
                    "phase": "start",
                    "name": "device_print_text",
                    "arguments": {"text": print_text},
                    "created_at": started_at,
                },
                tool_event_callback,
            )
            tool = await self.toolbox.device_print_text(print_text)
            tool_calls.append(tool)
            await self._emit_tool_event(
                {
                    "phase": "complete",
                    "name": tool.name,
                    "arguments": tool.arguments,
                    "result": tool.result,
                    "status": tool.status,
                    "created_at": tool.created_at or started_at,
                    "finished_at": tool.finished_at or datetime.now(UTC).replace(microsecond=0).isoformat(),
                },
                tool_event_callback,
            )
            if tool.result.get("printed"):
                assistant_message = (
                    "已把文本发送给打印服务。\n\n"
                    f"{self.toolbox.short_json(tool.result)}"
                )
            else:
                assistant_message = (
                    "打印失败。\n\n"
                    f"{self.toolbox.short_json(tool.result)}"
                )
            raw_messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"dev-{tool.name}",
                                "type": "function",
                                "function": {
                                    "name": tool.name,
                                    "arguments": json.dumps(tool.arguments, ensure_ascii=False),
                                },
                            }
                        ],
                    },
                    {
                        "role": "tool",
                        "content": json.dumps(tool.result, ensure_ascii=False),
                        "tool_call_id": f"dev-{tool.name}",
                    },
                    {"role": "assistant", "content": assistant_message},
                ]
            )
            await self._emit_stream(assistant_message, stream_callback)
            return AgentTurnResult(
                assistant_message=assistant_message,
                tool_calls=tool_calls,
                raw_messages=raw_messages,
                runtime="dev",
            )

        interval_match = self.toolbox.extract_interval_minutes(message)
        if "cron" in lowered or "提醒" in message or interval_match:
            if interval_match is not None:
                minutes, reminder = interval_match
                payload = CronJobCreate(
                    name=f"Reminder every {minutes}m",
                    schedule_type="interval",
                    schedule_expr=f"{minutes}m",
                    prompt=reminder,
                    enabled=True,
                )
                tool = ToolExecution(
                    name="device_create_cron_job",
                    arguments=payload.model_dump(),
                    result={"deferred_to_api": True, "payload": payload.model_dump()},
                )
                tool_calls.append(tool)
                assistant_message = (
                    f"我识别到一个 interval cron 请求。建议创建每 {minutes} 分钟运行一次的任务，"
                    f"prompt 是：{reminder}\n\n"
                    "控制台当前会直接调用 `/api/cron/jobs` 完成真实创建。"
                )
                raw_messages.extend(
                    [
                        {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": f"dev-{tool.name}",
                                    "type": "function",
                                    "function": {
                                        "name": tool.name,
                                        "arguments": json.dumps(tool.arguments, ensure_ascii=False),
                                    },
                                }
                            ],
                        },
                        {
                            "role": "tool",
                            "content": json.dumps(tool.result, ensure_ascii=False),
                            "tool_call_id": f"dev-{tool.name}",
                        },
                        {"role": "assistant", "content": assistant_message},
                    ]
                )
                await self._emit_stream(assistant_message, stream_callback)
                return AgentTurnResult(
                    assistant_message=assistant_message,
                    tool_calls=tool_calls,
                    raw_messages=raw_messages,
                    runtime="dev",
                )

            assistant_message = (
                "我识别到你在问 cron / scheduler。当前开发态 runtime 不直接落库 cron，"
                "但控制台和 `/api/cron/jobs` 已经可以真实创建、编辑和触发任务。"
            )
            raw_messages.append({"role": "assistant", "content": assistant_message})
            await self._emit_stream(assistant_message, stream_callback)
            return AgentTurnResult(
                assistant_message=assistant_message,
                raw_messages=raw_messages,
                runtime="dev",
            )

        capabilities = [
            "`!pwd` / `shell: ls -la` 执行 shell",
            "`status` 查看设备和 runtime 状态",
            "`timeline` 或 `今天做了什么` 查看今日看板",
            "`print 你好` 触发打印",
            "`每 15 分钟 提醒我喝水` 让我生成 cron 建议",
        ]
        assistant = "开发态 Embedded Hermes 已接入 FastAPI 外壳，但底层模型循环暂时用本地 runtime 占位。\n\n你现在可以：\n- " + "\n- ".join(capabilities)
        raw_messages.append({"role": "assistant", "content": assistant})
        await self._emit_stream(assistant, stream_callback)
        return AgentTurnResult(assistant_message=assistant, tool_calls=tool_calls, raw_messages=raw_messages, runtime="dev")


@dataclass
class _TraceState:
    tool_call_id: str
    name: str
    arguments: dict[str, Any]
    created_at: str
    result_text: str = ""
    status: str = "completed"
    finished_at: str | None = None


class _HermesTraceCollector:
    def __init__(
        self,
        *,
        on_stream_tool_start: Callable[[dict[str, Any]], None] | None = None,
        on_stream_tool_complete: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._order: list[str] = []
        self._states: dict[str, _TraceState] = {}
        self._on_stream_tool_start = on_stream_tool_start
        self._on_stream_tool_complete = on_stream_tool_complete

    def on_tool_start(self, tool_call_id: str, name: str, args: dict[str, Any]) -> None:
        started = datetime.now(UTC).replace(microsecond=0).isoformat()
        self._order.append(tool_call_id)
        self._states[tool_call_id] = _TraceState(
            tool_call_id=tool_call_id,
            name=name,
            arguments=args,
            created_at=started,
        )
        if self._on_stream_tool_start:
            self._on_stream_tool_start(
                {
                    "phase": "start",
                    "tool_call_id": tool_call_id,
                    "name": name,
                    "arguments": args,
                    "created_at": started,
                }
            )

    def on_tool_complete(self, tool_call_id: str, name: str, args: dict[str, Any], result_text: str) -> None:
        state = self._states.get(tool_call_id)
        finished = datetime.now(UTC).replace(microsecond=0).isoformat()
        if state is None:
            state = _TraceState(
                tool_call_id=tool_call_id,
                name=name,
                arguments=args,
                created_at=finished,
            )
            self._order.append(tool_call_id)
            self._states[tool_call_id] = state
        state.result_text = result_text
        state.finished_at = finished
        state.status = "failed" if self._looks_like_error(result_text) else "completed"
        if self._on_stream_tool_complete:
            self._on_stream_tool_complete(
                {
                    "phase": "complete",
                    "tool_call_id": tool_call_id,
                    "name": name,
                    "arguments": args,
                    "result": self._parse_result(result_text),
                    "status": state.status,
                    "created_at": state.created_at,
                    "finished_at": finished,
                }
            )

    def finalize(self) -> list[ToolExecution]:
        results: list[ToolExecution] = []
        for tool_call_id in self._order:
            state = self._states[tool_call_id]
            payload = self._parse_result(state.result_text)
            results.append(
                ToolExecution(
                    name=state.name,
                    arguments=state.arguments,
                    result=payload,
                    status=state.status,
                    created_at=state.created_at,
                    finished_at=state.finished_at or state.created_at,
                )
            )
        return results

    @staticmethod
    def _parse_result(result_text: str) -> dict[str, Any]:
        try:
            parsed = json.loads(result_text)
            if isinstance(parsed, dict):
                return parsed
            return {"value": parsed}
        except Exception:
            return {"text": result_text}

    @staticmethod
    def _looks_like_error(result_text: str) -> bool:
        lowered = result_text.lower()
        return lowered.startswith("error") or '"error"' in lowered or lowered.startswith('{"success": false')


class HermesEmbeddedRuntime:
    _registered = False

    def __init__(self, db: Database, settings: Settings, toolbox: DeviceToolbox) -> None:
        self.db = db
        self.settings = settings
        self.toolbox = toolbox
        self._availability_reason = ""
        self._ensure_hermes_registration()

    @classmethod
    def _ensure_hermes_registration(cls) -> None:
        if cls._registered:
            return
        from toolsets import TOOLSETS
        from tools.registry import registry

        TOOLSETS["jiligulu-device"] = {
            "description": "Local device bridge tools for the 叽里咕噜 product runtime",
            "tools": [
                "device_print_text",
                "device_capture_photo",
                "device_get_timeline",
                "device_create_cron_job",
                "device_get_status",
            ],
            "includes": [],
        }
        cls._registered = True

    def is_configured(self) -> tuple[bool, str]:
        if self.settings.hermes_force_dev:
            return False, "Forced to development runtime via JILIGULU_HERMES_FORCE_DEV"
        if not self.settings.hermes_model:
            return False, "JILIGULU_HERMES_MODEL is not set"
        if bool(self.settings.hermes_base_url) != bool(self.settings.hermes_api_key):
            return False, "JILIGULU_HERMES_BASE_URL and JILIGULU_HERMES_API_KEY must be set together"
        return True, "configured"

    def _register_runtime_tools(self) -> None:
        from tools.registry import registry

        def register_tool(
            *,
            name: str,
            description: str,
            properties: dict[str, Any],
            required: list[str],
            handler,
        ) -> None:
            schema = {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                },
            }
            registry.register(
                name=name,
                toolset="jiligulu-device",
                schema=schema,
                handler=lambda args, **kwargs: json.dumps(handler(args, **kwargs), ensure_ascii=False),
                description=description,
            )

        register_tool(
            name="device_get_status",
            description="Get current device/runtime status from the local FastAPI-controlled hardware layer.",
            properties={},
            required=[],
            handler=lambda args, **kwargs: self.toolbox.device_get_status().result,
        )
        register_tool(
            name="device_print_text",
            description="Print text through the local printer service.",
            properties={"text": {"type": "string", "description": "Text to print."}},
            required=["text"],
            handler=lambda args, **kwargs: self.toolbox.device_print_text_sync(str(args.get("text", ""))).result,
        )
        register_tool(
            name="device_get_timeline",
            description="Read the current user timeline/dashboard summary generated by the local timeline service.",
            properties={},
            required=[],
            handler=lambda args, **kwargs: self.toolbox.device_get_timeline().result,
        )
        register_tool(
            name="device_capture_photo",
            description="Trigger a local camera capture and register it into the local timeline capture store.",
            properties={
                "reason": {"type": "string", "description": "Optional reason for the capture."},
                "source": {"type": "string", "description": "Capture source, usually agent or manual."},
            },
            required=[],
            handler=lambda args, **kwargs: self.toolbox.device_capture_photo_sync(
                reason=str(args.get("reason", "")).strip() or None,
                source=str(args.get("source", "")).strip() or "agent",
            ).result,
        )

        def create_cron_handler(args: dict[str, Any], **kwargs) -> dict[str, Any]:
            payload = CronJobCreate(
                name=str(args.get("name", "")).strip(),
                schedule_type=str(args.get("schedule_type", "")).strip(),
                schedule_expr=str(args.get("schedule_expr", "")).strip(),
                prompt=str(args.get("prompt", "")).strip(),
                enabled=bool(args.get("enabled", True)),
            )
            next_run = next_run_from(payload.model_dump(), datetime.now(UTC))
            return self.db.create_cron_job(payload, next_run)

        register_tool(
            name="device_create_cron_job",
            description="Create a real cron job in the local scheduler.",
            properties={
                "name": {"type": "string"},
                "schedule_type": {"type": "string", "enum": ["once", "interval", "cron"]},
                "schedule_expr": {"type": "string"},
                "prompt": {"type": "string"},
                "enabled": {"type": "boolean"},
            },
            required=["name", "schedule_type", "schedule_expr", "prompt"],
            handler=create_cron_handler,
        )

    async def run_turn(
        self,
        session_id: str,
        message: str,
        history: list[dict[str, Any]],
        stream_callback: StreamCallback | None = None,
        tool_event_callback: ToolEventCallback | None = None,
    ) -> AgentTurnResult:
        configured, reason = self.is_configured()
        if not configured:
            raise RuntimeError(reason)

        from hermes_cli.runtime_provider import resolve_runtime_provider
        from run_agent import AIAgent
        from tools.terminal_tool import register_task_env_overrides

        self._register_runtime_tools()
        register_task_env_overrides(session_id, {"cwd": str(self.settings.repo_root)})

        explicit_base_url = self.settings.hermes_base_url or None
        explicit_api_key = self.settings.hermes_api_key or None
        requested_provider = self.settings.hermes_provider or ("custom" if explicit_base_url else None)
        runtime = resolve_runtime_provider(
            requested=requested_provider,
            explicit_api_key=explicit_api_key,
            explicit_base_url=explicit_base_url,
        )
        enabled_toolsets = ["terminal", "file", "web", "browser", "code_execution", "todo", "jiligulu-device"]
        loop = asyncio.get_running_loop()

        def _threadsafe_stream_callback(delta: str | None) -> None:
            if not delta or not stream_callback:
                return
            asyncio.run_coroutine_threadsafe(stream_callback(str(delta)), loop)

        def _threadsafe_tool_event_callback(payload: dict[str, Any] | None) -> None:
            if not payload or not tool_event_callback:
                return
            asyncio.run_coroutine_threadsafe(tool_event_callback(payload), loop)

        collector = _HermesTraceCollector(
            on_stream_tool_start=_threadsafe_tool_event_callback if tool_event_callback else None,
            on_stream_tool_complete=_threadsafe_tool_event_callback if tool_event_callback else None,
        )

        agent = AIAgent(
            model=self.settings.hermes_model,
            provider=runtime.get("provider"),
            api_mode=self.settings.hermes_api_mode or runtime.get("api_mode"),
            base_url=runtime.get("base_url"),
            api_key=runtime.get("api_key"),
            enabled_toolsets=enabled_toolsets,
            quiet_mode=True,
            session_id=session_id,
            platform="api",
            skip_memory=True,
            skip_context_files=False,
            tool_start_callback=collector.on_tool_start,
            tool_complete_callback=collector.on_tool_complete,
        )
        result = await asyncio.to_thread(
            agent.run_conversation,
            message,
            None,
            history,
            session_id,
            _threadsafe_stream_callback if stream_callback else None,
            None,
        )
        assistant_message = str(result.get("final_response") or "")
        raw_messages = list(result.get("messages") or [])
        tool_calls = collector.finalize()
        return AgentTurnResult(
            assistant_message=assistant_message,
            tool_calls=tool_calls,
            raw_messages=raw_messages,
            runtime="hermes",
        )


class EmbeddedHermesRuntimeService:
    def __init__(self, db: Database, settings: Settings, toolbox: DeviceToolbox) -> None:
        self.db = db
        self.settings = settings
        self.toolbox = toolbox
        self._impl: RuntimeProtocol = DevHermesRuntime(db, settings, toolbox)
        self._dev_impl = self._impl
        self._hermes_impl = HermesEmbeddedRuntime(db, settings, toolbox)
        self._last_runtime = "dev"
        self._last_reason = "Initialized with development runtime"

    async def run_turn(
        self,
        session_id: str,
        message: str,
        history: list[dict[str, Any]],
        stream_callback: StreamCallback | None = None,
        tool_event_callback: ToolEventCallback | None = None,
    ) -> AgentTurnResult:
        configured, reason = self._hermes_impl.is_configured()
        if configured:
            try:
                result = await self._hermes_impl.run_turn(
                    session_id,
                    message,
                    history,
                    stream_callback=stream_callback,
                    tool_event_callback=tool_event_callback,
                )
                self._last_runtime = "hermes"
                self._last_reason = f"Using Hermes model {self.settings.hermes_model}"
                return result
            except Exception as exc:
                logger.exception("Hermes runtime failed, falling back to dev runtime: %s", exc)
                self._last_runtime = "dev"
                self._last_reason = f"Hermes fallback: {exc}"
                return await self._dev_impl.run_turn(
                    session_id,
                    message,
                    history,
                    stream_callback=stream_callback,
                    tool_event_callback=tool_event_callback,
                )

        self._last_runtime = "dev"
        self._last_reason = reason
        return await self._dev_impl.run_turn(
            session_id,
            message,
            history,
            stream_callback=stream_callback,
            tool_event_callback=tool_event_callback,
        )

    def get_status(self) -> dict[str, Any]:
        configured, reason = self._hermes_impl.is_configured()
        return {
            "active_runtime": self._last_runtime,
            "hermes_configured": configured,
            "hermes_model": self.settings.hermes_model or None,
            "hermes_provider": self.settings.hermes_provider or ("custom" if self.settings.hermes_base_url else "auto"),
            "hermes_base_url": self.settings.hermes_base_url or None,
            "hermes_api_mode": self.settings.hermes_api_mode or None,
            "reason": self._last_reason if self._last_reason else reason,
        }
