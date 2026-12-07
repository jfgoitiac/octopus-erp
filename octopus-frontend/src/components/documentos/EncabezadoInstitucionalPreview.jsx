import { useState } from 'react';
import { formatearRif, normalizarInstitucionDocumento } from '../../utils/institucionDocumento';

export const EncabezadoInstitucionalPreview = ({
  institucion = {},
  colegio = {},
  titulo = 'BOLETÍN DE CALIFICACIONES',
  subtitulo = '',
  cargando = false,
}) => {
  const [bannerErrorSrc, setBannerErrorSrc] = useState(null);
  const [logoErrorSrc, setLogoErrorSrc] = useState(null);

  if (cargando) {
    return (
      <div
        className="w-full animate-pulse px-4 py-5 sm:px-6 text-center space-y-2.5"
        style={{
          background: 'var(--surface, #f8fafc)',
          borderBottom: '0.5px solid var(--border-md)',
        }}
        aria-busy="true"
        aria-label="Cargando encabezado institucional"
      >
        <div className="h-5 w-48 sm:w-64 rounded mx-auto" style={{ background: 'var(--border-md)' }} />
        <div className="h-3 w-36 sm:w-52 rounded mx-auto" style={{ background: 'var(--border-md)' }} />
        <div className="h-3.5 w-40 rounded mx-auto mt-2" style={{ background: 'var(--border-md)' }} />
      </div>
    );
  }

  const inst = normalizarInstitucionDocumento(institucion, colegio);
  const mostrarBanner = Boolean(
    inst.encabezadoPersonalizado && bannerErrorSrc !== inst.encabezadoPersonalizado,
  );
  const mostrarLogo = Boolean(
    inst.logoColegio && logoErrorSrc !== inst.logoColegio,
  );

  const lineaMeta1 = [formatearRif(inst.rif), inst.direccion].filter(Boolean).join(' · ');
  const lineaMeta2 = [inst.telefono ? `Tel: ${inst.telefono}` : '', inst.correo]
    .filter(Boolean)
    .join(' · ');

  return (
    <div
      className="w-full overflow-hidden"
      style={{
        background: 'var(--porcelain, #ffffff)',
        borderBottom: '0.5px solid var(--border-md)',
      }}
    >
      {mostrarBanner ? (
        <div className="w-full px-3 pt-3 pb-2 sm:px-6 sm:pt-4">
          <img
            src={inst.encabezadoPersonalizado}
            alt={`Encabezado institucional de ${inst.nombre}`}
            onError={() => setBannerErrorSrc(inst.encabezadoPersonalizado)}
            className="w-full h-auto max-h-36 sm:max-h-44 object-contain mx-auto block"
          />
        </div>
      ) : (
        <div className="w-full">
          <div className="h-1.5 w-full" style={{ background: 'var(--pb, #003366)' }} />
          <div
            className="px-4 py-4 sm:px-6 sm:py-5 flex flex-col sm:flex-row items-center justify-center gap-3 sm:gap-4 text-center"
            style={{ background: 'var(--surface, #f8fafc)' }}
          >
            {mostrarLogo && (
              <img
                src={inst.logoColegio}
                alt={`Logo de ${inst.nombre}`}
                onError={() => setLogoErrorSrc(inst.logoColegio)}
                className="w-14 h-14 sm:w-16 sm:h-16 object-contain shrink-0"
              />
            )}
            <div className="min-w-0 max-w-full space-y-0.5">
              <p
                className="font-bold text-base sm:text-lg leading-snug break-words"
                style={{ color: 'var(--pb, #003366)' }}
              >
                {inst.nombre}
              </p>
              {inst.afiliacionNombre && (
                <p
                  className="text-[11px] sm:text-xs font-medium uppercase tracking-wide break-words"
                  style={{ color: 'var(--ash)' }}
                >
                  Afiliado a {inst.afiliacionNombre}
                </p>
              )}
              {lineaMeta1 && (
                <p className="text-xs break-words" style={{ color: 'var(--ash)' }}>
                  {lineaMeta1}
                </p>
              )}
              {lineaMeta2 && (
                <p className="text-xs break-words" style={{ color: 'var(--ash)' }}>
                  {lineaMeta2}
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      {titulo && (
        <div
          className="px-4 py-2.5 sm:px-6 text-center"
          style={{ borderTop: '0.5px solid var(--border)' }}
        >
          <p
            className="text-xs sm:text-sm font-bold tracking-wide uppercase"
            style={{ color: 'var(--pb, #003366)' }}
          >
            {titulo}
          </p>
          {subtitulo && (
            <p className="text-xs mt-0.5" style={{ color: 'var(--ash)' }}>
              {subtitulo}
            </p>
          )}
        </div>
      )}
    </div>
  );
};

export const PieInstitucionalPreview = ({
  institucion = {},
  colegio = {},
  cargando = false,
}) => {
  const [pieErrorSrc, setPieErrorSrc] = useState(null);

  if (cargando) {
    return (
      <div
        className="w-full animate-pulse px-4 py-3 sm:px-6"
        style={{ borderTop: '0.5px solid var(--border-md)' }}
        aria-busy="true"
      >
        <div className="h-3 w-48 sm:w-72 rounded mx-auto" style={{ background: 'var(--border-md)' }} />
      </div>
    );
  }

  const inst = normalizarInstitucionDocumento(institucion, colegio);
  const mostrarPieImagen = Boolean(
    inst.piePaginaPersonalizado && pieErrorSrc !== inst.piePaginaPersonalizado,
  );
  const lineaContacto = [
    inst.direccion,
    inst.telefono ? `Tel: ${inst.telefono}` : '',
    inst.correo,
  ]
    .filter(Boolean)
    .join(' · ');

  if (!mostrarPieImagen && !lineaContacto) {
    return null;
  }

  return (
    <div
      className="w-full px-3 py-3 sm:px-6"
      style={{
        borderTop: '0.5px solid var(--border-md)',
        background: 'var(--surface, #f8fafc)',
      }}
    >
      {mostrarPieImagen ? (
        <img
          src={inst.piePaginaPersonalizado}
          alt="Pie de página institucional"
          onError={() => setPieErrorSrc(inst.piePaginaPersonalizado)}
          className="w-full h-auto max-h-20 sm:max-h-24 object-contain mx-auto block"
        />
      ) : (
        <p className="text-[11px] sm:text-xs text-center break-words" style={{ color: 'var(--ash)' }}>
          {lineaContacto}
        </p>
      )}
    </div>
  );
};

export default EncabezadoInstitucionalPreview;
