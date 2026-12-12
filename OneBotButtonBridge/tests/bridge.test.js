import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import test from 'node:test'
import { concatBytes, encodeStringField, encodeUintField, encodeVarint } from '../protobuf.js'

const serviceModules = new Map([
  ['@luckylillia-dev/plugin-onebot11/api', `
    export const encodeCQCode = ({ type }) => '[' + type + ']'
  `],
  ['@luckylillia-dev/plugin-nt-protocol/api', `
    export const GroupMemberRole = { Admin: 1, Owner: 2 }
    export const Msg = { Message: { decode: (bytes) => JSON.parse(bytes.toString()) } }
    export const Oidb = { Base: { encode: ({ body }) => body, decode: () => ({ errorCode: 0 }) } }
  `],
])

const serviceMocks = registerHooks({
  resolve(specifier, context, nextResolve) {
    const source = serviceModules.get(specifier)
    if (source) return { url: `data:text/javascript,${encodeURIComponent(source)}`, shortCircuit: true }
    return nextResolve(specifier, context)
  },
})
const { apply } = await import('../index.js')
serviceMocks.deregister()

const clickParams = { group_id: 100000001, message_seq: 12345, button_id: 'confirm' }
const responseBody = concatBytes(encodeUintField(3, 2), encodeStringField(4, '已收到'))
const response = { pb: Buffer.from(bytesField(4, responseBody)).toString('hex') }

function bytesField(number, bytes) {
  return concatBytes(encodeVarint((number << 3) | 2), encodeVarint(bytes.length), bytes)
}

function buttonEvent({
  permissionType = 2,
  specifiedUser = '100000004',
  actionType = 1,
  callbackData = 'example-confirm',
  includeRows = true,
  time = Math.floor(Date.now() / 1000),
} = {}) {
  const permission = concatBytes(encodeUintField(1, permissionType), encodeStringField(3, specifiedUser))
  const action = concatBytes(
    encodeUintField(1, actionType),
    bytesField(2, permission),
    encodeStringField(5, callbackData),
  )
  const render = encodeStringField(1, '确认')
  const button = concatBytes(encodeStringField(1, 'confirm'), bytesField(2, render), bytesField(3, action))
  const rows = includeRows ? bytesField(1, bytesField(1, button)) : new Uint8Array()
  const keyboard = concatBytes(rows, encodeUintField(2, 100000002))
  const commonElem = { businessType: 1, serviceType: 46, pbElem: Array.from(bytesField(1, keyboard)) }
  const raw = { body: { richText: { elems: [{ commonElem }] } } }
  return {
    post_type: 'message',
    message_type: 'group',
    self_id: 100000003,
    group_id: clickParams.group_id,
    message_seq: clickParams.message_seq,
    time,
    message: [{ type: 'text', data: { text: '示例' } }],
    raw_pb: Buffer.from(JSON.stringify(raw)).toString('hex'),
  }
}

function setup({ role, sendPB = async () => response } = {}) {
  let transform
  let click
  apply({
    logger: () => ({ warn: (message, error) => assert.fail(`${message}: ${error}`) }),
    effect: (register) => register(),
    onebot: {
      registerEventTransform: (handler) => { transform = handler },
      registerAction: (name, handler) => {
        assert.equal(name, 'click_inline_keyboard_button')
        click = handler
      },
    },
    qqProtocol: { selfInfo: { uin: '100000003', online: true }, sendPB },
    ntGroupApi: { getGroupMemberByUin: async () => ({ role }) },
  })
  return { transform, click }
}

test('恢复群事件中的键盘并保留空键盘的结构', () => {
  const { transform } = setup()
  const event = buttonEvent()
  transform(event)
  assert.deepEqual(event.message.map(({ type }) => type), ['text', 'keyboard'])
  const keyboard = event.message[1].data
  const [button] = keyboard.rows[0].buttons
  assert.equal(keyboard.bot_appid, '100000002')
  assert.equal(button.id, 'confirm')
  assert.equal(button.render_data.label, '确认')
  assert.equal(button.action.data, 'example-confirm')

  const empty = buttonEvent({ includeRows: false })
  transform(empty)
  assert.deepEqual(empty.message[1].data.rows, [])

  const privateMessage = { ...buttonEvent(), message_type: 'private' }
  transform(privateMessage)
  assert.equal(privateMessage.message.length, 1)
})

test('接受消息序号别名、数字应用 ID 和空回调数据', async () => {
  const { transform, click } = setup()
  transform(buttonEvent({ callbackData: '' }))
  const { message_seq, ...params } = clickParams
  const result = await click({ ...params, msg_seq: message_seq, bot_appid: 100000002, callback_data: '' })
  assert.deepEqual(result, {
    result: 2,
    errMsg: '',
    status: 0,
    promptText: '已收到',
    promptType: 0,
    promptIcon: 0,
  })
  await assert.rejects(click({ ...clickParams, callback_data: 'different' }), /未匹配到唯一原始按钮/)
})

test('拒绝无效的参数并指出具体字段', async () => {
  const { click } = setup()
  await assert.rejects(click(null), /参数必须是对象/)
  await assert.rejects(click({ ...clickParams, group_id: '0' }), /group_id 必须是正整数/)
  await assert.rejects(
    click({ ...clickParams, message_seq: 0, msg_seq: clickParams.message_seq }),
    /message_seq 必须是正整数/,
  )
  await assert.rejects(click({ ...clickParams, button_id: '' }), /button_id 不能为空/)
  await assert.rejects(click({ ...clickParams, bot_appid: [] }), /bot_appid 必须是正整数/)
  await assert.rejects(click({ ...clickParams, callback_data: 42 }), /callback_data 必须是字符串/)
})

test('点击前校验按钮类型和当前账号权限', async () => {
  const { transform, click } = setup()
  transform(buttonEvent({ actionType: 2 }))
  await assert.rejects(click(clickParams), /只支持原生回调按钮/)
  transform(buttonEvent({ permissionType: 0 }))
  await assert.rejects(click(clickParams), /未授权给当前挂载 QQ/)
  transform(buttonEvent({ permissionType: 0, specifiedUser: '100000003' }))
  await click(clickParams)
  transform(buttonEvent({ permissionType: 1 }))
  await assert.rejects(click(clickParams), /仅允许群管理操作/)

  const admin = setup({ role: 1 })
  admin.transform(buttonEvent({ permissionType: 1 }))
  await admin.click(clickParams)
})

test('拒绝过期消息上的点击', async () => {
  const { transform, click } = setup()
  transform(buttonEvent({ time: Math.floor(Date.now() / 1000) - 601 }))
  await assert.rejects(click(clickParams), /没有找到该群序号对应的近期原生按钮消息/)
})

test('拒绝同一条消息的并发点击，返回后可发起新请求', async () => {
  const started = Promise.withResolvers()
  const pending = Promise.withResolvers()
  const { transform, click } = setup({ sendPB: () => {
    started.resolve()
    return pending.promise
  } })
  transform(buttonEvent())
  const first = click(clickParams)
  await started.promise
  try {
    await assert.rejects(click(clickParams), /已有点击请求正在处理/)
  } finally {
    pending.resolve(response)
    await first
  }
  await click(clickParams)
})
