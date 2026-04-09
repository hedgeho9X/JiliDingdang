# “叽里咕噜” 面包机 AI 助手 - 主计划

> 小红书黑客松 2026 · 更新于 2026-04-09
>
> 当前硬件：`RDK-X5` + `USB 摄像头` + `MY-638 热敏打印机`

## 当前结论

- `RDK-X5` 是唯一主脑
- 主服务是运行在 `RDK-X5` 上的 `FastAPI`
- Agent Core 是嵌入式 `Hermes`
- 摄像头由 `RDK-X5` 本地 USB 直连
- 打印机由 `RDK-X5` 直接驱动
- 手机通过局域网浏览器访问 `RDK-X5` 上的 Web / PWA
- 语音暂缓，不进入当前 MVP 主链路
- 不再保留 `xiaozhi` 作为当前方案或 fallback

## 核心定位

**一台住着强执行 Agent 的面包机。**

- 对外是一个可访问的设备盒子
- 对内是一个强执行 coding agent
- 能操作 shell / browser / python / 文件 / Web
- 能控制摄像头、打印机、timeline、cron、设备状态

## 当前架构

```text
                     ┌──────────────────────────────────────┐
                     │          RDK-X5 (主脑)               │
                     │                                      │
 USB Camera ───────▶ │ FastAPI Server :8080                │
                     │   ├─ REST / WS APIs                 │
                     │   ├─ Embedded Hermes Runtime        │
                     │   ├─ Camera Service                │
                     │   ├─ Timeline Pipeline             │
                     │   ├─ Printer Bridge               │
                     │   ├─ Cron Scheduler               │
                     │   └─ SQLite                       │
                     └───────────────┬────────────────────┘
                                     │ LAN / WiFi
                                     ▼
                           手机浏览器 / Web PWA / Debug Console

                     RDK-X5 ───── USB/Serial ─────▶ MY-638 Printer
```

## 模块总表

| 模块 | 职责 | 被谁调用 | 暴露方式 |
|------|------|----------|----------|
| `FastAPI API Gateway` | 对外统一入口，收口 chat / status / timeline / print / camera | 手机浏览器、Web PWA、Debug Console、内部服务 | HTTP / WS |
| `EmbeddedHermesRuntime` | 运行 agent，对话推理，tool calling | `POST /api/chat`、`POST /api/chat/stream` | Python service |
| `CameraService` | 打开 USB 摄像头、拍照、保存图片 | API、scheduler、Hermes tool | Python service + API |
| `TimelinePipeline` | 消费 capture，生成 observations / timeline entries | scheduler、API | Python service + API |
| `PrinterBridge` | 统一打印抽象，驱动热敏打印机 | API、Hermes tool | Python service + API |
| `CronScheduler` | 定时触发采样 / agent / maintenance 任务 | FastAPI lifespan、API | Python service |
| `SQLite Store` | session / message / tool trace / timeline / print log 真源 | 全模块 | DB |
| `Web PWA` | 手机端聊天、看板、timeline、状态查看 | 手机浏览器 | HTTP 静态站点 |
| `Debug Console` | 调试 chat / trace / timeline / print log | 开发者浏览器 | HTTP 静态站点 |

## 关键决策

| 决策点 | 选择 |
|--------|------|
| 主脑 | `RDK-X5` |
| 主服务 | `FastAPI` |
| Agent Core | 嵌入式 `Hermes` |
| 摄像头 | `RDK-X5` 本地 USB |
| 打印机 | `RDK-X5` 直连 |
| 客户端 | 手机浏览器 LAN 访问 |
| 语音 | 暂缓 |
| iOS | 不做 |

## 三条执行线

- `plans/camera.md`
- `plans/printer.md`
- `plans/agent-pwa.md`

除了这三条执行线，不再维护旧的 `server/web/ios` 分拆计划。

## 优先级

```text
P0: Camera
P1: Printer
P2: Agent + PWA
P3: Voice
```

这里的含义不是功能价值高低，而是施工顺序：

- 先让设备能稳定看到世界
- 再让设备能稳定输出结果
- 再把 agent 和手机端入口完整打通

## 当前可立即并行的工作

### 1. Camera

- 实现 `CameraService`
- OpenCV 打开 `/dev/video0`
- 手动拍照 + 定时采样
- 图片落盘
- 注册 `timeline_captures`
- 接入现有 timeline pipeline
- 改造 `device_capture_photo`

### 2. Printer

- 实现 `PrinterBridge`
- 实现 `DirectSerialPrinter`
- 支持 text print
- 补 print logs / status
- 改造 `device_print_text`
- 预留后续 image / png print

### 3. Agent + PWA

- 确保 `HermesEmbeddedRuntime` 在 `RDK-X5` 正常运行
- 验证 `chat -> Hermes -> tool calling -> device bridge`
- 确保 FastAPI 监听 `0.0.0.0:8080`
- 手机同局域网访问 `http://<rdk-ip>:8080`
- 跑通 Web PWA 和 Debug Console

## 模块调用关系

### 1. 聊天主链路

```text
Phone Web/PWA
  -> POST /api/chat
  -> FastAPI Chat Handler
  -> EmbeddedHermesRuntime
  -> tool calls
     -> device_capture_photo
     -> device_get_timeline
     -> device_get_status
     -> device_print_text
  -> SQLite(messages/tool_calls)
  -> response to phone
```

### 2. 摄像头与时间线链路

```text
CameraService
  -> capture jpeg file
  -> register timeline_captures
  -> TimelinePipeline batches
  -> observations
  -> timeline_entries
  -> Web / Hermes consume results
```

### 3. 打印链路

```text
Phone / Hermes
  -> device_print_text or POST /api/device/printer/print-text
  -> PrinterBridge
  -> DirectSerialPrinter
  -> MY-638
  -> SQLite(print_logs)
```

## Agent 可调用的设备能力

当前必须可被 Hermes 调用的 bridge tools：

- `device_capture_photo`
  - 输入：可选 `reason` / `source`
  - 输出：`captured`, `storage_path`, `captured_at`, `capture_id`
- `device_get_timeline`
  - 输入：可选 `date`
  - 输出：`entries`, `counts`
- `device_get_status`
  - 输入：无
  - 输出：`camera`, `printer`, `timeline`, `runtime`, `scheduler`
- `device_print_text`
  - 输入：`text`
  - 输出：`printed`, `print_log`, `backend`

## 验收标准

1. 手机浏览器能在局域网访问 Web UI
2. USB 摄像头能采集图像并进入 timeline
3. Hermes 能调用 `device_capture_photo` / `device_get_timeline` / `device_get_status`
4. 打印机能由 `RDK-X5` 直接驱动打印文本
5. Debug Console 能看到 chat / tool trace / timeline / print logs
