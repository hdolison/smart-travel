import '@ant-design/v5-patch-for-react-19'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'
import { Providers } from './app/providers'
import { configureHttp } from './shared/api/http'
import { useAuthStore } from './shared/store/auth'
import './styles/global.css'

configureHttp(
  () => useAuthStore.getState().token,
  () => {
    useAuthStore.getState().logout()
    if (!window.location.pathname.startsWith('/login')) {
      window.location.assign('/login')
    }
  },
)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Providers>
      <App />
    </Providers>
  </StrictMode>,
)
