import { Fragment } from 'react'
import { createTranslatedElement } from './jsx-create'

export { Fragment }

export function jsxDEV(type: any, props: Record<string, any> | null, key?: any) {
  return createTranslatedElement(type, props, key)
}
export default { Fragment, jsxDEV }
