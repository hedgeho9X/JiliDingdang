# Agent + PWA Plan

## 目标

让 `Hermes` 与手机局域网 Web / PWA 形成可演示的完整交互闭环。

## 范围

- `EmbeddedHermesRuntime`
- chat API
- tool trace persistence
- `device_capture_photo`
- `device_get_timeline`
- `device_get_status`
- `device_print_text`
- Web PWA
- Debug Console
- 局域网访问

## 模块拆分

### 1. `Chat API`

职责：

- 接收用户消息
- 调用 Hermes
- 保存消息和 tool trace
- 返回同步响应或流式响应

被谁调用：

- Web PWA
- Debug Console
- 手机浏览器

关键接口：

- `POST /api/chat`
- `POST /api/chat/stream`

### 2. `EmbeddedHermesRuntime`

职责：

- 运行对话式 agent
- 管理 tool calling loop
- 暴露设备 bridge tools 给模型

被谁调用：

- `Chat API`
- cron job 执行器

### 3. `DeviceToolRegistry`

职责：

- 统一注册给 Hermes 的工具
- 把 camera / printer / timeline / status 暴露成稳定工具名

被谁调用：

- `EmbeddedHermesRuntime`

当前工具：

- `device_capture_photo`
- `device_get_timeline`
- `device_get_status`
- `device_print_text`
- `device_create_cron_job`

### 4. `SessionStore`

职责：

- 保存 `sessions`
- 保存 `messages`
- 保存 `tool_calls`
- 提供会话回放

被谁调用：

- Chat API
- Web UI
- Debug Console

### 5. `Web PWA`

职责：

- 手机端最小使用入口
- 提供 Today / Chat / Timeline / Reminders

被谁调用：

- 手机浏览器

### 6. `Debug Console`

职责：

- 展示 session / message / tool trace / print logs / timeline

被谁调用：

- 开发者浏览器

## 不做

- iOS 原生
- 语音链路
- 多端同步优化

## 关键接口

- `POST /api/chat`
- `POST /api/chat/stream`
- `GET /api/sessions`
- `GET /api/sessions/{id}/messages`
- `GET /api/status`
- `GET /api/timeline/*`
- `GET /api/print-logs`

### `POST /api/chat`

请求：

```json
{
  "message": "帮我拍一张照，然后打印一句话",
  "session_id": "optional"
}
```

调用链：

```text
POST /api/chat
  -> Chat API
  -> EmbeddedHermesRuntime
  -> DeviceToolRegistry tools
  -> SQLite
```

### `POST /api/chat/stream`

用途：

- 给 PWA / Debug Console 提供流式输出

### `GET /api/status`

用途：

- 提供 runtime / camera / printer / timeline / scheduler 总状态

调用方：

- PWA 首页
- Debug Console

### `GET /api/sessions`

用途：

- 会话列表

调用方：

- Chat 页面
- Debug Console

## 实现顺序

1. 确保 Hermes 在 RDK 正常工作
2. 接通 camera / printer / timeline tools
3. 验证 tool trace 落库
4. FastAPI 监听 `0.0.0.0:8080`
5. 手机浏览器访问 RDK
6. 跑通 Web PWA 和 Debug Console

## 与其他模块的关系

```text
Phone Browser
  -> Web PWA / Debug Console
  -> Chat API
  -> EmbeddedHermesRuntime
  -> DeviceToolRegistry
     -> CameraService
     -> PrinterBridge
     -> Timeline query
     -> Status provider
  -> SQLite
```

## tool trace 约束

- 每次 tool call 必须落库
- 至少保存：
  - `name`
  - `arguments`
  - `status`
  - `result`
  - `created_at`
  - `finished_at`

## 局域网访问约束

- FastAPI 必须监听 `0.0.0.0:8080`
- Web 资源必须由 FastAPI 或同机静态服务暴露
- 手机和 `RDK-X5` 在同一 WiFi 下可直接访问

## 失败处理

- Hermes 不可用时，要能回退到开发态或明确报错
- tool 调用失败时，要在 chat 和 trace 中都可见
- Web 即使某个模块失败，也至少能打开状态页和调试页

## 验收

- Hermes 能完成多步 tool calling
- 聊天中能调用 camera / timeline / printer
- 手机局域网能打开 Web
- Debug Console 能看到会话、消息、tool trace、timeline、print logs
