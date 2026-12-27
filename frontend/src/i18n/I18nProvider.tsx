import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Fragment } from 'react'
import { LOCALE_OPTIONS, persistLocale, setActiveLocale, translateFor, translateText, type Locale } from './runtime'

interface I18nContextValue {
  locale: Locale
  setLocale: (locale: Locale) => void
  t: (text: string) => string
}

const I18nContext = createContext<I18nContextValue>({
  locale: 'zh-CN',
  setLocale: () => undefined,
  t: (text) => text,
})

function initialLocale(): Locale {
  if (typeof window === 'undefined') return 'zh-CN'
  const stored = window.localStorage.getItem('systemmonitor.locale')
  return stored === 'en' || stored === 'hi' || stored === 'zh-CN' ? stored : 'zh-CN'
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale)
  setActiveLocale(locale)

  useEffect(() => {
    persistLocale(locale)
    setActiveLocale(locale)
    document.documentElement.lang = locale
    document.title = translateText('系统更新监控平台', locale)
  }, [locale])

  const value = useMemo<I18nContextValue>(() => ({
    locale,
    setLocale: (next) => {
      if (LOCALE_OPTIONS.some((item) => item.code === next)) setLocaleState(next)
    },
    t: translateFor(locale),
  }), [locale])

  return (
    <I18nContext.Provider value={value}>
      <Fragment key={locale}>{children}</Fragment>
    </I18nContext.Provider>
  )
}

export function useI18n() {
  return useContext(I18nContext)
}