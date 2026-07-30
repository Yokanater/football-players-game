import '@fontsource-variable/space-grotesk'
import '@fontsource/dm-mono/500.css'
import '@fontsource/staatliches'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import './styles.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
