import { ApiError, type Api } from '../cliente.ts';
import type {
	ClienteDescarga, Descarga, EstadoBiblioteca, EstadoPeticion, Evento, Ficha, Indexador, ItemCatalogo, Paginado, Peticion, Token, Yo
} from '../tipos.ts';
import { normalizar } from '../../texto.ts';
import { secciones, semillas, type Semilla } from './datos.ts';

/**
 * Backend simulado en el navegador, con el mismo contrato que /api/v1.
 * Usuarios: demo (admin) e invitado (usuario); contraseña = nombre de usuario.
 * Las peticiones nuevas avanzan solas: aprobada → buscando → descargando → disponible.
 */

/** Marca que el build real comprueba que NO aparece (ver vite.config.ts). */
export const MARCA_MOCK = '__SPARROW_API_MOCK__';
export const PISTA_DEMO = 'Modo demo: demo / demo (admin) o invitado / invitado.';

const espera = (ms = 120) => new Promise((r) => setTimeout(r, ms));
const pag = <T>(items: T[]): Paginado<T> => ({ items, total: items.length, limite: 200, desplazamiento: 0 });
const iso = (t: number) => new Date(t).toISOString();

/* ---------- acceso ---------- */
// Demo sin credenciales guardadas: se entra con contraseña igual al nombre de usuario.
const USUARIOS: Yo[] = [
	{ id: 1, usuario: 'demo', rol: 'admin', ambito: 'admin' },
	{ id: 2, usuario: 'invitado', rol: 'usuario', ambito: 'peticiones' }
];
const CLAVE = 'sparrow_mock_sesion';
function actual(): Yo {
	const id = Number(sessionStorage.getItem(CLAVE));
	const u = USUARIOS.find((x) => x.id === id);
	if (!u) throw new ApiError(401, 'no_autenticado', 'No autenticado');
	return { ...u };
}
const tokens: Token[] = [];

/* ---------- peticiones con ciclo simulado ---------- */
interface Interna {
	p: Omit<Peticion, 'estado'>;
	t0: number;
	fijo?: { estado: EstadoPeticion; progreso?: number; eventos: [number, string, EstadoPeticion][] };
	indexador: string;
	tamano: number;
}
const FASES: [number, EstadoPeticion, string][] = [
	[0, 'aprobada', 'Petición aprobada automáticamente.'],
	[2, 'buscando', 'Buscando releases (dentro del presupuesto del indexador).'],
	[6, 'descargando', 'Magnet enviado al cliente de descarga.'],
	[46, 'disponible', 'Importada a la biblioteca.']
];
const peticiones: Interna[] = [];
let sigId = 1;

const semilla = (tipo: string, id: number) => semillas.find((x) => x.tipo === tipo && x.tmdb_id === id);
const raiz = (s: Semilla) => (s.anime ? 'Anime/' : '') + (s.tipo === 'pelicula' ? 'Peliculas' : 'Series');

function crear(s: Semilla, usuario: Yo, temporadas: number[] | null, t0: number, fijo?: Interna['fijo']): Interna {
	const id = sigId++;
	const i: Interna = {
		t0,
		fijo,
		indexador: id % 2 ? 'Tracker API' : 'Tracker web',
		tamano: (s.tipo === 'pelicula' ? 2.4 + (s.tmdb_id % 5) : 6.6 * (temporadas?.length ?? 1)) * 1024 ** 3,
		p: {
			id, obra_id: s.tmdb_id, usuario_id: usuario.id, usuario: usuario.usuario, motivo: null, temporadas: temporadas ?? [],
			creada: iso(t0), actualizada: iso(t0), aprobada_por: usuario.rol === 'admin' ? usuario.id : null,
			aprobada_en: usuario.rol === 'admin' ? iso(t0) : null,
			obra: { id: s.tmdb_id, tmdb_id: s.tmdb_id, tipo: s.tipo, titulo: s.titulo, anio: s.anio, poster: null, raiz: raiz(s) }
		}
	};
	peticiones.push(i);
	return i;
}

function fase(i: Interna) {
	if (i.fijo) return { estado: i.fijo.estado, progreso: i.fijo.progreso ?? (i.fijo.estado === 'disponible' ? 1 : 0), seg: 0 };
	const seg = (Date.now() - i.t0) / 1000;
	let estado: EstadoPeticion = 'aprobada';
	for (const [desde, e] of FASES) if (seg >= desde) estado = e;
	const progreso = estado === 'descargando' ? Math.min(0.99, (seg - 6) / 40) : estado === 'disponible' ? 1 : 0;
	return { estado, progreso, seg };
}

