import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './index.css'
import 'react-toastify/dist/ReactToastify.css'
import { AuthProvider } from './context/AuthContext'
import { BrandingProvider } from './context/BrandingContext'
import { iniciarActualizacionAutomatica } from './pwaUpdate.jsx'
// Captura `beforeinstallprompt` antes de que React monte (se dispara una vez).
import './portal/utils/instalarApp'

// Si un despliegue borra un chunk antiguo mientras una pestaña sigue abierta,
// Vite emite `vite:preloadError`. Recargamos una sola vez de forma controlada
// para obtener el index.html vigente y evitar pantallas en blanco.
const PRELOAD_RELOAD_KEY = 'octopus:preload-reload';
window.addEventListener('vite:preloadError', (event) => {
  try {
    if (sessionStorage.getItem(PRELOAD_RELOAD_KEY)) return;
    sessionStorage.setItem(PRELOAD_RELOAD_KEY, String(Date.now()));
  } catch {
    // Continuar aunque sessionStorage esté restringido
  }
  event.preventDefault();
  window.location.reload();
});

window.setTimeout(() => {
  try {
    sessionStorage.removeItem(PRELOAD_RELOAD_KEY);
  } catch {
    // noop
  }
}, 15000);

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrandingProvider>
      <AuthProvider>
        <App />
      </AuthProvider>
    </BrandingProvider>
  </React.StrictMode>,
)

iniciarActualizacionAutomatica()