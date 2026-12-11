const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})

export function formatTime(value?: string | null): string {
  if (!value) return '—'
  const date = new Date(/(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : value + '+08:00')
  return Number.isNaN(date.getTime()) ? value : dateFormat.format(date)
}
