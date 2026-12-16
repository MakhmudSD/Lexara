import { demoCampaign } from './api/demoCampaign'
import { API_BASE_URL } from './api/client'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import * as Sentry from '@sentry/react'
import { Analytics } from '@vercel/analytics/react'
import { SpeedInsights } from '@vercel/speed-insights/react'
import { I18nextProvider } from 'react-i18next'
import './index.css'
import './i18n/i18n'
import i18n from './i18n/i18n'
import App from './App.jsx'

if (demoCampaign) {
  void fetch(`${API_BASE_URL}/demo-engagement/${demoCampaign}/open`, { method: 'POST', keepalive: true }).catch(() => {});
}

const SENTRY_DSN = import.meta.env.VITE_SENTRY_DSN

if (SENTRY_DSN) {
  Sentry.init({
    dsn: SENTRY_DSN,
    environment: import.meta.env.MODE,
    tracesSampleRate: 0.1,
    replaysSessionSampleRate: 0,
  })
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <I18nextProvider i18n={i18n}>
      <App />
      <Analytics />
      <SpeedInsights />
    </I18nextProvider>
  </StrictMode>,
)