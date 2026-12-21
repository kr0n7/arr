/**
 * Tipos de la API del núcleo (docs/API.md, rama claude/project-thread-cpiout).
 * JSON en snake_case. Lo marcado PROVISIONAL aún no está en el contrato
 * (catálogo TMDB, campos embebidos) y se ajustará cuando se publique.
 */

export type TipoObra = 'pelicula' | 'serie';
export type Rol = 'admin' | 'usuario';
export type Ambito = 'admin' | 'peticiones' | 'lectura';

export interface Paginado<T> {
	items: T[];
	total: number;
	limite: number;
	desplazamiento: number;
}

export interface ErrorApi {
	detail: string;
	codigo: string; // no_autenticado, sin_permiso, no_encontrado, conflicto, validacion, demasiados_intentos, presupuesto_agotado
}

/* ---------- Acceso ---------- */

export interface Usuario {
	id: number;
	usuario: string;
	rol: Rol;
	activo?: boolean;
}

export interface Yo extends Usuario {
	ambito: Ambito;
}

export interface Token {
	id: number;
	nombre: string;
	prefijo: string;
	ambito: Ambito;
	caduca: string | null;
	ultimo_uso: string | null;
	revocado: boolean;
	creado: string;
}

export interface TokenCreado extends Token {
	token: string; // en claro, solo una vez
}

/* ---------- Catálogo (/api/v1/catalogo/*, docs/CATALOGO.md, rama claude/project-thread-3lxlh7) ---------- */

/** Estado del título en la biblioteca local, calculado por el backend. */
/** vigilado = la sigue Sparrow (o la seguía Sonarr/Radarr) sin que nadie la haya pedido. */
export type EstadoBiblioteca = 'no_disponible' | 'vigilado' | 'pedido' | 'descargando' | 'parcial' | 'disponible';

export interface ItemCatalogo {
	tmdb_id: number;
	tipo: TipoObra;
	titulo: string; // es-ES
	titulo_original: string;
	anio: number | null;
	poster: string | null; // ruta TMDB (/abc.jpg) o URL absoluta
	fondo: string | null;
	nota: number | null; // 0-10
	obra_id: number | null; // si ya existe en catalogo.obra
	estado: EstadoBiblioteca;
	anime: boolean;
	sinopsis?: string;
	popularidad?: number;
	en_biblioteca?: boolean;
	coincide_con?: string; // alias que encajó con la búsqueda
	// Detalle del estado (series en biblioteca): sigue en emisión, emitidos que
	// faltan y fecha (ISO) del próximo episodio, si se conoce.
	en_emision?: boolean;
	faltan_emitidos?: number;
	proximo_episodio_fecha?: string | null;
	motivo?: string | null; // por qué se recomienda (solo en recomendaciones)
	// Cruce por título (recomendaciones): otra edición suya o parcial a completar.
	otra_edicion_anio?: number | null; // ya tienes otra edición, la de este año
	completar_tmdb_id?: number | null; // parcial por otra edición: id de tu obra a completar
	faltan_temporadas?: number[]; // temporadas con episodios emitidos sin fichero
}

/** Página de un listado del catálogo (forma de catalogo.Pagina del backend). */
export interface PaginaCatalogo {
	items: ItemCatalogo[];
	pagina: number;
	total_paginas: number;
	total: number;
}

export interface Seccion {
	id: string;
	titulo: string;
	items: ItemCatalogo[];
	fija?: boolean; // sin «Ver más»: sección calculada (recomendaciones)
}

/** Resumen del perfil de gustos que acompaña a las recomendaciones. */
export interface PerfilGustos {
	obras: number;
	series: number;
	peliculas: number;
	anime_series: number;
	anime_peliculas: number;
	nota_media: number | null;
	generos_series: string[];
	generos_peliculas: string[];
	decadas: Record<string, number>;
	idiomas: Record<string, number>;
	semillas_series: string[];
	semillas_anime: string[];
	semillas_peliculas: string[];
	vistas_recientes: string[];
}

