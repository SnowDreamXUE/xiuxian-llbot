function readVarint(bytes, state) {
  let value = 0n
  let shift = 0n
  while (state.offset < bytes.length) {
    const byte = bytes[state.offset++]
    value |= BigInt(byte & 0x7f) << shift
    if ((byte & 0x80) === 0) return value
    shift += 7n
    if (shift > 70n) throw new Error('Protobuf varint 过长')
  }
  throw new Error('Protobuf varint 不完整')
}

export function readFields(input) {
  const bytes = input instanceof Uint8Array ? input : new Uint8Array(input)
  const state = { offset: 0 }
  const fields = []

  while (state.offset < bytes.length) {
    const tag = Number(readVarint(bytes, state))
    const number = tag >>> 3
    const wire = tag & 7
    if (number === 0) throw new Error('Protobuf 字段号无效')

    if (wire === 0) {
      fields.push({ number, wire, value: readVarint(bytes, state) })
    } else if (wire === 1 || wire === 5) {
      const size = wire === 1 ? 8 : 4
      if (state.offset + size > bytes.length) throw new Error('Protobuf 固定长度字段不完整')
      fields.push({ number, wire, value: bytes.slice(state.offset, state.offset + size) })
      state.offset += size
    } else if (wire === 2) {
      const size = Number(readVarint(bytes, state))
      if (size < 0 || state.offset + size > bytes.length) throw new Error('Protobuf 消息字段不完整')
      fields.push({ number, wire, value: bytes.slice(state.offset, state.offset + size) })
      state.offset += size
    } else {
      throw new Error(`不支持的 Protobuf wire type：${wire}`)
    }
  }

  return fields
}

export function encodeVarint(value) {
  let remaining = BigInt(value)
  if (remaining < 0n) throw new Error('按钮请求字段不能为负数')
  const bytes = []
  while (remaining > 0x7fn) {
    bytes.push(Number((remaining & 0x7fn) | 0x80n))
    remaining >>= 7n
  }
  bytes.push(Number(remaining))
  return Uint8Array.from(bytes)
}

export function encodeUintField(number, value) {
  return concatBytes(encodeVarint((BigInt(number) << 3n) | 0n), encodeVarint(value))
}

export function encodeStringField(number, value) {
  const bytes = new TextEncoder().encode(String(value ?? ''))
  return concatBytes(
    encodeVarint((BigInt(number) << 3n) | 2n),
    encodeVarint(bytes.length),
    bytes,
  )
}

export function concatBytes(...parts) {
  const length = parts.reduce((sum, part) => sum + part.length, 0)
  const result = new Uint8Array(length)
  let offset = 0
  for (const part of parts) {
    result.set(part, offset)
    offset += part.length
  }
  return result
}

export function readUintField(fields, number) {
  return fields.find((field) => field.number === number && field.wire === 0)?.value
}

export function readStringField(fields, number) {
  const value = fields.find((field) => field.number === number && field.wire === 2)?.value
  return value ? new TextDecoder().decode(value) : ''
}

export function readBytesFields(fields, number) {
  return fields.filter((field) => field.number === number && field.wire === 2).map((field) => field.value)
}
