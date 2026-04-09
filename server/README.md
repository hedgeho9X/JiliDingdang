# Server Runtime

## 启动

在仓库根目录启动：

```bash
uv sync
uv run uvicorn server.app.main:app --host 0.0.0.0 --port 8080 --reload
```

默认地址：

- `http://127.0.0.1:8080/`
- `http://127.0.0.1:8080/console`

如果你已经 `cd server`，则改用：

```bash
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

## 当前能力

- `POST /api/chat`
- `GET /api/sessions`
- `GET /api/sessions/{id}/messages`
- `GET /api/status`
- `GET /api/dashboard/today`
- `GET /api/timeline/today`
- `GET /api/cron/jobs`
- `POST /api/cron/jobs`
- `PUT /api/cron/jobs/{id}`
- `DELETE /api/cron/jobs/{id}`
- `POST /api/cron/jobs/{id}/trigger`
- `WS /ws/events`

## 当前 runtime 说明

外层已经是 `EmbeddedHermesRuntimeService` 结构，但底层仍是开发态本地 runtime。

当前仓库已经内置一组 hackathon 默认配置：

- `JILIGULU_HERMES_MODEL=Pro/moonshotai/Kimi-K2.5`
- `JILIGULU_HERMES_PROVIDER=custom`
- `JILIGULU_HERMES_BASE_URL=https://api.siliconflow.cn/v1`
- `JILIGULU_HERMES_API_KEY=<hardcoded>`
- `JILIGULU_HERMES_API_MODE=chat_completions`

也就是说，默认启动时就会尝试走 Hermes，不需要再手动 `export`。

如果你要覆盖默认值，再显式设置：

```bash
export JILIGULU_HERMES_MODEL="你的模型名"
export JILIGULU_HERMES_PROVIDER="auto"   # 可选
```

如果你想直接指定 OpenAI 兼容接口，而不是先配 `~/.hermes/config.yaml`，可以直接设置：

```bash
export JILIGULU_HERMES_MODEL="Pro/moonshotai/Kimi-K2.5"
export JILIGULU_HERMES_PROVIDER="custom"
export JILIGULU_HERMES_BASE_URL="https://api.siliconflow.cn/v1"
export JILIGULU_HERMES_API_KEY="你的 SiliconFlow API Key"
export JILIGULU_HERMES_API_MODE="chat_completions"
```

这组参数适用于 SiliconFlow 的 OpenAI 兼容 `/v1/chat/completions` 接口。

如果要强制留在开发态 runtime：

```bash
export JILIGULU_HERMES_FORCE_DEV=1
```

当前可演示：

- `status`
- `timeline`
- `!pwd` / `shell: ls`
- `print 你好`
- cron jobs 创建与手动触发

当前还会额外保存一份 raw runtime transcript 到业务库，用于后续 Hermes 多轮上下文恢复。

后续要替换的主要是 runtime 内核，不需要重写 FastAPI 接口、存储和控制台。
