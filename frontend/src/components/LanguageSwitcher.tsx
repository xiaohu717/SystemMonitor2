import { Globe2 } from 'lucide-react'
import { LOCALE_OPTIONS } from '../i18n/runtime'
import { useI18n } from '../i18n/I18nProvider'

export function LanguageSwitcher() {
  const { locale, setLocale, t } = useI18n()
  return (
    <label className="language-switcher" title={t('语言')}>
      <Globe2 size={15} />
      <select
        aria-label={t('语言')}
        value={locale}
        onChange={(event) => setLocale(event.target.value as typeof locale)}
      >
        {LOCALE_OPTIONS.map((option) => (
          <option key={option.code} value={option.code}>{option.label}</option>
        ))}
      </select>
    </label>
  )
}