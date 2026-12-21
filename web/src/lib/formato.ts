import type { EstadoBiblioteca, EstadoPeticion } from './api/tipos.ts';

export const ETIQUETA_BIBLIOTECA: Record<EstadoBiblioteca, string> = {
	no_disponible: '',
	vigilado: 'Vigilado',
	pedido: 'Pedido',
	descargando: 'Descargando',
	parcial: 'Parcial',
	disponible: 'En biblioteca'
};

export const ETIQUETA_PETICION: Record<EstadoPeticion, string> = {
	pendiente: 'Pendiente de aprobar',
	aprobada: 'Aprobada',
	buscando: 'Buscando',
	descargando: 'Descargando',
	disponible: 'Disponible',
	fallida: 'Fallida',
	rechazada: 'Rechazada'
};

export const PETICION_ACTIVA: EstadoPeticion[] = ['pendiente', 'aprobada', 'buscando', 'descargando'];

export function bytes(n: number): string {
	const u = ['B', 'KB', 'MB', 'GB', 'TB'];
	let i = 0;
	while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
	return `${n.toFixed(i > 1 ? 1 : 0)} ${u[i]}`;
}

export function duracion(seg: number | null): string {
	if (seg == null) return '';
	if (seg < 60) return `${seg} s`;
	const m = Math.round(seg / 60);
	return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

/** Fecha ISO (aaaa-mm-dd o con hora) a «dd-mm» en hora local. */
export function fechaCorta(iso: string): string {
	const d = new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso);
	const p = (n: number) => String(n).padStart(2, '0');
	return `${p(d.getDate())}-${p(d.getMonth() + 1)}`;
}

/** Fecha y hora local corta: «18-12, 09:41». */
export function fechaHora(iso: string): string {
	const d = new Date(iso);
	const p = (n: number) => String(n).padStart(2, '0');
	return `${fechaCorta(iso)}, ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function haceCuanto(iso: string): string {
	const s = (Date.now() - new Date(iso).getTime()) / 1000;
	if (s < 60) return 'ahora';
	if (s < 3600) return `hace ${Math.floor(s / 60)} min`;
	if (s < 86400) return `hace ${Math.floor(s / 3600)} h`;
	return `hace ${Math.floor(s / 86400)} d`;
}

/** Tono estable por id para pósters generados cuando no hay imagen. */
export function tono(id: number): number {
	return (id * 47) % 360;
}

/** Ruta TMDB (/abc.jpg) → URL de imagen; una URL absoluta se deja tal cual. */
export function imagen(ruta: string | null, ancho: 'w342' | 'w780' | 'w1280' = 'w342'): string | null {
	if (!ruta) return null;
	return ruta.startsWith('/') ? `https://image.tmdb.org/t/p/${ancho}${ruta}` : ruta;
}
