# Camera Plan

## 目标

让 `RDK-X5` 本地 USB 摄像头成为稳定的时间线输入源。

## 范围

- `CameraService`
- OpenCV 打开 `/dev/video0`
- 手动拍照
- 定时采样
- 图片落盘
- capture 注册
- timeline pipeline 接入
- `device_capture_photo` tool

## 模块拆分

### 1. `CameraService`

职责：

- 管理摄像头设备生命周期
- 打开 / 关闭 `/dev/video0`
- 执行单次抓拍
- 返回 ready / error 状态

被谁调用：

- `POST /api/device/camera/capture`
- `GET /api/device/camera/status`
- `device_capture_photo`
- 采样 scheduler

输出：

- 原始图像文件路径
- 分辨率
- 拍摄时间
- 设备状态

### 2. `CaptureStore`

职责：

- 生成图片文件名
- 存储 JPEG 到本地目录
- 为 timeline capture 提供标准化路径

被谁调用：

- `CameraService`

输出：

- `storage_path`
- `mime_type`
- `width`
- `height`

### 3. `TimelineCaptureRegistrar`

职责：

- 将拍摄结果写入 `timeline_captures`
- 统一补齐 `source_type` / `source_meta`

被谁调用：

- `CameraService`
- 手动拍照 API
- Hermes tool

输出：

- `capture_id`
- capture row

### 4. `CaptureScheduler`

职责：

- 按固定周期触发采样
- 为 timeline pipeline 持续供图

被谁调用：

- FastAPI lifespan
- cron / maintenance 逻辑

### 5. `device_capture_photo`

职责：

- 让 Hermes 以 tool 形式触发单次拍照

被谁调用：

- `EmbeddedHermesRuntime`

建议入参：

```json
{
  "reason": "optional string",
  "source": "agent"
}
```

建议出参：

```json
{
  "captured": true,
  "capture_id": 123,
  "storage_path": "/abs/path/to/file.jpg",
  "captured_at": "2026-04-09T12:34:56Z",
  "width": 1280,
  "height": 720
}
```

## 不做

- 远端摄像头上传
- 语音视觉联动
- 多摄像头切换

## 关键接口

- `POST /api/device/camera/capture`
- `GET /api/device/camera/status`
- `device_capture_photo`

### `POST /api/device/camera/capture`

用途：

- 手动抓拍一张图

调用方：

- Debug Console
- 后续可供 Web 按钮直接调用
- 内部调试脚本

返回：

- capture 记录

### `GET /api/device/camera/status`

用途：

- 返回 camera ready / last error / last capture

调用方：

- Web PWA
- Debug Console
- `device_get_status`

## 实现顺序

1. 打通 `/dev/video0` 读取
2. 单次拍照并保存 JPEG
3. 落 timeline capture 记录
4. 接定时采样
5. 接 timeline pipeline
6. Hermes tool 接入

## 与其他模块的关系

```text
CameraService
  -> CaptureStore
  -> TimelineCaptureRegistrar
  -> SQLite.timeline_captures
  -> TimelinePipeline
  -> device_get_status / Web status page
```

## 落库

- `timeline_captures`
  - 必须写 `storage_path`
  - 必须写 `captured_at`
  - 必须写 `source_type=camera_service` 或 `agent_capture`

## 失败处理

- 摄像头打不开时，状态页必须看到具体错误
- 单次抓拍失败时，API 返回失败，不写脏数据
- 定时采样失败时，不能拖垮整个 FastAPI 进程

## 验收

- 能返回 camera ready / not ready 状态
- 能手动拍到一张图
- 图像能落盘
- 图像能进入 `timeline_captures`
- timeline pipeline 能消费这些图像