function materializar(i: Interna): Peticion {
	const f = fase(i);
	return { ...i.p, estado: f.estado, actualizada: iso(Date.now()) };
}

function descargaDe(i: Interna): Descarga | null {
	const f = fase(i);
	if (f.estado !== 'descargando' && f.estado !== 'disponible') return null;
	const s = semilla(i.p.obra!.tipo, i.p.obra!.tmdb_id)!;
	const nombre = s.titulo.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^A-Za-z0-9]+/g, '.').replace(/\.+$/, '')
		+ (s.tipo === 'serie' ? `.S${String(i.p.temporadas?.[0] ?? 1).padStart(2, '0')}` : `.${s.anio}`) + '.1080p.WEB-DL.ES-EN.x264';
	const bajando = f.estado === 'descargando';
	const vel = bajando ? (i.fijo ? 4.2 * 1024 ** 2 : i.tamano / 40) : 0;
	return {
		id: i.p.id, hash: (i.p.id * 2654435761).toString(16).padStart(40, '0'), obra_id: i.p.obra_id, episodio_id: null,
		indexador_id: i.indexador === 'Tracker API' ? 1 : 2, nombre, estado: bajando ? 'descargando' : 'sembrando',
		progreso: f.progreso, ratio: bajando ? 0.1 : 1.2, etiqueta: 'sparrow', creado: i.p.creada, actualizado: iso(Date.now()),
		tamano: i.tamano, velocidad_bps: vel, eta_segundos: bajando ? Math.round((i.tamano * (1 - f.progreso)) / vel) : null
	};
}

function eventosDe(i: Interna): Evento[] {
	const lista: [number, string, EstadoPeticion | 'pendiente'][] = i.fijo
		? i.fijo.eventos
		: FASES.filter(([d]) => fase(i).seg >= d).map(([d, e, m]) => [i.t0 + d * 1000, m, e]);
	const nombre = i.p.obra!.titulo;
	return [[i.t0, `Petición creada por ${i.p.usuario}.`, 'pendiente'] as const, ...lista]
		.map(([t, m, e], n) => ({
			id: i.p.id * 100 + n, tipo: `peticion.${e}`, nivel: e === 'fallida' ? 'error' : 'info', mensaje: m,
			obra_id: i.p.obra_id, datos: { peticion_id: i.p.id, titulo: nombre }, fecha: iso(t)
		}) as Evento)
		.reverse();
}

