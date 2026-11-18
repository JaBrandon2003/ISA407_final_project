import dayjs from 'dayjs'
import relativeTime from 'dayjs/plugin/relativeTime'
import 'dayjs/locale/zh-cn'

dayjs.extend(relativeTime)
dayjs.locale('zh-cn')

export function formatDate(unixSeconds: number): string {
  if (!unixSeconds) return '未知日期'
  return dayjs(unixSeconds * 1000).format('YYYY-MM-DD')
}

export function formatTime(iso?: string | null): string {
  if (!iso) return ''
  return dayjs(iso).format('MM-DD HH:mm')
}

export function fromNow(iso?: string | null): string {
  if (!iso) return ''
  return dayjs(iso).fromNow()
}

/** 超过 6 个月的内容提示可能过时。 */
export function isStale(unixSeconds: number): boolean {
  if (!unixSeconds) return false
  return dayjs().diff(dayjs(unixSeconds * 1000), 'month') >= 6
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
