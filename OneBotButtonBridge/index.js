import { encodeCQCode } from '@luckylillia-dev/plugin-onebot11/api'
import { GroupMemberRole, Oidb, Msg } from '@luckylillia-dev/plugin-nt-protocol/api'
import {
  concatBytes,
  encodeStringField,
  encodeUintField,
  readBytesFields,
  readFields,
  readStringField,
  readUintField,
} from './protobuf.js'
import { decodeInlineKeyboardFromRawMessage, toOneBotKeyboard } from './keyboard.js'

const ACTION_NAME = 'click_inline_keyboard_button'
// 按消息限制缓存条数，点击时按原消息时间判断有效期。
const BUTTON_CACHE_LIMIT = 300
const BUTTON_CACHE_MAX_AGE = 10 * 60 * 1000

export const inject = ['onebot', 'qqProtocol', 'ntGroupApi']

export function apply(ctx) {
  const logger = ctx.logger('onebot-button-bridge')
  const buttonsByMessage = new Map()
  const inFlight = new Set()

  ctx.effect(() => ctx.onebot.registerEventTransform((event) => {
    if (event.post_type !== 'message' && event.post_type !== 'message_sent') return
    if (event.message_type !== 'group' || !Array.isArray(event.message)) return

    try {
      const rawPb = event.raw?.rawPb || event.raw_pb
      if (!rawPb) return
      const keyboards = decodeInlineKeyboardFromRawMessage(Buffer.from(rawPb, 'hex'), Msg)
      if (!keyboards.length) return

      const segments = keyboards.map(toOneBotKeyboard)
      event.message = event.message.filter((segment) => segment?.type !== 'keyboard').concat(segments)
      event.raw_message = event.message.map(encodeCQCode).join('')

      const cacheKey = messageKey(event.self_id, event.group_id, event.message_seq)
      buttonsByMessage.delete(cacheKey)
      buttonsByMessage.set(cacheKey, {
        buttons: keyboards.flatMap((keyboard) =>
          keyboard.rows.flatMap((row) =>
            row.buttons.map((button) => ({ ...button, botAppid: keyboard.bot_appid })),
          ),
        ),
        messageTime: event.time * 1000,
      })
      while (buttonsByMessage.size > BUTTON_CACHE_LIMIT) {
        buttonsByMessage.delete(buttonsByMessage.keys().next().value)
      }
    } catch (error) {
      logger.warn('解析原生按钮段失败', error)
    }
  }))

  ctx.effect(() => ctx.onebot.registerAction(ACTION_NAME, async (params = {}) => {
    if (params === null || typeof params !== 'object' || Array.isArray(params)) {
      throw new Error('按钮点击参数必须是对象')
    }
    const groupId = requirePositiveInteger(params.group_id, 'group_id')
    const messageSeq = requirePositiveInteger(params.message_seq ?? params.msg_seq, 'message_seq')
    const buttonId = params.button_id
    if (typeof buttonId !== 'string') throw new Error('button_id 必须是字符串')
    if (!buttonId) throw new Error('button_id 不能为空')

    const botAppidFilter = params.bot_appid == null
      ? undefined
      : requirePositiveInteger(params.bot_appid, 'bot_appid').toString()
    const callbackDataFilter = params.callback_data
    if (callbackDataFilter != null && typeof callbackDataFilter !== 'string') {
      throw new Error('callback_data 必须是字符串')
    }

    const selfUin = String(ctx.qqProtocol.selfInfo.uin || '')
    if (!selfUin || !ctx.qqProtocol.selfInfo.online) throw new Error('NTQQ 账号尚未登录')
    const key = messageKey(selfUin, groupId, messageSeq)
    const cached = buttonsByMessage.get(key)
    if (!cached || !Number.isFinite(cached.messageTime) || Date.now() - cached.messageTime > BUTTON_CACHE_MAX_AGE) {
      throw new Error('没有找到该群序号对应的近期原生按钮消息，请重新获取带按钮的消息')
    }

    const candidates = cached.buttons.filter((item) =>
      item.id === buttonId &&
      (botAppidFilter === undefined || botAppidFilter === item.botAppid) &&
      (callbackDataFilter == null || callbackDataFilter === item.action.data),
    )
    if (candidates.length !== 1) throw new Error('按钮 ID、应用 ID 或回调数据未匹配到唯一原始按钮')
    const [button] = candidates
    if (Number(button.action?.type) !== 1) {
      throw new Error('该按钮不是回调按钮，当前 action 只支持原生回调按钮')
    }

    const botAppid = requirePositiveInteger(button.botAppid, 'bot_appid')
    await requireButtonPermission(ctx, groupId, button, selfUin)
    if (!ctx.qqProtocol.selfInfo.online || String(ctx.qqProtocol.selfInfo.uin) !== selfUin) {
      throw new Error('NTQQ 登录账号发生变化')
    }

    const callbackData = button.action.data
    const requestBody = encodeClickRequest({
      botAppid,
      messageSeq,
      buttonId,
      callbackData,
      groupId,
    })
    const request = Oidb.Base.encode({
      command: 0x112e,
      subCommand: 1,
      body: Buffer.from(requestBody),
    })
    if (inFlight.has(key)) throw new Error('该消息已有点击请求正在处理')
    inFlight.add(key)
    try {
      const response = await ctx.qqProtocol.sendPB('OidbSvcTrpcTcp.0x112e_1', request)
      const packet = Buffer.from(response.pb, 'hex')
      const envelope = Oidb.Base.decode(packet)
      if (Number(envelope.errorCode) !== 0) {
        throw new Error(envelope.errorMsg || `按钮点击 OIDB 错误 ${envelope.errorCode}`)
      }

      const [body] = readBytesFields(readFields(packet), 4)
      if (!body) throw new Error('QQ 未返回按钮点击响应体')
      return decodeClickResponse(body)
    } finally {
      inFlight.delete(key)
    }
  }))
}

