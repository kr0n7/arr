import type {
	Ajuste, AvisoPrueba, ClienteDescarga, NuevoClienteDescarga, PruebaCliente, ProveedorSubtitulos, TipoCliente,
	Descarga, EpisodioFicha, ErrorApi, Evento, Ficha, Indexador, NuevaPeticion, NuevoIndexador, Paginado, PaginaCatalogo, Peticion,
	PresupuestoIn, PresupuestoUso, TipoIndexador, Seccion, RespuestaRecomendaciones, TipoObra, Token, TokenCreado, Ambito, ItemCatalogo, Trabajo, Yo
} from './tipos.ts';

export class ApiError extends Error {
	constructor(public estado: number, public codigo: string, mensaje: string) {
		super(mensaje);
	}
}

/** Todo lo que la GUI pide al backend. Implementaciones: HTTP real y mock en navegador. */
export interface Api {
	// acceso
	estadoAuth(): Promise<{ configurado: boolean }>;
	setup(usuario: string, password: string): Promise<Yo>;
	login(usuario: string, password: string): Promise<Yo>;
	logout(): Promise<void>;
	yo(): Promise<Yo>;
	cambiarPassword(actual: string, nueva: string): Promise<void>;
	tokens(): Promise<Paginado<Token>>;
	crearToken(nombre: string, ambito: Ambito, caduca_en?: string | null): Promise<TokenCreado>;
	revocarToken(id: number): Promise<void>;
	// catálogo (PROVISIONAL)
	novedades(): Promise<Seccion[]>;
	/** Estanterías personalizadas desde la biblioteca (trabajo semanal). */
	recomendaciones(): Promise<RespuestaRecomendaciones>;
	refrescarRecomendaciones(): Promise<{ encolado: boolean }>;
	/** Página siguiente de una sección de novedades (para «Ver más»). */
	masDeSeccion(clave: string, pagina: number): Promise<PaginaCatalogo>;
	buscar(q: string, tipo?: TipoObra): Promise<Paginado<ItemCatalogo>>;
	ficha(tipo: TipoObra, tmdbId: number): Promise<Ficha>;
	episodios(tmdbId: number, temporada: number): Promise<EpisodioFicha[]>;
	// trabajos del sistema (cola)
	trabajos(filtro?: { estado?: string }): Promise<Paginado<Trabajo>>;
	// peticiones
	peticiones(filtro?: { estado?: string }): Promise<Paginado<Peticion>>;
	peticion(id: number): Promise<Peticion>;
	pedir(p: NuevaPeticion): Promise<Peticion>;
	cancelarPeticion(id: number): Promise<void>;
	// seguimiento
	descargas(filtro: { obra_id?: number; estado?: string }): Promise<Paginado<Descarga>>;
	eventos(filtro: { obra_id?: number; tipo?: string }): Promise<Paginado<Evento>>;
	indexadores(): Promise<Paginado<Indexador>>;
	presupuestos(indexadorId: number): Promise<PresupuestoUso[]>;
	// indexadores (admin)
	tiposIndexador(): Promise<TipoIndexador[]>;
	crearIndexador(i: NuevoIndexador): Promise<Indexador>;
	editarIndexador(id: number, cambios: Partial<NuevoIndexador>): Promise<Indexador>;
	borrarIndexador(id: number): Promise<void>;
	probarIndexador(id: number): Promise<{ id: number; estado: string }>;
	ponerPresupuestos(id: number, p: PresupuestoIn[]): Promise<PresupuestoUso[]>;
	// clientes de descarga (admin para escribir)
	clientes(): Promise<ClienteDescarga[]>;
	tiposCliente(): Promise<TipoCliente[]>;
	crearCliente(c: NuevoClienteDescarga): Promise<ClienteDescarga>;
	editarCliente(id: number, cambios: Partial<NuevoClienteDescarga>): Promise<ClienteDescarga>;
	borrarCliente(id: number): Promise<void>;
	probarCliente(id: number): Promise<PruebaCliente>;
	// ajustes del sistema (admin)
	ajustes(): Promise<Ajuste[]>;
	ajuste(clave: string): Promise<Ajuste & { defecto: boolean }>;
	ponerAjuste(clave: string, valor: unknown): Promise<Ajuste>;
	// fuentes de subtítulos y avisos a Home Assistant (admin)
	subtitulos(): Promise<ProveedorSubtitulos[]>;
	probarAviso(): Promise<AvisoPrueba>;
}

const qs = (o: Record<string, unknown>) => {
	const p = new URLSearchParams();
	for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
	return p.size ? `?${p}` : '';
};

