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

// Una pestaña abierta durante un deploy puede conservar un bundle anterior y
// pedir después un import dinámico cuyo hash ya cambió. Recargar una sola vez
// toma el index y el Service Worker nuevos; la marca temporal evita bucles si
// el servidor realmente está caído.
const CLAVE_RECARGA_CHUNK = 'octopus_recarga_chunk_obsoleto'
const ERROR_CHUNK = /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|Expected a JavaScript-or-Wasm module script/i

const recuperarChunkObsoleto = (detalle) => {
  const mensaje = detalle instanceof Error ? detalle.message : String(detalle || '')
  if (!ERROR_CHUNK.test(mensaje)) return

  const ahora = Date.now()
  const ultimaRecarga = Number(sessionStorage.getItem(CLAVE_RECARGA_CHUNK) || 0)
  if (ahora - ultimaRecarga < 30_000) return

  sessionStorage.setItem(CLAVE_RECARGA_CHUNK, String(ahora))
  window.location.reload()
}

window.addEventListener('error', (evento) => recuperarChunkObsoleto(evento.error || evento.message))
window.addEventListener('unhandledrejection', (evento) => recuperarChunkObsoleto(evento.reason))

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
