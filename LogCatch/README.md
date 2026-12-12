# LogCatch

独立运行的 OneBot v11 群聊/私聊事件采集器。它通过 LLBot 的正向 WebSocket 连接接收并保存配置的 `group_id` 对应群聊事件，以及默认开启的私聊消息事件，不发送任何消息，也不需要导入本仓库其他子项目的代码。LLBot 启用原生按钮桥接插件并使用数组消息格式时，群消息中的 `keyboard` 段会随事件保存。 [OneBotButtonBridge](../OneBotButtonBridge/README.md)

核心代码按功能拆分在 `app/`：配置校验、消息解析、LLBot 连接、日志与验证码样本存储、事件路由各自独立。`run.py` 仍作为启动入口。

## 安装与启动

在 PowerShell 中运行：

```powershell
cd LogCatch
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
Copy-Item config.example.json config.json
```

编辑 `config.json`：

- `ws_url`：LLBot OneBot v11 正向 WebSocket 地址，例如 `ws://127.0.0.1:3001`
- `access_token`：LLBot 配置了访问令牌时填写相同令牌，否则留空
- `group_id`：要采集的群号
- `private_capture_enabled`：是否采集私聊消息事件，默认 `true`
- `output_dir`：聊天事件保存目录，默认 `LogCatch/log`
- `captcha_capture_enabled`：是否采集验证码图片和精简元数据，默认 `true`
- `captcha_output_dir`：验证码样本目录，默认 `LogCatch/log/captcha`
- `captcha_download_timeout`：验证码图片下载超时秒数，默认 `20`
- `reconnect_initial_seconds`、`reconnect_max_seconds`：断线重连间隔，默认从 5 秒开始指数退避，最多 60 秒
- `log_backup_days`：聊天日志保留天数，默认 `30`

启动：

```powershell
.venv\Scripts\python run.py
```

按 `Ctrl+C` 停止。LLBot 需要已启动 OneBot v11 正向 WebSocket 服务，并且该连接能够收到目标群和私聊的事件。LogCatch 建立的是不带订阅参数的正向 WebSocket，不会自行筛选事件类型；若 LLBot 侧关闭了私聊消息上报或按消息类型做了过滤，需要先在 LLBot 配置中放开，否则私聊事件不会到达。

## 保存格式

程序按天追加到 `log/group_<群号>/YYYY-MM-DD.jsonl`；私聊消息按对方 QQ 号追加到 `log/private_<QQ号>/YYYY-MM-DD.jsonl`。每行是一条 JSON 记录，包含本地接收时间 `captured_at` 和 OneBot 原始事件 `event`，两种来源的记录结构完全一致，旧版群聊日志无需迁移即可继续读取。事件对象会原样保留消息文本、消息段、发送者、消息 ID、时间及平台附加字段；图片、语音等内容按 LLBot 推送的消息段数据保存，不会另行下载媒体文件（验证码样本除外，见下）。

聊天日志跨天自动切换文件；启动和跨天时自动删除超过 `log_backup_days` 的旧日志。

OneBot v11 的私聊事件本身没有 `group_id`，日志中不会伪造该字段；对话对象可从事件顶层的 `user_id`（以及 `sender.user_id`）和 `private_<QQ号>` 目录名获得。私聊与群聊共用同一套消息解析、验证码识别和样本去重逻辑。

## 验证码样本采集

启用 `captcha_capture_enabled` 后，程序会根据 LLBot 的 `markdown` 和 `inline_keyboard` 消息段识别验证码，立即下载图片，并在 `captcha_output_dir/YYYY-MM-DD/` 下生成同名 JSON 元数据。元数据只包含图片文件、题目、目标序号、候选按钮文字、来源消息 ID 和预留的 `label` 字段，不包含完整原始事件，也不记录验证成功或失败结果；完整事件仍在上面对应的群聊或私聊 JSONL 中保存。图片下载失败时仍会保存元数据和原始图片 URL，方便后续处理。

示例元数据：

```json
{
  "sample_id": "20261021_153012_123456",
  "captured_at": "2026-10-21T15:30:12.123+08:00",
  "image_file": "captcha_20261021_153012_123456.jpg",
  "image_url": "https://...",
  "question": "请点击图中第 2 个表情",
  "target_index": 2,
  "options": ["😀", "😎", "😺"],
  "source_message_id": 123456,
  "source_message_seq": 789012,
  "label": null
}
```

`label` 可在后续人工标注时填写正确的候选按钮文字或序号。

## 其他说明

采集从程序连接后开始，不会请求或补拉启动前的历史消息。网络断开期间能否补收到事件取决于 LLBot 服务端是否重放。配置文件含群号和访问令牌，聊天记录也可能含个人信息，请妥善保管；`config.json` 和 `log/` 已被 `.gitignore` 忽略，不会提交到仓库。
