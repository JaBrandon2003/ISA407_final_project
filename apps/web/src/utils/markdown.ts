import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'

const md = new MarkdownIt({ html: false, linkify: true, breaks: true })

const defaultLinkOpen = md.renderer.rules.link_open
md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer')
  return defaultLinkOpen
    ? defaultLinkOpen(tokens, idx, options, env, self)
    : self.renderToken(tokens, idx, options)
}

/** Markdown → 安全 HTML（html:false + DOMPurify 双重防护）。 */
export function renderMarkdown(text: string): string {
  return DOMPurify.sanitize(md.render(text || ''), { ADD_ATTR: ['target', 'rel'] })
}

/** 从渲染后的 HTML 提取纯文本（用于复制）。 */
export function htmlToText(html: string): string {
  const node = document.createElement('div')
  node.innerHTML = html
  return (node.textContent || '').trim()
}