function messageKey(selfId, groupId, messageSeq) {
  return `${selfId}:${groupId}:${messageSeq}`
}

function requirePositiveInteger(value, field) {
  if ((typeof value !== 'string' && !Number.isSafeInteger(value)) || !/^[1-9]\d{0,19}$/.test(String(value))) {
    throw new Error(`${field} 必须是正整数`)
  }
  const number = BigInt(value)
  if (number > 0xffffffffffffffffn) throw new Error(`${field} 超出 uint64 范围`)
  return number
}

async function requireButtonPermission(ctx, groupId, button, selfUin) {
  const permission = button.action?.permission ?? {}
  const permissionType = Number(permission.type ?? 0)
  if (permissionType === 0) {
    const allowed = (permission.specify_user_ids ?? []).map(String)
    if (!allowed.includes(selfUin)) throw new Error('该按钮未授权给当前挂载 QQ')
    return
  }
  if (permissionType === 2) return
  if (permissionType === 1) {
    const member = await ctx.ntGroupApi.getGroupMemberByUin(Number(groupId), Number(selfUin), false)
    if (![GroupMemberRole.Admin, GroupMemberRole.Owner].includes(member?.role)) {
      throw new Error('该按钮仅允许群管理操作，当前挂载 QQ 不是群管理')
    }
    return
  }
  throw new Error(`当前不支持此按钮权限类型：${permissionType}`)
}

function encodeClickRequest({ botAppid, messageSeq, buttonId, callbackData, groupId }) {
  return concatBytes(
    encodeUintField(3, botAppid),
    encodeUintField(4, messageSeq),
    encodeStringField(5, buttonId),
    encodeStringField(6, callbackData),
    encodeUintField(7, 0),
    encodeUintField(8, groupId),
    encodeUintField(9, 1),
  )
}

function decodeClickResponse(bytes) {
  const fields = readFields(bytes ?? new Uint8Array())
  return {
    result: Number(readUintField(fields, 3) ?? 0n),
    errMsg: readStringField(fields, 5),
    status: 0,
    promptText: readStringField(fields, 4),
    promptType: 0,
    promptIcon: 0,
  }
}
