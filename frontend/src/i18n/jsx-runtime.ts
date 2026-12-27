import { Fragment } from 'react'
import { createTranslatedElement } from './jsx-create'

export { Fragment }

export function jsx(type: any, props: Record<string, any> | null, key?: any) {
  return createTranslatedElement(type, props, key)
}

export const jsxs = jsx
export default { Fragment, jsx, jsxs }
