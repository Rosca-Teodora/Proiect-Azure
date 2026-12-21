import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { BrowserRouter } from 'react-router-dom'
import { AuthProvider } from './AuthContext.tsx'
import { startMicrosoftLogin } from './msal.ts'

function render() {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <BrowserRouter>
        <AuthProvider>
          <App />
        </AuthProvider>
      </BrowserRouter>
    </StrictMode>,
  )
}

// finish a microsoft sign-in (if we're coming back from it) before the first render,
// so the app already knows who's signed in; render anyway if it fails
startMicrosoftLogin()
  .catch((error) => console.error("Microsoft sign-in failed", error))
  .finally(render)
