# OneBot 11 原生按钮桥接

通过 LLBot WebUI 的「插件 → 本地安装」上传本项目 ZIP，并启用 **OneBot 11 原生按钮桥接**。插件使用 OneBot 11 v1.2.0 和 NTQQ 协议插件 v1.1.6 的扩展接口，版本范围见 package.json。

在 OneBot WebSocket 的连接设置中使用数组消息格式。LogCatch 会完整保存群事件中的 `keyboard` 段及其按钮字段。

插件把 `click_inline_keyboard_button` 注册到现有 OneBot 11 连接。调用需要 `group_id`、`msg_seq`（也接受 `message_seq`）和 `button_id`。可选的 `bot_appid` 和 `callback_data` 用于匹配原始按钮。插件从最近 10 分钟的群消息中查找原始按钮，并检查按钮类型及挂载账号权限。

插件沿用 SnowLuma 的响应方式。收到 QQ 的点击响应后，在 OneBot 的 `data` 中返回原始 `result`、`errMsg` 和 `promptText`。实测秘域按钮在返回 `result=2` 时也能完成地区选择，LogCatch 记录的备药面板包含三个已选地区。以群内业务回执确认操作结果。
