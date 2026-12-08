import { readBytesFields, readFields, readStringField, readUintField } from './protobuf.js'

function singleBytes(fields, number) {
  return readBytesFields(fields, number)[0]
}

function decodeKeyboardButton(bytes) {
  const fields = readFields(bytes)
  const renderFields = singleBytes(fields, 2) ? readFields(singleBytes(fields, 2)) : []
  const actionFields = singleBytes(fields, 3) ? readFields(singleBytes(fields, 3)) : []
  const permissionBytes = singleBytes(actionFields, 2)
  const permissionFields = permissionBytes ? readFields(permissionBytes) : []

  return {
    id: readStringField(fields, 1),
    render_data: {
      label: readStringField(renderFields, 1),
      visited_label: readStringField(renderFields, 2),
      style: Number(readUintField(renderFields, 3) ?? 0n),
    },
    action: {
      type: Number(readUintField(actionFields, 1) ?? 0n),
      permission: {
        type: Number(readUintField(permissionFields, 1) ?? 0n),
        specify_role_ids: readBytesFields(permissionFields, 2).map((value) => new TextDecoder().decode(value)),
        specify_user_ids: readBytesFields(permissionFields, 3).map((value) => new TextDecoder().decode(value)),
      },
      click_limit: Number(readUintField(actionFields, 3) ?? 0n),
      unsupport_tips: readStringField(actionFields, 4),
      data: readStringField(actionFields, 5),
      at_bot_show_channel_list: readUintField(actionFields, 6) === 1n,
      reply: readUintField(actionFields, 7) === 1n,
      enter: readUintField(actionFields, 8) === 1n,
      anchor: Number(readUintField(actionFields, 9) ?? 0n),
    },
  }
}

function decodeKeyboardRow(bytes) {
  const fields = readFields(bytes)
  return {
    buttons: readBytesFields(fields, 1).map(decodeKeyboardButton),
  }
}

function decodeKeyboardData(bytes) {
  const fields = readFields(bytes)
  return {
    rows: readBytesFields(fields, 1).map(decodeKeyboardRow),
    bot_appid: String(readUintField(fields, 2) ?? 0n),
  }
}

export function decodeInlineKeyboardExtra(bytes) {
  const fields = readFields(bytes)
  const keyboard = readBytesFields(fields, 1)[0]
  return keyboard ? decodeKeyboardData(keyboard) : null
}

export function decodeInlineKeyboardFromRawMessage(rawMessageBytes, Msg) {
  const message = Msg.Message.decode(rawMessageBytes)
  const elements = message.body?.richText?.elems ?? []
  const keyboards = []

  for (const element of elements) {
    const common = element.commonElem
    if (!common?.pbElem?.length || common.businessType !== 1) continue
    if (![46, 50, 51].includes(common.serviceType)) continue
    const keyboard = decodeInlineKeyboardExtra(common.pbElem)
    if (keyboard) keyboards.push(keyboard)
  }

  return keyboards
}

export function toOneBotKeyboard(keyboard) {
  return { type: 'keyboard', data: keyboard }
}