/** Cliente HTTP contra /api/v1. Cookie de sesión + cabecera anti-CSRF en escrituras (§2.1). */
export function crearApiHttp(base = '/api/v1', token?: string): Api {
	async function req<T>(metodo: string, ruta: string, cuerpo?: unknown): Promise<T> {
		const h = new Headers({ accept: 'application/json' });
		if (token) h.set('authorization', `Bearer ${token}`);
		else if (metodo !== 'GET') h.set('x-requested-with', 'sparrow');
		if (cuerpo !== undefined) h.set('content-type', 'application/json');
		const r = await fetch(base + ruta, {
			method: metodo,
			headers: h,
			credentials: 'same-origin',
			body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo)
		});
		if (!r.ok) {
			const e = (await r.json().catch(() => null)) as Partial<ErrorApi> | null;
			throw new ApiError(r.status, e?.codigo ?? 'error', e?.detail ?? r.statusText);
		}
		return (r.status === 204 ? undefined : await r.json()) as T;
	}
	const get = <T>(r: string) => req<T>('GET', r);
	// El núcleo devuelve Yo como { usuario: UsuarioOut, ambito, via } (docs/API.md); la GUI lo usa plano.
	type YoApi = { usuario: { id: number; usuario: string; rol: Yo['rol']; activo?: boolean }; ambito: Ambito };
	const yoPlano = async (p: Promise<YoApi>): Promise<Yo> => {
		const r = await p;
		return { ...r.usuario, ambito: r.ambito };
	};

	return {
		estadoAuth: () => get('/auth/estado'),
		setup: (usuario, password) => yoPlano(req('POST', '/auth/setup', { usuario, password })),
		login: (usuario, password) => yoPlano(req('POST', '/auth/login', { usuario, password })),
		logout: () => req('POST', '/auth/logout'),
		yo: () => yoPlano(get('/auth/yo')),
		cambiarPassword: (actual, nueva) => req('POST', '/auth/password', { actual, nueva }),
		tokens: () => get('/tokens'),
		crearToken: (nombre, ambito, caduca_en = null) => req('POST', '/tokens', { nombre, ambito, caduca_en }),
		revocarToken: (id) => req('DELETE', `/tokens/${id}`),

		novedades: () => get('/catalogo/novedades'),
		recomendaciones: () => get('/catalogo/recomendaciones'),
		refrescarRecomendaciones: () => req('POST', '/catalogo/recomendaciones/refrescar'),
		masDeSeccion: (clave, pagina) =>
			clave === 'tendencias'
				? get(`/catalogo/tendencias${qs({ pagina, ventana: 'week' })}`)
				: get(`/catalogo/listados/${encodeURIComponent(clave)}${qs({ pagina })}`),
		trabajos: (f = {}) => get(`/trabajos${qs({ ...f, limite: 100 })}`),
		buscar: (q, tipo) => get(`/catalogo/buscar${qs({ q, tipo })}`),
		ficha: (tipo, id) => get(`/catalogo/${tipo}/${id}`),
		episodios: (id, temporada) => get(`/catalogo/serie/${id}/episodios${qs({ temporada })}`),

		peticiones: (f = {}) => get(`/peticiones${qs({ ...f, limite: 200 })}`),
		peticion: (id) => get(`/peticiones/${id}`),
		pedir: (p) => req('POST', '/peticiones', p),
		cancelarPeticion: (id) => req('DELETE', `/peticiones/${id}`),

		descargas: (f) => get(`/descargas${qs(f)}`),
		eventos: (f) => get(`/sistema/eventos${qs(f)}`),
		// /indexadores devuelve una lista, no una página
		indexadores: async () => {
			const items = await get<Indexador[]>('/indexadores');
			return { items, total: items.length, limite: items.length, desplazamiento: 0 };
		},
		presupuestos: (id) => get(`/indexadores/${id}/presupuestos`),
		tiposIndexador: () => get('/indexadores/tipos'),
		crearIndexador: (i) => req('POST', '/indexadores', i),
		editarIndexador: (id, c) => req('PATCH', `/indexadores/${id}`, c),
		borrarIndexador: (id) => req('DELETE', `/indexadores/${id}`),
		probarIndexador: (id) => req('POST', `/indexadores/${id}/probar`),
		ponerPresupuestos: (id, p) => req('PUT', `/indexadores/${id}/presupuestos`, p),

		clientes: () => get('/clientes'),
		tiposCliente: () => get('/clientes/tipos'),
		crearCliente: (c) => req('POST', '/clientes', c),
		editarCliente: (id, c) => req('PATCH', `/clientes/${id}`, c),
		borrarCliente: (id) => req('DELETE', `/clientes/${id}`),
		probarCliente: (id) => req('POST', `/clientes/${id}/probar`),

		ajustes: () => get('/sistema/ajustes'),
		ajuste: (clave) => get(`/sistema/ajustes/${encodeURIComponent(clave)}`),
		ponerAjuste: (clave, valor) => req('PUT', `/sistema/ajustes/${encodeURIComponent(clave)}`, { valor }),
		subtitulos: () => get('/sistema/subtitulos'),
		probarAviso: () => req('POST', '/sistema/avisos/probar')
	};
}
