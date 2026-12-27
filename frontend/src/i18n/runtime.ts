import translations from './translations.json'
import { applyRules } from './rules'

export type Locale = 'zh-CN' | 'en' | 'hi'

export const LOCALE_OPTIONS: { code: Locale; label: string }[] = [
  { code: 'zh-CN', label: '中文' },
  { code: 'en', label: 'English' },
  { code: 'hi', label: 'हिन्दी' },
]

const STORAGE_KEY = 'systemmonitor.locale'
const TABLE = translations as Record<string, Record<string, string>>
const CJK_RE = /[\u3400-\u9fff]/

function detectInitialLocale(): Locale {
  if (typeof window === 'undefined') return 'zh-CN'
  const stored = window.localStorage.getItem(STORAGE_KEY)
  if (stored === 'zh-CN' || stored === 'en' || stored === 'hi') return stored
  return 'zh-CN'
}

let activeLocale: Locale = detectInitialLocale()

export function setActiveLocale(locale: Locale) {
  activeLocale = locale
}

export function getActiveLocale(): Locale {
  return activeLocale
}

export function persistLocale(locale: Locale) {
  if (typeof window !== 'undefined') window.localStorage.setItem(STORAGE_KEY, locale)
}

function exactLookup(core: string, locale: Exclude<Locale, 'zh-CN'>): string | undefined {
  return TABLE[locale]?.[core]
}


function translateInlineChinese(text: string, locale: Exclude<Locale, 'zh-CN'>): string {
  const replacements: Array<[RegExp, string, string]> = [
    [/(\d+) 分钟前/g, '$1 minutes ago', '$1 मिनट पहले'],
    [/(\d+) 小时前/g, '$1 hours ago', '$1 घंटे पहले'],
    [/(\d+) 天前/g, '$1 days ago', '$1 दिन पहले'],
    [/(\d+) 秒前/g, '$1 seconds ago', '$1 सेकंड पहले'],
    [/(\d+(?:\.\d+)?) 分钟/g, '$1 min', '$1 मिनट'],
    [/(\d+(?:\.\d+)?) 小时/g, '$1 hr', '$1 घंटे'],
    [/(\d+(?:\.\d+)?) 秒/g, '$1 sec', '$1 सेकंड'],
    [/刚刚/g, 'just now', 'अभी'],
  ]
  let result = text
  for (const [pattern, en, hi] of replacements) result = result.replace(pattern, locale === 'en' ? en : hi)
  const phrases: Array<[string, string, string]> = [
    ['生产环境', 'Production', 'प्रोडक्शन'],
    ['预发布环境', 'Staging', 'स्टेजिंग'],
    ['测试环境', 'Testing', 'टेस्टिंग'],
    ['开发环境', 'Development', 'डेवलपमेंट'],
    ['疑似未经授权变更', 'Suspected unauthorized change', 'संभावित अनधिकृत बदलाव'],
    ['变更待确认', 'Change pending confirmation', 'बदलाव की पुष्टि लंबित'],
    ['已授权变更', 'Authorized change', 'अधिकृत बदलाव'],
    ['疑似未经授权', 'Suspected unauthorized', 'संभावित अनधिकृत'],
    ['待确认', 'Pending confirmation', 'पुष्टि लंबित'],
    ['检测失败', 'Detection failed', 'डिटेक्शन विफल'],
    ['监控已停用', 'Monitoring disabled', 'मॉनिटरिंग बंद'],
    ['未发送（未配置）', 'Skipped (not configured)', 'छोड़ा गया (कॉन्फ़िगर नहीं)'],
    ['发送失败', 'Failed', 'विफल'],
    ['已发送', 'Sent', 'भेजा गया'],
    ['待处理', 'Open', 'खुला'],
    ['已确认', 'Acknowledged', 'स्वीकृत'],
    ['已解决', 'Resolved', 'समाधान हुआ'],
    ['已授权', 'Authorized', 'अधिकृत'],
  ]
  for (const [zh, en, hi] of phrases) result = result.split(zh).join(locale === 'en' ? en : hi)
  return result
}

function translateSingleLine(core: string, locale: Exclude<Locale, 'zh-CN'>): string {
  if (!core || !CJK_RE.test(core)) return core
  const exact = exactLookup(core, locale)
  if (exact !== undefined) return exact
  const ruled = applyRules(core, locale)
  if (ruled !== undefined) return translateInlineChinese(ruled, locale)
  return translateInlineChinese(core, locale)
}

export function translateText(text: string, locale: Locale = activeLocale): string {
  if (!text || locale === 'zh-CN' || !CJK_RE.test(text)) return text
  const leading = text.match(/^\s*/)?.[0] ?? ''
  const trailing = text.match(/\s*$/)?.[0] ?? ''
  const core = text.slice(leading.length, text.length - trailing.length)
  if (!core) return text
  if (core.includes('\n')) {
    const translated = core.split('\n').map((line) => {
      if (!line) return line
      const indent = line.match(/^\s*/)?.[0] ?? ''
      const body = line.slice(indent.length)
      return indent + translateSingleLine(body, locale)
    }).join('\n')
    return leading + translated + trailing
  }
  return leading + translateSingleLine(core, locale) + trailing
}

export function translateFor(locale: Locale) {
  return (text: string) => translateText(text, locale)
}