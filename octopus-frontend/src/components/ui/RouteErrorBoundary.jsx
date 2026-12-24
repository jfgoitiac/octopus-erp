import { Component } from 'react';
import { AlertTriangle, RefreshCw, Home } from 'lucide-react';

const CHUNK_ERROR_PATTERNS = [
  'ChunkLoadError',
  'Loading chunk',
  'Failed to fetch dynamically imported module',
  'Importing a module script failed',
  'error loading dynamically imported module',
];

const esErrorDeChunk = (error) => {
  const msg = `${error?.name || ''} ${error?.message || ''}`;
  return CHUNK_ERROR_PATTERNS.some((pattern) => msg.includes(pattern));
};

class RouteErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, isChunkError: false };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      isChunkError: esErrorDeChunk(error),
    };
  }

  componentDidCatch(error, info) {
    if (import.meta.env.DEV) {
      console.error('[RouteErrorBoundary]', error, info);
    }
  }

  handleRecargar = () => {
    try {
      sessionStorage.removeItem('octopus:preload-reload');
    } catch {
      // sessionStorage no disponible en modo privado estricto
    }
    window.location.reload();
  };

  handleVolverInicio = () => {
    this.setState({ hasError: false, isChunkError: false });
    window.location.assign('/dashboard');
  };

  render() {
    if (!this.state.hasError) {
      return this.props.children;
    }

    const { isChunkError } = this.state;

    return (
      <div
        role="alert"
        className="min-h-[100dvh] flex items-center justify-center p-4 sm:p-6"
        style={{ background: 'var(--bg)' }}
      >
        <div
          className="w-full max-w-md rounded-2xl p-6 text-center space-y-4"
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            boxShadow: 'var(--shadow-sm)',
          }}
        >
          <div
            className="w-12 h-12 rounded-xl mx-auto flex items-center justify-center"
            style={{ background: 'var(--yellow-light)', color: 'var(--yellow)' }}
          >
            <AlertTriangle size={22} />
          </div>
          <div className="space-y-1.5">
            <h1 className="text-lg font-semibold" style={{ color: 'var(--jet)' }}>
              {isChunkError
                ? 'Hay una versión actualizada de Octopus'
                : 'No pudimos cargar esta pantalla'}
            </h1>
            <p className="text-sm" style={{ color: 'var(--jet-mid)' }}>
              {isChunkError
                ? 'La aplicación se actualizó mientras tenías esta pestaña abierta. Recarga para continuar sin perder acceso.'
                : 'Ocurrió un error inesperado al mostrar esta vista. Puedes recargar o volver al panel principal.'}
            </p>
          </div>
          <div className="flex flex-col sm:flex-row gap-2.5 justify-center pt-1">
            <button
              type="button"
              onClick={this.handleRecargar}
              className="w-full sm:w-auto min-h-[44px] px-4 py-2.5 rounded-xl text-sm font-medium inline-flex items-center justify-center gap-2 transition-opacity hover:opacity-90"
              style={{ background: 'var(--pb)', color: '#fff' }}
            >
              <RefreshCw size={15} />
              Recargar ahora
            </button>
            <button
              type="button"
              onClick={this.handleVolverInicio}
              className="w-full sm:w-auto min-h-[44px] px-4 py-2.5 rounded-xl text-sm font-medium inline-flex items-center justify-center gap-2 transition-colors"
              style={{
                background: 'var(--bg)',
                color: 'var(--jet)',
                border: '1px solid var(--border)',
              }}
            >
              <Home size={15} />
              Ir al inicio
            </button>
          </div>
        </div>
      </div>
    );
  }
}

export default RouteErrorBoundary;
