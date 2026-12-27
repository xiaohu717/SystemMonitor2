import { cloneElement, isValidElement } from 'react'
import { translateText } from './runtime'

function translateChildren(children: any): any {
  if (typeof children === 'string') return translateText(children)
  if (children === null || children === undefined || typeof children !== 'object') return children
  if (Array.isArray(children)) {
    const flat = children.flat(Infinity)
    const onlyPrimitives = flat.every((item) => item === null || item === undefined || typeof item === 'boolean' || typeof item === 'string' || typeof item === 'number')
    if (onlyPrimitives) {
      const joined = flat.filter((item) => item !== null && item !== undefined && typeof item !== 'boolean').map(String).join('')
      const translated = translateText(joined)
      if (translated !== joined) return translated
    }
    return flat.map((item, index) => {
      const translated = typeof item === 'string' ? translateText(item) : item
      if (isValidElement(translated) && translated.key == null) {
        return cloneElement(translated, { key: `i18n-${index}` })
      }
      return translated
    })
  }
  if (isValidElement(children)) return children
  return children
}

export function translateProps(props: Record<string, any> | null): Record<string, any> | null {
  if (!props) return props
  let changed = false
  const next: Record<string, any> = {}
  for (const [key, value] of Object.entries(props)) {
    let translated = value
    if (key === 'children') {
      translated = translateChildren(value)
    } else if (typeof value === 'string') {
      translated = translateText(value)
    }
    if (translated !== value) changed = true
    next[key] = translated
  }
  return changed ? next : props
}