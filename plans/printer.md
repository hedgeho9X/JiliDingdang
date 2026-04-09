# Printer Plan

## 目标

让 `RDK-X5` 直接驱动 `MY-638` 热敏打印机，形成稳定打印输出链路。

## 范围

- `PrinterBridge`
- `DirectSerialPrinter`
- 直连串口初始化
- text print
- print logs
- printer status
- `device_print_text`

## 模块拆分

### 1. `PrinterBridge`

职责：

- 作为统一打印抽象
- 屏蔽具体串口细节
- 提供 text / image / png 的统一入口

被谁调用：

- `POST /api/device/printer/print-text`
- 未来的 image print API
- `device_print_text`

### 2. `DirectSerialPrinter`

职责：

- 打开串口设备
- 下发 ESC/POS 或打印机需要的字节流
- 返回成功 / 失败 / 错误原因

被谁调用：

- `PrinterBridge`

### 3. `PrintLogService`

职责：

- 将每次打印写入 `print_logs`
- 记录文本、状态、时间、错误

被谁调用：

- `PrinterBridge`
- API handlers
- Hermes tool path

### 4. `PrinterStatusProvider`

职责：

- 统一提供 printer ready / port / last error / print_log_count

被谁调用：

- `GET /api/device/printer/status`
- `GET /api/status`
- Web 页面
- `device_get_status`

### 5. `device_print_text`

职责：

- 让 Hermes 直接打印一段文本

被谁调用：

- `EmbeddedHermesRuntime`

建议入参：

```json
{
  "text": "hello world"
}
```

建议出参：

```json
{
  "printed": true,
  "backend": "direct_serial",
  "print_log": {
    "id": 1
  }
}
```

## 不做

- `xiaozhi` 中继
- fallback 方案
- 云端打印转发

## 关键接口

- `POST /api/device/printer/print-text`
- `GET /api/device/printer/status`
- `GET /api/print-logs`
- `device_print_text`

### `POST /api/device/printer/print-text`

用途：

- 从 UI 或脚本直接打印文本

调用方：

- Debug Console
- 调试脚本
- 未来可供 Web 按钮直接使用

请求：

```json
{
  "text": "你好，叽里咕噜"
}
```

### `GET /api/device/printer/status`

用途：

- 查看打印机是否在线、当前端口、最近错误

调用方：

- Web PWA
- Debug Console
- `device_get_status`

## 实现顺序

1. 确认 RDK 串口设备路径
2. 建 `PrinterBridge` 抽象
3. 实现 `DirectSerialPrinter`
4. 打通 text print
5. 写 `print_logs`
6. 暴露 printer status
7. 后续补 image / png print

## 与其他模块的关系

```text
device_print_text / print API
  -> PrinterBridge
  -> DirectSerialPrinter
  -> MY-638
  -> PrintLogService
  -> SQLite.print_logs
```

## 落库

- `print_logs`
  - 至少记录 `content`
  - 最好记录 `status`
  - 最好记录 `error_message`
  - 最好记录 `backend`

## 失败处理

- 串口打不开时，status 可见
- 打印失败时，tool result 必须返回明确错误
- 写日志失败不能吞掉实际打印错误

## 验收

- FastAPI 能识别 printer ready / not ready
- 能打印一段文本
- 失败时能给出明确错误
- `print_logs` 可查看
- Hermes tool 可直接触发打印