export interface RespuestaRecomendaciones {
	generado_en: string | null;
	perfil: PerfilGustos | null;
	secciones: Seccion[];
}

/** Episodio como sale en la ficha: numeración oficial si la serie tiene mapa de temporadas;
 * tmdb_temporada/tmdb_numero es lo que se manda al pedirlo. */
export interface EpisodioFicha {
	temporada: number;
	numero: number;
	tmdb_temporada: number;
	tmdb_numero: number;
	absoluto: number | null;
	titulo: string | null;
	fecha_emision: string | null;
	estado: EstadoBiblioteca;
}

export interface TemporadaFicha {
	numero: number; // oficial si hay mapa (la boticaria: 3 aunque TMDB tenga 1)
	nombre: string;
	episodios: number;
	fecha_emision: string | null;
	estado: EstadoBiblioteca;
	faltan_emitidos?: number; // emitidos que se siguen y no tienen fichero
	proximo_episodio?: string | null; // fecha ISO del siguiente episodio, si se conoce
	tmdb_temporadas: number[];
	lista: EpisodioFicha[]; // vacía = cargar con api.episodios()
}

export interface EpisodioRef {
	temporada: number; // numeración TMDB
	numero: number;
}

export interface Ficha extends ItemCatalogo {
	resumen: string;
	generos: string[];
	duracion_min: number | null;
	fecha_estreno: string | null;
	en_emision: boolean;
	temporadas: TemporadaFicha[]; // vacío en películas; puede incluir la 0 (especiales)
	peticion_id: number | null; // petición activa, si la hay
	estado_tmdb?: string;
	idioma_original?: string;
}

/* ---------- Peticiones ---------- */

export type EstadoPeticion = 'pendiente' | 'aprobada' | 'buscando' | 'descargando' | 'disponible' | 'rechazada' | 'fallida';

/** Resumen de la obra embebido en la petición (el núcleo envía ObraOut, superconjunto). */
export interface ObraResumen {
	id: number;
	tmdb_id: number;
	tipo: TipoObra;
	titulo: string;
	anio: number | null;
	poster: string | null;
	raiz: string | null;
}

export interface Peticion {
	id: number;
	obra_id: number;
	usuario_id: number;
	estado: EstadoPeticion;
	motivo: string | null;
	temporadas: number[]; // [] = película o serie completa
	episodios?: EpisodioRef[]; // sueltos (numeración TMDB)
	creada: string;
	actualizada: string;
	aprobada_por: number | null;
	aprobada_en: string | null;
	obra?: ObraResumen;
	usuario?: string; // nombre
	// Estado de la obra en la biblioteca, con detalle (lo rellena la API).
	estado_biblioteca?: EstadoBiblioteca | null;
	en_emision?: boolean;
	faltan_emitidos?: number;
	proximo_episodio_fecha?: string | null;
}

/* ---------- Trabajos (cola del sistema) ---------- */

export type EstadoTrabajo = 'pendiente' | 'en_curso' | 'hecho' | 'fallido' | 'cancelado';

export interface Trabajo {
	id: number;
	tipo: string;
	estado: EstadoTrabajo;
	prioridad: number;
	intentos: number;
	max_intentos: number;
	programado_para: string;
	creado: string;
	iniciado: string | null;
	terminado: string | null;
	error: string | null;
}

export interface NuevaPeticion {
	tmdb_id: number;
	tipo: TipoObra;
	temporadas?: number[]; // temporadas TMDB completas
	episodios?: EpisodioRef[]; // episodios sueltos (numeración TMDB)
}

/* ---------- Descargas, eventos, indexadores ---------- */

export type EstadoDescarga = 'encolada' | 'descargando' | 'sembrando' | 'importada' | 'fallida' | 'eliminada';

export interface Descarga {
	id: number;
	hash: string;
	obra_id: number;
	episodio_id: number | null;
	indexador_id: number | null;
	nombre: string;
	estado: EstadoDescarga;
	progreso: number; // 0-1
	ratio: number | null;
	etiqueta: string | null;
	creado: string;
	actualizado: string;
	tamano?: number | null; // bytes, null si no hay dato
	velocidad_bps?: number | null;
	eta_segundos?: number | null;
}

