# Project AGENTS

本文件是当前项目的统一事实说明，供所有参与施工的人和 agent 共享。

## 项目目标

项目名称：`叽里咕噜`

目标是做一个运行在 `RDK-X5` 上的 AI 助手系统：

- 主服务是 `FastAPI`
- Agent Core 是嵌入式 `Hermes`
- Hermes 保留强 coding agent 能力：
  - shell
  - browser
  - python / code execution
  - file tools
  - web tools
- 设备能力由本项目自己的 bridge tools 提供：
  - 打印
  - 拍照
  - 时间线读取
  - cron 管理
  - 设备状态

## 架构总原则

- `RDK-X5` 是主脑
- 对外只暴露 `FastAPI`
- `Hermes` 不直接对外暴露 HTTP / WebSocket
- 不在黑客松期间重写一套新的通用 agent runtime
- timeline analysis service 独立于 Hermes
- SQLite 是 session / message / tool trace / timeline / cron 的真源
- 手机通过局域网浏览器访问 Web / PWA
- 打印机当前按 `RDK-X5` 直连方案实施
- 不再保留 `xiaozhi` 作为当前主方案或 fallback

## Timeline 原则

时间线分析是一条独立后台流水线，不属于对话 agent。

它负责：

- 连续采样
- batch 切分
- observations 生成
- timeline 重算

Hermes 只消费 timeline 结果，不负责持续生产。

## 计划文档组织

统一计划入口：

- `plan.md`

执行线文档：

- `plans/camera.md`
- `plans/printer.md`
- `plans/agent-pwa.md`

当前不再按 `server/web/ios` 目录拆计划，统一压缩为三条主线：

- `camera`
- `printer`
- `agent+pwa`
