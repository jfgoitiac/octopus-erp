import { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { toast } from 'react-toastify';
import { getLapsos, getBoletin } from '../api/academico.service';
import { buscarAlumnos } from '../api/secretaria.service';

export function useBoletin({ periodoId = '', sedeId = '' } = {}) {
  const [busqueda, setBusqueda] = useState('');
  const [alumnos, setAlumnos] = useState([]);
  const [busquedaLoading, setBusquedaLoading] = useState(false);
  const [alumnoSeleccionado, setAlumnoSeleccionado] = useState(null);
  const [lapsos, setLapsos] = useState([]);
  const [lapsoId, setLapsoId] = useState('');
  const [boletin, setBoletin] = useState(null);
  const [loading, setLoading] = useState(false);
  const [showDropdown, setShowDropdown] = useState(false);

  // Refs separados para que el debounce de búsqueda nunca aborte la carga del boletín
  const searchAbortRef = useRef(null);
  const boletinAbortRef = useRef(null);
  useEffect(() => () => {
    searchAbortRef.current?.abort();
    boletinAbortRef.current?.abort();
  }, []);

  useEffect(() => {
    getLapsos({ ...(periodoId ? { periodo_id: periodoId } : {}), ...(sedeId ? { sede: sedeId } : {}) })
      .then(res => setLapsos(res.data || []))
      .catch(() => toast.error('No se pudieron cargar los lapsos.'));
  }, [periodoId, sedeId]);

  useEffect(() => {
    setLapsoId('');
    setBoletin(null);
  }, [periodoId, sedeId]);

  // Búsqueda de alumnos con debounce y cancelación
  useEffect(() => {
    if (alumnoSeleccionado && busqueda === `${alumnoSeleccionado.nombre} ${alumnoSeleccionado.apellido}`) {
      return;
    }
    if (busqueda.length < 2) {
      setAlumnos([]);
      setShowDropdown(false);
      return;
    }

    const timer = setTimeout(async () => {
      searchAbortRef.current?.abort();
      const controller = new AbortController();
      searchAbortRef.current = controller;

      setBusquedaLoading(true);
      try {
        const res = await buscarAlumnos(busqueda, controller.signal);
        setAlumnos(res.data?.results ?? res.data ?? []);
        setShowDropdown(true);
      } catch (err) {
        if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
        toast.error('Error al buscar alumnos.');
      } finally {
        setBusquedaLoading(false);
      }
    }, 500);

    return () => clearTimeout(timer);
  }, [busqueda, alumnoSeleccionado]);

  const handleChangeBusqueda = useCallback((valor) => {
    setBusqueda(valor);
    setAlumnoSeleccionado(null);
    setBoletin(null);
  }, []);

  const handleChangeLapso = useCallback((valor) => {
    setLapsoId(valor);
    setBoletin(null);
  }, []);

  const handleSelectAlumno = useCallback((alumno) => {
    setAlumnoSeleccionado(alumno);
    setBusqueda(`${alumno.nombre} ${alumno.apellido}`);
    setShowDropdown(false);
    setBoletin(null);
  }, []);

  const handleVistaPrev = useCallback(async () => {
    if (!alumnoSeleccionado) { toast.warning('Selecciona un alumno.'); return; }
    if (!lapsoId) { toast.warning('Selecciona un lapso.'); return; }

    boletinAbortRef.current?.abort();
    const controller = new AbortController();
    boletinAbortRef.current = controller;

    setLoading(true);
    try {
      const res = await getBoletin(alumnoSeleccionado.id, lapsoId, controller.signal);
      setBoletin(res.data);
    } catch (err) {
      if (err.name === 'CanceledError' || err.code === 'ERR_CANCELED') return;
      toast.error(err.response?.data?.error || err.response?.data?.detail || 'No se pudo cargar el boletín.');
    } finally {
      setLoading(false);
    }
  }, [alumnoSeleccionado, lapsoId]);

  // El promedio es parte del contrato académico y nunca se recalcula en el
  // navegador. Se conserva el alias `promedioGeneral` para los consumidores.
  const promedioGeneral = useMemo(() => {
    const valor = boletin?.promedio_general ?? boletin?.resumen?.promedio_general;
    return valor == null ? null : String(valor);
  }, [boletin]);

  return {
    busqueda,
    alumnos,
    busquedaLoading,
    alumnoSeleccionado,
    lapsos,
    lapsoId,
    boletin,
    loading,
    showDropdown,
    promedioGeneral,
    setShowDropdown,
    handleChangeBusqueda,
    handleChangeLapso,
    handleSelectAlumno,
    handleVistaPrev,
  };
}