export interface Evento {
	id: number;
	tipo: string;
	nivel: 'info' | 'aviso' | 'error';
	mensaje: string;
	obra_id: number | null;
	datos: Record<string, unknown> | null;
	fecha: string;
}

export type PerfilHuella = 'automatismo' | 'usuario' | 'identificado';

export interface PresupuestoIn {
	ventana_segundos: number;
	max_consultas: number | null;
	max_grabs: number | null;
	intervalo_min_segundos: number;
}

export interface Indexador {
	id: number;
	nombre: string;
	tipo: string;
	activo: boolean;
	prioridad: number;
	url_base?: string;
	secreto_ref?: string | null;
	secreto_presente?: boolean;
	perfil_huella?: PerfilHuella;
	ajustes?: Record<string, unknown>;
	presupuestos?: (PresupuestoIn & { id: number })[];
}

export interface NuevoIndexador {
	nombre: string;
	tipo: string;
	url_base: string;
	secreto_ref: string | null;
	perfil_huella: PerfilHuella;
	prioridad: number;
	activo: boolean;
	ajustes?: Record<string, unknown>;
	presupuestos?: PresupuestoIn[];
}

export interface TipoIndexador {
	tipo: string;
	nombre: string;
	url_base: string;
	secreto_ref: string | null;
	claves: string[];
	secreto_presente: boolean;
	perfil_huella?: PerfilHuella;
	presupuesto?: PresupuestoIn;
}

export interface PresupuestoUso {
	id: number;
	ventana_segundos: number;
	max_consultas: number | null;
	max_grabs: number | null;
	intervalo_min_segundos: number;
	usado_consultas: number;
	usado_grabs: number;
	libre_desde: string | null;
}

export type TipoClienteDescarga = 'transmission' | 'qbittorrent';
export type TipoObraCarpeta = 'pelicula' | 'serie';

export interface AjustesClienteDescarga {
	usuario?: string | null;
	carpeta?: string | null;
	categorias?: Partial<Record<TipoObraCarpeta, { carpeta?: string | null; etiqueta?: string | null }>>;
	mapeo_rutas?: { remota: string; local: string } | null;
}

export interface ClienteDescarga {
	id: number;
	nombre: string;
	tipo: TipoClienteDescarga;
	url: string;
	secreto_ref: string | null;
	secreto_presente: boolean;
	ajustes: AjustesClienteDescarga;
	prioridad: number;
	activo: boolean;
}

export interface NuevoClienteDescarga {
	nombre: string;
	tipo: TipoClienteDescarga;
	url: string;
	secreto_ref: string | null;
	ajustes: AjustesClienteDescarga;
	prioridad: number;
	activo: boolean;
}

export interface TipoCliente {
	tipo: TipoClienteDescarga;
	nombre: string;
	url_ejemplo: string;
	claves: string[];
	secreto_ref: string;
	secreto_presente: boolean;
}

export interface PruebaCliente {
	ok: boolean;
	version: string | null;
	detalle: string | null;
}

export interface Ajuste {
	clave: string;
	valor: unknown;
}

/** Fuente (indexador) de subtítulos y su estado, de /sistema/subtitulos. */
export interface ProveedorSubtitulos {
	id: string;
	nombre: string;
	descripcion: string;
	activo: boolean;
	requiere_cuenta: boolean;
	/** Solo si requiere cuenta: si hay credenciales guardadas (nunca el valor). */
	credenciales_configuradas: boolean | null;
	limite_diario: number | null;
}

export interface AvisoPrueba {
	ok: boolean;
	detalle: string;
}

/** importacion.raices: carpetas de la biblioteca vistas desde el contenedor. */
export interface Raices {
	pelicula: string;
	serie: string;
	anime_pelicula?: string | null;
	anime_serie?: string | null;
}
