export interface Session {
  id: string
  title: string
  status: string
  message_count: number
  last_message_at: string | null
  created_at: string | null
  updated_at: string | null
}

export interface Citation {
  doc_id: string
  account: string
  title: string
  publish_time: number
  url: string
  snippet: string
}

export interface ToolTrace {
  name?: string
  tool?: string
  status?: 'start' | 'end'
  args?: Record<string, unknown>
  ok?: boolean
}

export interface Attachment {
  id: string
  name: string
  size: number
  url: string
}

/** 后端消息里的附件可能是 file_id 字符串，也可能是已上传的附件对象。 */
export type AttachmentRef = string | Attachment

/** 单条进度事件（percent 在同一消息内单调不减，完成时为 100） */
export interface Progress {
  step: string
  label: string
  percent: number
  detail?: Record<string, unknown>
}

export interface Message {
  id: string
  session_id?: string
  role: 'user' | 'assistant' | 'system'
  content: string
  status: string
  seq: number
  attachments: AttachmentRef[]
  citations: Citation[]
  tool_trace: ToolTrace[]
  token_usage: Record<string, number>
  created_at?: string | null
  /** 前端本地占位消息（尚未与服务端同步） */
  local?: boolean
  /** 本地错误信息（仅在失败时展示） */
  error?: string
  /** 生成过程中的步骤与百分比（仅流式期间存在） */
  progress?: Progress
}

/** 输入框待发送的图片附件 */
export interface PendingAttachment {
  key: string
  name: string
  size: number
  preview: string
  uploading: boolean
  fileId: string
  error: string
}
