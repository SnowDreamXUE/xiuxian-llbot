# OneBot 11 原生按钮桥接

OneBotButtonBridge 是一个可独立安装的 LLBot 插件，用于补全 LLBot OneBot 11 的 QQ 原生内联按钮能力。它将群消息中的原生键盘数据恢复为 `keyboard` 消息段，并通过 `click_inline_keyboard_button` 扩展 action 触发回调按钮。接入同一 LLBot 实例的 OneBot 11 客户端即可使用。

## 安装

1. 确认 LLBot 已安装并启用 OneBot 11 和 NTQQ 协议插件。依赖版本范围分别为 `^1.2.0` 和 `^1.1.6`。完整依赖声明见 [package.json](package.json)。
2. 下载正式版插件 ZIP，通过 LLBot WebUI 的「插件 → 本地安装」上传并启用「OneBot 11 原生按钮桥接」。从源码打包时，将 `package.json`、`index.js`、`keyboard.js` 和 `protobuf.js` 放在 ZIP 根目录。 [下载 v1.0.0](https://github.com/SnowDreamXUE/xiuxian-llbot/releases/tag/OneBotButtonBridge-v1.0.0)
3. 在要使用的 OneBot 11 WebSocket 连接上将消息格式设为「数组」。

## 接收按钮

插件处理 `message_type` 为 `group` 且 `post_type` 为 `message` 或 `message_sent` 的数组消息。以下是包含回调按钮的 OneBot 事件节选，示例值为虚构数据。

```json
{
  "post_type": "message",
  "message_type": "group",
  "group_id": 100000001,
  "message_seq": 12345,
  "message": [
    {
      "type": "keyboard",
      "data": {
        "bot_appid": "100000002",
        "rows": [
          {
            "buttons": [
              {
                "id": "confirm",
                "render_data": { "label": "确认" },
                "action": {
                  "type": 1,
                  "permission": { "type": 2 },
                  "data": "example-confirm"
                }
              }
            ]
          }
        ]
      }
    }
  ]
}
```

`keyboard` 段可能包含空的 `rows`。客户端可遍历 `data.rows[].buttons[]` 获取按钮。点击接口处理 `action.type` 为 `1` 的原生回调按钮，并检查当前登录的 QQ 是否符合按钮权限。

## 点击回调按钮

在插件所在 LLBot 实例的 OneBot 11 WebSocket 上调用 `click_inline_keyboard_button`。

| 参数 | 是否必填 | 说明 |
| --- | --- | --- |
| `group_id` | 是 | 来源事件的群号，接受正整数或十进制数字字符串 |
| `message_seq` | 是 | 来源事件的消息序号，接受正整数或十进制数字字符串，兼容别名 `msg_seq`，两者同时有值时优先使用 `message_seq` |
| `button_id` | 是 | `buttons[].id`，非空字符串 |
| `bot_appid` | 否 | `keyboard.data.bot_appid`，接受正整数或十进制数字字符串，用于缩小匹配范围 |
| `callback_data` | 否 | `buttons[].action.data`，可为空字符串，传入时须与原始值完全一致 |

数字形式的 ID 必须在 JavaScript 安全整数范围内。较大的 ID 请以十进制字符串传入，最大值为 `uint64` 上限。

插件使用当前 QQ、群号和消息序号查找内存中的原始按钮。缓存最多保留 300 条键盘消息，点击时只接受消息时间距今不超过 10 分钟的记录。请求参数必须匹配到唯一按钮，实际发往 QQ 的应用 ID 和回调数据取自原始按钮。权限类型 `0` 校验指定用户，`1` 校验群主或管理员，`2` 允许所有用户。同一条消息同时只处理一个点击请求。

```json
{
  "action": "click_inline_keyboard_button",
  "params": {
    "group_id": 100000001,
    "message_seq": 12345,
    "button_id": "confirm",
    "bot_appid": "100000002",
    "callback_data": "example-confirm"
  },
  "echo": "button-click-1"
}
```

### 响应

收到并解析 QQ 的点击响应后，插件在 OneBot 响应的 `data` 中返回下列字段。

| 字段 | 说明 |
| --- | --- |
| `result` | QQ 返回的结果码，字段缺省时为 `0` |
| `errMsg` | QQ 返回的错误文本，字段缺省时为空字符串 |
| `promptText` | QQ 返回的提示文本，字段缺省时为空字符串 |
| `status`、`promptType`、`promptIcon` | 兼容字段，当前均返回 `0` |

以下示例展示 `data` 的结构。

```json
{
  "result": 0,
  "errMsg": "",
  "promptText": "",
  "status": 0,
  "promptType": 0,
  "promptIcon": 0
}
```

具体操作结果以发送按钮的应用约定及其后续回执为准。

## 常见问题

| 现象 | 检查项 |
| --- | --- |
| 群消息中没有 `keyboard` 段 | 检查插件是否启用、连接是否使用数组格式，以及原始群消息是否带 QQ 原生内联键盘 |
| 提示找不到近期按钮消息 | 等待或重新获取一条带按钮的新消息，使用同一 LLBot 实例和登录 QQ，并核对 `group_id` 和 `message_seq` |
| 提示未匹配到唯一按钮 | 核对按钮 ID，必要时带上事件中的 `bot_appid` 和 `callback_data` |
| 提示权限不足 | 核对当前登录 QQ 是否在指定用户列表内，或是否具备按钮要求的群管理角色 |
| 提示已有点击请求正在处理 | 等待该消息上一次请求返回 |

## 本地回归

在源码仓库的 `OneBotButtonBridge` 目录执行 `npm test`。离线测试需要 Node.js 22.15 或更新的 LTS 版本，使用模拟的 LLBot 服务和合成消息。
