import { useState, useMemo } from 'react';
import { User, Mail, Lock, Eye, EyeOff, Save, Loader2, Check, AlertCircle } from 'lucide-react';
import { ROL_OPTIONS } from '../../../constants/roles';
import { nombreUsuario } from '../../../utils/nombreUsuario';
import { Modal } from '../../ui/Modal';

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PASSWORD_RULES = [
    { test: (v) => v.length >= 8, label: 'Al menos 8 caracteres' },
    { test: (v) => !/^\d+$/.test(v) && v.length > 0, label: 'No puede ser completamente numérica' },
];

const EditarUsuarioModal = ({ targetUser, onClose, onUpdate }) => {
    const [formData, setFormData] = useState({
        username: targetUser?.username ?? '',
        first_name: targetUser?.first_name ?? '',
        last_name: targetUser?.last_name ?? '',
        email: targetUser?.email ?? '',
        rol: targetUser?.perfil?.rol ?? 'cajero',
        password: '',
    });
    const [showPassword, setShowPassword] = useState(false);
    const [loading, setLoading] = useState(false);
    const [touched, setTouched] = useState({});

    const setField = (name, value) => setFormData(prev => ({ ...prev, [name]: value }));
    const setBlurred = (name) => setTouched(prev => ({ ...prev, [name]: true }));

    const passwordEntered = formData.password.length > 0;
    const passwordChecks = useMemo(
        () => PASSWORD_RULES.map(rule => ({ ...rule, ok: rule.test(formData.password) })),
        [formData.password]
    );
    const passwordValid = !passwordEntered || passwordChecks.every(c => c.ok);
    const emailValid = formData.email.trim() === '' || EMAIL_REGEX.test(formData.email.trim());
    const canSubmit = formData.username.trim() !== ''
        && formData.first_name.trim() !== ''
        && formData.last_name.trim() !== ''
        && emailValid
        && passwordValid;

    const handleSubmit = async (e) => {
        e.preventDefault();
        setTouched({ username: true, first_name: true, last_name: true, email: true, password: true });
        if (!canSubmit) return;
        setLoading(true);
        const payload = {
            username: formData.username.trim(),
            first_name: formData.first_name.trim(),
            last_name: formData.last_name.trim(),
            email: formData.email.trim(),
            rol: formData.rol,
        };
        if (passwordEntered) {
            payload.password = formData.password;
        }
        const ok = await onUpdate(targetUser.id, payload);
        setLoading(false);
        if (ok) onClose();
    };

    const FIELDS = [
        {
            label: 'Usuario (para iniciar sesión)',
            name: 'username',
            type: 'text',
            Icon: User,
            placeholder: 'jperez',
            required: true,
            error: touched.username && !formData.username.trim() ? 'El usuario es obligatorio' : null,
        },
        {
            label: 'Nombre',
            name: 'first_name',
            type: 'text',
            Icon: User,
            placeholder: 'Juan',
            required: true,
            error: touched.first_name && !formData.first_name.trim() ? 'El nombre es obligatorio' : null,
        },
        {
            label: 'Apellido',
            name: 'last_name',
            type: 'text',
            Icon: User,
            placeholder: 'Pérez',
            required: true,
            error: touched.last_name && !formData.last_name.trim() ? 'El apellido es obligatorio' : null,
        },
        {
            label: 'Correo',
            name: 'email',
            type: 'email',
            Icon: Mail,
            placeholder: 'usuario@colegio.com',
            required: false,
            error: touched.email && formData.email.trim() !== '' && !emailValid ? 'Correo electrónico inválido' : null,
        },
    ];

    const borderColor = (hasError) => hasError ? 'var(--red)' : 'var(--border-md)';

    const footer = (
        <>
            <button
                type="button"
                onClick={onClose}
                disabled={loading}
                className="w-full sm:w-auto px-4 py-2 rounded-lg text-sm font-medium transition-all"
                style={{ border: '0.5px solid var(--border-md)', color: 'var(--ash)' }}
            >
                Cancelar
            </button>
            <button
                type="submit"
                form="form-editar-usuario"
                disabled={loading || (Object.keys(touched).length > 0 && !canSubmit)}
                className="w-full sm:w-auto px-4 py-2 rounded-lg text-sm font-medium text-white flex items-center justify-center gap-2 disabled:opacity-50"
                style={{ background: 'var(--pb)' }}
            >
                {loading ? <Loader2 className="animate-spin" size={15} /> : <Save size={15} />}
                {loading ? 'Guardando...' : 'Guardar cambios'}
            </button>
        </>
    );

    return (
        <Modal
            open
            onClose={onClose}
            titulo={(
                <div>
                    <div>Editar usuario</div>
                    <p className="text-xs mt-0.5 font-normal" style={{ color: 'rgba(255,255,255,0.8)' }}>
                        Editando: <span className="font-bold">{nombreUsuario(targetUser)}</span>
                    </p>
                </div>
            )}
            footer={footer}
            size="sm"
        >
            <form id="form-editar-usuario" onSubmit={handleSubmit} className="space-y-4">
                {FIELDS.map(({ label, name, type, Icon, placeholder, required, error }) => (
                    <div key={name}>
                        <label
                            className="block text-[11px] uppercase tracking-widest mb-1.5"
                            style={{ color: 'var(--ash)' }}
                        >
                            {label}
                        </label>
                        <div className="relative">
                            <Icon size={15} className="absolute left-3 top-2.5" style={{ color: 'var(--ash)' }} />
                            <input
                                type={type}
                                placeholder={placeholder}
                                value={formData[name]}
                                onChange={e => setField(name, e.target.value)}
                                onBlur={() => setBlurred(name)}
                                className="w-full pl-9 pr-3 py-2 rounded-lg text-sm outline-none transition-colors focus:ring-2"
                                style={{
                                    border: `0.5px solid ${borderColor(error)}`,
                                    background: '#fff',
                                    color: 'var(--jet)',
                                    boxShadow: error ? '0 0 0 2px rgba(220,38,38,0.12)' : undefined,
                                }}
                                required={required}
                            />
                        </div>
                        {error && (
                            <p className="mt-1 text-xs flex items-center gap-1" style={{ color: 'var(--red)' }}>
                                <AlertCircle size={12} /> {error}
                            </p>
                        )}
                    </div>
                ))}

                <div>
                    <label
                        className="block text-[11px] uppercase tracking-widest mb-1.5"
                        style={{ color: 'var(--ash)' }}
                    >
                        Rol
                    </label>
                    <select
                        value={formData.rol}
                        onChange={e => setField('rol', e.target.value)}
                        className="w-full px-3 py-2 rounded-lg text-sm outline-none appearance-none"
                        style={{ border: '0.5px solid var(--border-md)', background: '#fff', color: 'var(--jet)' }}
                    >
                        {ROL_OPTIONS.map(r => (
                            <option key={r.value} value={r.value}>{r.label}</option>
                        ))}
                    </select>
                </div>

                <div>
                    <label
                        className="block text-[11px] uppercase tracking-widest mb-1.5"
                        style={{ color: 'var(--ash)' }}
                    >
                        Nueva contraseña (opcional)
                    </label>
                    <div className="relative">
                        <Lock size={15} className="absolute left-3 top-2.5" style={{ color: 'var(--ash)' }} />
                        <input
                            type={showPassword ? 'text' : 'password'}
                            placeholder="Dejar vacío para mantener la actual"
                            value={formData.password}
                            onChange={e => setField('password', e.target.value)}
                            onBlur={() => setBlurred('password')}
                            className="w-full pl-9 pr-9 py-2 rounded-lg text-sm outline-none transition-colors focus:ring-2"
                            style={{
                                border: `0.5px solid ${borderColor(touched.password && !passwordValid)}`,
                                background: '#fff',
                                color: 'var(--jet)',
                            }}
                        />
                        <button
                            type="button"
                            onClick={() => setShowPassword(v => !v)}
                            className="absolute right-3 top-2.5"
                            style={{ color: 'var(--ash)' }}
                            aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'}
                        >
                            {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                        </button>
                    </div>
                    {passwordEntered && (
                        <ul className="mt-1.5 space-y-0.5">
                            {passwordChecks.map(({ label, ok }) => (
                                <li
                                    key={label}
                                    className="flex items-center gap-1.5 text-[11px]"
                                    style={{ color: ok ? 'var(--green)' : 'var(--ash)' }}
                                >
                                    {ok
                                        ? <Check size={11} />
                                        : <span className="inline-block w-[11px] h-[11px] rounded-full"
                                            style={{ border: '1.5px solid var(--border-md)' }} />
                                    }
                                    {label}
                                </li>
                            ))}
                        </ul>
                    )}
                </div>
            </form>
        </Modal>
    );
};

export default EditarUsuarioModal;