(function sembrar() {
	const ahora = Date.now();
	const min = (m: number) => ahora - m * 60_000;
	const demo = { ...USUARIOS[0] }, inv = { ...USUARIOS[1] };
	crear(semilla('pelicula', 1011)!, demo, null, min(90), {
		estado: 'buscando',
		eventos: [[min(90), 'Petición aprobada automáticamente.', 'aprobada'], [min(85), 'Presupuesto horario agotado en Tracker API. Reintento a las ' + new Date(min(-25)).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' }) + '.', 'buscando']]
	});
	crear(semilla('pelicula', 1007)!, demo, null, min(25), {
		estado: 'descargando', progreso: 0.63,
		eventos: [[min(25), 'Petición aprobada automáticamente.', 'aprobada'], [min(24), 'Buscando releases.', 'buscando'], [min(18), 'Magnet enviado al cliente de descarga.', 'descargando']]
	});
	crear(semilla('pelicula', 1008)!, demo, null, min(60 * 72), { estado: 'disponible', eventos: [[min(60 * 72 - 40), 'Importada a la biblioteca.', 'disponible']] });
	crear(semilla('serie', 2009)!, inv, [1], min(300), { estado: 'fallida', eventos: [[min(290), 'Sin releases que cumplan el perfil de calidad.', 'fallida']] });
	crear(semilla('serie', 2010)!, inv, [1, 2], min(12), { estado: 'pendiente', eventos: [] });
})();

// Persistencia de la demo: las peticiones creadas sobreviven a recargas (sessionStorage).
const CLAVE_PET = 'sparrow_mock_peticiones';
type Guardada = { tipo: string; tmdb_id: number; usuario: number; temporadas: number[] | null; t0: number; fijo?: Interna['fijo'] };
const SEMBRADAS = peticiones.length;
function guardar() {
	const g: Guardada[] = peticiones.slice(SEMBRADAS).map((i) => ({ tipo: i.p.obra!.tipo, tmdb_id: i.p.obra!.tmdb_id, usuario: i.p.usuario_id, temporadas: i.p.temporadas, t0: i.t0, fijo: i.fijo }));
	sessionStorage.setItem(CLAVE_PET, JSON.stringify(g));
}
for (const g of JSON.parse(sessionStorage.getItem(CLAVE_PET) ?? '[]') as Guardada[]) {
	const s = semilla(g.tipo, g.tmdb_id);
	const u = USUARIOS.find((x) => x.id === g.usuario);
	if (s && u) crear(s, u, g.temporadas, g.t0, g.fijo);
}

/* ---------- catálogo ---------- */
const ACTIVOS: EstadoPeticion[] = ['pendiente', 'aprobada', 'buscando', 'descargando'];
const ultimaDe = (tipo: string, id: number) => [...peticiones].reverse().find((i) => i.p.obra?.tipo === tipo && i.p.obra?.tmdb_id === id);

function estadoBiblioteca(s: Semilla): EstadoBiblioteca {
	const i = ultimaDe(s.tipo, s.tmdb_id);
	if (i) {
		const e = fase(i).estado;
		if (e === 'disponible') return s.tipo === 'serie' && s.estado !== 'disponible' ? 'parcial' : 'disponible';
		if (e === 'descargando') return 'descargando';
		if (ACTIVOS.includes(e)) return 'pedido';
	}
	return s.estado;
}

function item(s: Semilla): ItemCatalogo {
	const est = estadoBiblioteca(s);
	return {
		tmdb_id: s.tmdb_id, tipo: s.tipo, titulo: s.titulo, titulo_original: s.titulo_original, anio: s.anio,
		poster: null, fondo: null, nota: s.nota, obra_id: s.estado !== 'no_disponible' || ultimaDe(s.tipo, s.tmdb_id) ? s.tmdb_id : null,
		estado: est, anime: !!s.anime,
		en_emision: !!s.en_emision,
		faltan_emitidos: est === 'parcial' ? 2 : 0,
		proximo_episodio_fecha: s.en_emision ? new Date(Date.now() + 6 * 86400_000).toISOString().slice(0, 10) : null
	};
}

function puntuar(s: Semilla, q: string): number {
	const nombres = [s.titulo, s.titulo_original, ...(s.alternativos ?? [])].map(normalizar);
	const tokens = q.split(' ');
	let mejor = 0;
	nombres.forEach((n, idx) => {
		const peso = idx === 0 ? 1 : 0.8; // prioriza el título en español
		if (n === q) mejor = Math.max(mejor, 100 * peso);
		else if (n.startsWith(q)) mejor = Math.max(mejor, 80 * peso);
		else if (n.includes(q)) mejor = Math.max(mejor, 60 * peso);
		else if (tokens.every((t) => n.includes(t))) mejor = Math.max(mejor, 40 * peso);
	});
	if (/^\d{4}$/.test(q) && s.anio === Number(q)) mejor = Math.max(mejor, 30);
	return mejor;
}

const indexadores: Indexador[] = [
	{ id: 1, nombre: 'Tracker API', tipo: 'unit3d', activo: true, prioridad: 1, url_base: 'https://tracker-api.example/', secreto_ref: 'tracker_api', secreto_presente: true, perfil_huella: 'automatismo', presupuestos: [{ id: 10, ventana_segundos: 86400, max_consultas: 300, max_grabs: 10, intervalo_min_segundos: 2 }] },
	{ id: 2, nombre: 'Tracker web', tipo: 'manual', activo: true, prioridad: 2, url_base: 'https://tracker-web.example/', secreto_ref: 'tracker_web', secreto_presente: true, perfil_huella: 'automatismo', presupuestos: [{ id: 20, ventana_segundos: 86400, max_consultas: 300, max_grabs: 10, intervalo_min_segundos: 2 }] }
];

const clientesDescarga: ClienteDescarga[] = [
	{ id: 1, nombre: 'Transmission', tipo: 'transmission', url: 'http://torrent.lan:9091/transmission/rpc', secreto_ref: 'transmission', secreto_presente: true, prioridad: 25, activo: true,
		ajustes: { carpeta: '/downloads', categorias: { pelicula: { carpeta: '/downloads/peliculas', etiqueta: 'peliculas' }, serie: { carpeta: '/downloads/series', etiqueta: 'series' } }, mapeo_rutas: { remota: '/downloads', local: '/media/downloads' } } }
];
const ajustesMock: Record<string, unknown> = {
	'importacion.raices': { pelicula: '/media/peliculas', serie: '/media/series', anime_serie: '/media/anime' },
	'subtitulos.proveedores': ['opensubtitlescom', 'subtitulamos', 'gestdown', 'podnapisi'],
	'avisos.ha_activo': true,
	'avisos.ha_url': 'http://192.168.1.100:8123'
};

const PROVEEDORES_SUBS = [
	{ id: 'opensubtitlescom', nombre: 'OpenSubtitles.com', descripcion: 'La fuente más amplia, para películas y series. Necesita una cuenta (gratuita) guardada en el fichero de secretos del contenedor.', requiere_cuenta: true, credenciales_configuradas: false, limite_diario: 20 },
	{ id: 'subtitulamos', nombre: 'Subtitulamos', descripcion: 'Series en castellano. Sin cuenta.', requiere_cuenta: false, credenciales_configuradas: null, limite_diario: null },
	{ id: 'gestdown', nombre: 'Gestdown', descripcion: 'Series recientes a través de la API de Addic7ed. Sin cuenta.', requiere_cuenta: false, credenciales_configuradas: null, limite_diario: null },
	{ id: 'podnapisi', nombre: 'Podnapisi', descripcion: 'Base comunitaria amplia, películas y series. Sin cuenta.', requiere_cuenta: false, credenciales_configuradas: null, limite_diario: null }
];

export const apiMock: Api & { marca: string } = {
	marca: MARCA_MOCK,
	async estadoAuth() { return { configurado: true }; },
	async setup() { throw new ApiError(409, 'conflicto', 'Ya configurado'); },
	async login(usuario, password) {
		await espera(300);
		const nombre = usuario.trim().toLowerCase();
		const u = password === nombre ? USUARIOS.find((x) => x.usuario === nombre) : undefined;
		if (!u) throw new ApiError(401, 'no_autenticado', 'Usuario o contraseña incorrectos');
		sessionStorage.setItem(CLAVE, String(u.id));
		return actual();
	},
	async logout() { sessionStorage.removeItem(CLAVE); },
	async yo() { await espera(30); return actual(); },
	async cambiarPassword(_a, nueva) {
		if (nueva.length < 8) throw new ApiError(422, 'validacion', 'Mínimo 8 caracteres');
	},
	async tokens() { const yo = actual(); return pag(tokens.filter((t) => (t as Token & { u: number }).u === yo.id && !t.revocado)); },
	async crearToken(nombre, ambito, caduca_en = null) {
		const yo = actual();
		if (yo.rol !== 'admin' && ambito === 'admin') throw new ApiError(403, 'sin_permiso', 'Ámbito superior al de tu rol');
		const prefijo = Math.random().toString(36).slice(2, 10);
		const t = { id: tokens.length + 1, nombre: nombre || 'sin nombre', prefijo, ambito, caduca: caduca_en, ultimo_uso: null, revocado: false, creado: iso(Date.now()), u: yo.id };
		tokens.push(t);
		return { ...t, token: `spw_${prefijo}_${crypto.randomUUID().replace(/-/g, '')}` };
	},
	async revocarToken(id) { const t = tokens.find((x) => x.id === id); if (t) t.revocado = true; },

	async novedades() {
		actual(); await espera();
		return secciones.map((c) => ({ ...c, items: semillas.filter((x) => x.secciones.includes(c.id)).map(item) }));
	},
	async recomendaciones() {
		actual(); await espera();
		const conMotivo = (ids: number[], motivo: string) =>
			semillas.filter((x) => ids.includes(x.tmdb_id)).map((x) => ({ ...item(x), motivo }));
		return {
			generado_en: new Date().toISOString(),
			perfil: {
				obras: 422, series: 121, peliculas: 301, anime_series: 44, anime_peliculas: 15,
				nota_media: 7.17, generos_series: ['Animación', 'Comedia', 'Action & Adventure'],
				generos_peliculas: ['Aventura', 'Familia', 'Animación'], decadas: { '1980': 46, '1990': 64 },
				idiomas: { en: 323, ja: 60 }, semillas_series: ['Cheers'], semillas_anime: ['Dragon Ball'],
				semillas_peliculas: ['Regreso al futuro'], vistas_recientes: ['Tulsa King']
			},
			secciones: [
				{ id: 'rec_series', titulo: 'Series en tu línea', fija: true, items: conMotivo([2011], 'Porque tienes Cheers') },
				{ id: 'rec_anime', titulo: 'Anime en tu línea', fija: true, items: conMotivo([2010, 1003], 'Porque tienes Dragon Ball') }
			]
		};
	},
	async refrescarRecomendaciones() {
		actual(); await espera();
		return { encolado: true };
	},
	async masDeSeccion(clave, pagina) {
		actual(); await espera();
		// La demo no tiene más páginas que las de portada.
		return { items: [], pagina, total_paginas: pagina, total: 0 };
	},
	async trabajos(f = {}) {
		actual(); await espera(60);
		const ahora = Date.now();
		const lista = [
			{ id: 5, tipo: 'catalogo.actualizar_obra', estado: 'hecho' as const, prioridad: 0, intentos: 1, max_intentos: 3, programado_para: iso(ahora - 32 * 60_000), creado: iso(ahora - 32 * 60_000), iniciado: iso(ahora - 32 * 60_000), terminado: iso(ahora - 31 * 60_000), error: null },
			{ id: 4, tipo: 'peticiones.procesar', estado: 'fallido' as const, prioridad: 0, intentos: 3, max_intentos: 3, programado_para: iso(ahora - 95 * 60_000), creado: iso(ahora - 95 * 60_000), iniciado: iso(ahora - 90 * 60_000), terminado: iso(ahora - 88 * 60_000), error: 'Sin releases que cumplan el perfil de calidad.' },
			{ id: 3, tipo: 'descargas.seguimiento', estado: 'hecho' as const, prioridad: 0, intentos: 1, max_intentos: 3, programado_para: iso(ahora - 3 * 3600_000), creado: iso(ahora - 3 * 3600_000), iniciado: iso(ahora - 3 * 3600_000), terminado: iso(ahora - 3 * 3600_000 + 40_000), error: null }
		];
		return pag(lista.filter((t) => !f.estado || t.estado === f.estado));
	},
	async buscar(q, tipo) {
		actual(); await espera();
		const n = normalizar(q);
		if (!n) return pag([]);
		return pag(semillas.filter((x) => !tipo || x.tipo === tipo).map((x) => ({ x, p: puntuar(x, n) }))
			.filter((r) => r.p > 0).sort((a, b) => b.p - a.p || b.x.nota - a.x.nota).map((r) => item(r.x)));
	},
	async ficha(tipo, id): Promise<Ficha> {
		actual(); await espera();
		const s = semilla(tipo, id);
		if (!s) throw new ApiError(404, 'no_encontrado', 'Título no encontrado');
		const base = item(s);
		const ult = ultimaDe(tipo, id);
		const activa = ult && ACTIVOS.includes(fase(ult).estado) ? ult : null;
		const pedidas = new Set(activa?.p.temporadas ?? (ult && fase(ult).estado === 'disponible' ? ult.p.temporadas ?? [] : []));
		const n = s.temporadas?.length ?? 0;
		return {
			...base, resumen: s.resumen, generos: s.generos, duracion_min: s.duracion_min, fecha_estreno: `${s.anio}-01-01`,
			en_emision: !!s.en_emision, peticion_id: activa?.p.id ?? null,
			temporadas: (s.temporadas ?? []).map((episodios, k) => {
				const numero = k + 1;
				let estado: EstadoBiblioteca = s.estado === 'disponible' ? 'disponible' : s.estado === 'parcial' ? (numero < n ? 'disponible' : 'parcial') : 'no_disponible';
				if (pedidas.has(numero) && estado !== 'disponible') estado = activa ? (base.estado === 'descargando' ? 'descargando' : 'pedido') : 'disponible';
				return { numero, nombre: `Temporada ${numero}`, episodios, fecha_emision: null, estado, tmdb_temporadas: [numero], lista: [] };
			})
		};
	},

	async episodios(id, temporada) {
		actual(); await espera(200);
		const f = await apiMock.ficha('serie', id);
		const t = f.temporadas.find((x) => x.numero === temporada);
		if (!t) throw new ApiError(404, 'no_encontrado', 'Temporada no encontrada');
		return Array.from({ length: t.episodios }, (_, k) => ({
			temporada, numero: k + 1, tmdb_temporada: temporada, tmdb_numero: k + 1, absoluto: null,
			titulo: `Episodio ${k + 1}`, fecha_emision: null,
			estado: t.estado === 'parcial' ? (k < t.episodios / 2 ? 'disponible' : 'no_disponible') : t.estado
		}));
	},

	async peticiones(f = {}) {
		const yo = actual(); await espera();
		return pag(peticiones.filter((i) => yo.rol === 'admin' || i.p.usuario_id === yo.id).map(materializar)
			.filter((p) => !f.estado || p.estado === f.estado).sort((a, b) => b.creada.localeCompare(a.creada)));
	},
	async peticion(id) {
		actual();
		const i = peticiones.find((x) => x.p.id === id);
		if (!i) throw new ApiError(404, 'no_encontrado', 'Petición no encontrada');
		return materializar(i);
	},
	async pedir(np) {
		const yo = actual(); await espera(250);
		const s = semilla(np.tipo, np.tmdb_id);
		if (!s) throw new ApiError(404, 'no_encontrado', 'Título no encontrado');
		const ult = ultimaDe(np.tipo, np.tmdb_id);
		if (ult && ACTIVOS.includes(fase(ult).estado)) throw new ApiError(409, 'conflicto', 'Ya hay una petición activa para esta obra');
		const temporadas = s.tipo === 'serie' ? (np.temporadas?.length ? [...np.temporadas].sort((a, b) => a - b) : (s.temporadas ?? []).map((_, k) => k + 1)) : null;
		const i = crear(s, yo, temporadas, Date.now(), yo.rol === 'admin' ? undefined : { estado: 'pendiente', eventos: [] });
		guardar();
		return materializar(i);
	},
	async cancelarPeticion(id) {
		const i = peticiones.find((x) => x.p.id === id);
		if (i) i.fijo = { estado: 'rechazada', eventos: [[Date.now(), 'Cancelada por el usuario.', 'rechazada']] };
		guardar();
	},

	async descargas(f) {
		actual(); await espera(60);
		return pag(peticiones.filter((i) => !f.obra_id || i.p.obra_id === f.obra_id).map(descargaDe).filter((d): d is Descarga => !!d)
			.filter((d) => !f.estado || d.estado === f.estado));
	},
	async eventos(f) {
		actual(); await espera(60);
		return pag(peticiones.filter((i) => !f.obra_id || i.p.obra_id === f.obra_id).flatMap(eventosDe));
	},
	async indexadores() {
		actual();
		return pag(indexadores.map((i) => ({ ...i })));
	},
	async tiposIndexador() {
		return [
			{ tipo: 'unit3d', nombre: 'Tracker con API (token)', url_base: 'https://tracker-api.example/', secreto_ref: 'tracker_api', claves: ['token'], secreto_presente: true },
			{ tipo: 'identificado', nombre: 'Tracker de bajo impacto (login por formulario)', url_base: 'https://tracker-web.example/', secreto_ref: 'tracker_web', claves: ['usuario', 'password'], secreto_presente: true, perfil_huella: 'identificado' as const, presupuesto: { ventana_segundos: 86400, max_consultas: 30, max_grabs: 5, intervalo_min_segundos: 30 } },
			{ tipo: 'manual', nombre: 'Web con plantilla (ajustes.plantilla)', url_base: '', secreto_ref: null, claves: ['usuario', 'password'], secreto_presente: false }
		];
	},
	async crearIndexador(n) {
		if (actual().rol !== 'admin') throw new ApiError(403, 'sin_permiso', 'Solo admin');
		if (indexadores.some((i) => i.nombre === n.nombre)) throw new ApiError(409, 'conflicto', 'ya existe un indexador con ese nombre');
		const id = Math.max(0, ...indexadores.map((i) => i.id)) + 1;
		const presupuestos = (n.presupuestos ?? [{ ventana_segundos: 86400, max_consultas: 300, max_grabs: 10, intervalo_min_segundos: 2 }]).map((p, k) => ({ ...p, id: id * 10 + k }));
		const i: Indexador = { ...n, id, secreto_presente: !!n.secreto_ref, presupuestos };
		indexadores.push(i);
		return i;
	},
	async editarIndexador(id, c) {
		const i = indexadores.find((x) => x.id === id);
		if (!i) throw new ApiError(404, 'no_encontrado', 'Indexador no encontrado');
		Object.assign(i, c);
		return { ...i };
	},
	async borrarIndexador(id) {
		const k = indexadores.findIndex((x) => x.id === id);
		if (k >= 0) indexadores.splice(k, 1);
	},
	async probarIndexador(id) { return { id, estado: 'pendiente' }; },
	async ponerPresupuestos(id, p) {
		const i = indexadores.find((x) => x.id === id);
		if (i) i.presupuestos = p.map((x, k) => ({ ...x, id: id * 10 + k }));
		return p.map((x, k) => ({ ...x, id: id * 10 + k, usado_consultas: 0, usado_grabs: 0, libre_desde: null }));
	},
	async clientes() { actual(); return clientesDescarga.map((c) => ({ ...c })); },
	async tiposCliente() {
		return [
			{ tipo: 'transmission', nombre: 'Transmission (RPC)', url_ejemplo: 'http://localhost:9091/transmission/rpc', claves: ['usuario', 'password'], secreto_ref: 'transmission', secreto_presente: true },
			{ tipo: 'qbittorrent', nombre: 'qBittorrent (Web API v2)', url_ejemplo: 'http://localhost:8080', claves: ['usuario', 'password'], secreto_ref: 'qbittorrent', secreto_presente: false }
		];
	},
	async crearCliente(n) {
		if (actual().rol !== 'admin') throw new ApiError(403, 'sin_permiso', 'Solo admin');
		if (clientesDescarga.some((c) => c.nombre === n.nombre)) throw new ApiError(409, 'conflicto', 'ya existe un cliente con ese nombre');
		const c: ClienteDescarga = { ...n, id: Math.max(0, ...clientesDescarga.map((x) => x.id)) + 1, secreto_presente: n.secreto_ref === 'transmission' };
		clientesDescarga.push(c);
		return c;
	},
	async editarCliente(id, cambios) {
		const c = clientesDescarga.find((x) => x.id === id);
		if (!c) throw new ApiError(404, 'no_encontrado', 'Cliente no encontrado');
		Object.assign(c, cambios);
		return { ...c };
	},
	async borrarCliente(id) {
		const k = clientesDescarga.findIndex((x) => x.id === id);
		if (k >= 0) clientesDescarga.splice(k, 1);
	},
	async probarCliente(id) {
		await espera(400);
		const c = clientesDescarga.find((x) => x.id === id);
		return c?.secreto_presente ? { ok: true, version: c.tipo === 'transmission' ? '4.0.6 (rpc 17)' : 'v5.0.2 (api 2.11.2)', detalle: null }
			: { ok: false, version: null, detalle: 'Credenciales rechazadas' };
	},
	async ajustes() { actual(); return Object.entries(ajustesMock).map(([clave, valor]) => ({ clave, valor })); },
	async ajuste(clave) {
		actual();
		if (!(clave in ajustesMock)) throw new ApiError(404, 'no_encontrado', 'Ajuste no encontrado');
		return { clave, valor: ajustesMock[clave], defecto: false };
	},
	async ponerAjuste(clave, valor) {
		if (actual().rol !== 'admin') throw new ApiError(403, 'sin_permiso', 'Solo admin');
		ajustesMock[clave] = valor;
		return { clave, valor };
	},
	async subtitulos() {
		if (actual().rol !== 'admin') throw new ApiError(403, 'sin_permiso', 'Solo admin');
		const activos = ajustesMock['subtitulos.proveedores'] as string[];
		return PROVEEDORES_SUBS.map((p) => ({ ...p, activo: activos.includes(p.id) }));
	},
	async probarAviso() {
		if (actual().rol !== 'admin') throw new ApiError(403, 'sin_permiso', 'Solo admin');
		await espera(300);
		return ajustesMock['avisos.ha_activo']
			? { ok: true, detalle: 'Home Assistant aceptó el aviso' }
			: { ok: false, detalle: 'Los avisos están desactivados en los ajustes.' };
	},
	async presupuestos(id) {
		actual();
		return [{ id, ventana_segundos: 86400, max_consultas: 300, max_grabs: 10, intervalo_min_segundos: 2, usado_consultas: id === 1 ? 143 : 61, usado_grabs: id === 1 ? 4 : 1, libre_desde: null }];
	}
};
