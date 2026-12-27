import * as React from 'react'
import { translateProps } from './translate-props'

export function createTranslatedElement(type: any, props: Record<string, any> | null, key?: any) {
  const nextProps = { ...(translateProps(props) ?? {}) }
  if (key !== undefined) nextProps.key = key
  return React.createElement(type, nextProps)
}