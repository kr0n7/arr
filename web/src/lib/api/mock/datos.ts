import type { EstadoBiblioteca, TipoObra } from '../tipos.ts';

/**
 * Catálogo simulado. Títulos reales con su nombre en España para probar la
 * búsqueda en español; los ids NO son ids reales de TMDB y las sinopsis son
 * resúmenes propios.
 */
export interface Semilla {
	tipo: TipoObra;
	tmdb_id: number;
	titulo: string;
	titulo_original: string;
	alternativos?: string[];
	anio: number;
	generos: string[];
	resumen: string;
	duracion_min: number;
	estado: EstadoBiblioteca;
	anime?: boolean;
	en_emision?: boolean;
	temporadas?: number[]; // nº de episodios por temporada
	nota: number;
	secciones: string[];
}

const s = (x: Semilla) => x;

export const semillas: Semilla[] = [
	s({ tipo: 'pelicula', tmdb_id: 1001, titulo: 'Dune: Parte dos', titulo_original: 'Dune: Part Two', anio: 2024, generos: ['Ciencia ficción', 'Aventura'], resumen: 'Paul Atreides se une a los Fremen mientras busca venganza contra quienes destruyeron a su familia.', duracion_min: 166, estado: 'disponible', nota: 8.2, secciones: ['tendencias', 'peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1002, titulo: 'La sociedad de la nieve', titulo_original: 'La sociedad de la nieve', anio: 2023, generos: ['Drama', 'Historia'], resumen: 'Un equipo de rugby uruguayo sobrevive durante semanas en los Andes tras estrellarse su avión.', duracion_min: 144, estado: 'disponible', nota: 8.0, secciones: ['peliculas', 'espanolas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1003, titulo: 'El chico y la garza', titulo_original: '君たちはどう生きるか', alternativos: ['The Boy and the Heron'], anio: 2023, generos: ['Animación', 'Fantasía'], resumen: 'Tras perder a su madre, un niño sigue a una garza parlante hasta un mundo fantástico.', duracion_min: 124, estado: 'no_disponible', anime: true, nota: 7.5, secciones: ['anime', 'peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1004, titulo: 'Robot salvaje', titulo_original: 'The Wild Robot', anio: 2024, generos: ['Animación', 'Aventura'], resumen: 'Una robot naufraga en una isla deshabitada y aprende a sobrevivir adoptando a una cría de ganso.', duracion_min: 102, estado: 'no_disponible', nota: 8.3, secciones: ['tendencias', 'peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1005, titulo: 'Cónclave', titulo_original: 'Conclave', anio: 2024, generos: ['Drama', 'Suspense'], resumen: 'Un cardenal dirige la elección de un nuevo papa y descubre secretos que pueden cambiarlo todo.', duracion_min: 120, estado: 'no_disponible', nota: 7.2, secciones: ['tendencias', 'peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1006, titulo: 'El 47', titulo_original: 'El 47', anio: 2024, generos: ['Drama'], resumen: 'Un conductor de autobús de Barcelona se rebela para llevar la línea 47 hasta su barrio.', duracion_min: 110, estado: 'no_disponible', nota: 7.4, secciones: ['espanolas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1007, titulo: 'Del revés 2 (Inside Out 2)', titulo_original: 'Inside Out 2', alternativos: ['Intensamente 2'], anio: 2024, generos: ['Animación', 'Familia'], resumen: 'Riley entra en la adolescencia y nuevas emociones llegan al cuartel general.', duracion_min: 96, estado: 'no_disponible', nota: 7.6, secciones: ['tendencias', 'peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1008, titulo: 'Oppenheimer', titulo_original: 'Oppenheimer', anio: 2023, generos: ['Drama', 'Historia'], resumen: 'La historia del físico que dirigió el proyecto que creó la primera bomba atómica.', duracion_min: 180, estado: 'disponible', nota: 8.1, secciones: ['peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1009, titulo: 'Pobres criaturas', titulo_original: 'Poor Things', anio: 2023, generos: ['Comedia', 'Fantasía'], resumen: 'Una joven devuelta a la vida por un científico excéntrico se lanza a descubrir el mundo.', duracion_min: 141, estado: 'no_disponible', nota: 7.8, secciones: ['peliculas'] }),
	s({ tipo: 'pelicula', tmdb_id: 1010, titulo: 'Anora', titulo_original: 'Anora', anio: 2024, generos: ['Comedia', 'Drama'], resumen: 'Una bailarina de Brooklyn se casa por impulso con el hijo de un oligarca ruso.', duracion_min: 139, estado: 'no_disponible', nota: 7.1, secciones: ['estrenos'] }),
	s({ tipo: 'pelicula', tmdb_id: 1011, titulo: 'Gladiator II', titulo_original: 'Gladiator II', anio: 2024, generos: ['Acción', 'Aventura'], resumen: 'Lucio es obligado a luchar en el Coliseo años después de la muerte de Máximo.', duracion_min: 148, estado: 'no_disponible', nota: 6.8, secciones: ['estrenos', 'tendencias'] }),
	s({ tipo: 'pelicula', tmdb_id: 1012, titulo: 'Wicked', titulo_original: 'Wicked', anio: 2024, generos: ['Fantasía', 'Musical'], resumen: 'La historia de la amistad entre Elphaba y Glinda antes de la llegada de Dorothy a Oz.', duracion_min: 160, estado: 'no_disponible', nota: 7.2, secciones: ['estrenos'] }),
	s({ tipo: 'serie', tmdb_id: 2001, titulo: 'Shōgun', titulo_original: 'Shōgun', alternativos: ['Shogun'], anio: 2024, generos: ['Drama', 'Historia'], resumen: 'Un navegante inglés naufraga en el Japón feudal y queda atrapado en la lucha por el poder.', duracion_min: 58, estado: 'disponible', temporadas: [10], nota: 8.6, secciones: ['tendencias', 'series'] }),
	s({ tipo: 'serie', tmdb_id: 2002, titulo: 'Separación', titulo_original: 'Severance', anio: 2022, generos: ['Drama', 'Misterio'], resumen: 'Empleados con la memoria dividida entre el trabajo y su vida privada descubren qué oculta su empresa.', duracion_min: 50, estado: 'parcial', en_emision: true, temporadas: [9, 10], nota: 8.4, secciones: ['tendencias', 'series'] }),
	s({ tipo: 'serie', tmdb_id: 2003, titulo: 'El problema de los 3 cuerpos', titulo_original: '3 Body Problem', alternativos: ['El problema de los tres cuerpos'], anio: 2024, generos: ['Ciencia ficción', 'Drama'], resumen: 'Un grupo de científicos se enfrenta a una amenaza que llega desde fuera del sistema solar.', duracion_min: 55, estado: 'no_disponible', temporadas: [8], nota: 7.5, secciones: ['series'] }),
	s({ tipo: 'serie', tmdb_id: 2004, titulo: 'La casa de papel', titulo_original: 'La casa de papel', alternativos: ['Money Heist'], anio: 2017, generos: ['Crimen', 'Drama'], resumen: 'Un misterioso profesor reúne a ocho atracadores para asaltar la Fábrica Nacional de Moneda y Timbre.', duracion_min: 50, estado: 'disponible', temporadas: [13, 9, 8, 8, 10], nota: 8.2, secciones: ['espanolas', 'series'] }),
	s({ tipo: 'serie', tmdb_id: 2005, titulo: 'Berlín', titulo_original: 'Berlín', alternativos: ['Berlin'], anio: 2023, generos: ['Crimen', 'Comedia'], resumen: 'Berlín y su banda preparan un golpe millonario en París antes de los hechos de La casa de papel.', duracion_min: 55, estado: 'no_disponible', temporadas: [8], nota: 7.3, secciones: ['espanolas'] }),
	s({ tipo: 'serie', tmdb_id: 2006, titulo: 'Arcane', titulo_original: 'Arcane', anio: 2021, generos: ['Animación', 'Acción'], resumen: 'Dos hermanas acaban en bandos opuestos del conflicto entre Piltover y Zaun.', duracion_min: 40, estado: 'disponible', temporadas: [9, 9], nota: 8.8, secciones: ['series'] }),
	s({ tipo: 'serie', tmdb_id: 2007, titulo: 'Frieren: Más allá del final del viaje', titulo_original: '葬送のフリーレン', alternativos: ['Sousou no Frieren', "Frieren: Beyond Journey's End"], anio: 2023, generos: ['Animación', 'Fantasía'], resumen: 'Una elfa maga revisita el mundo tras derrotar al rey demonio y aprende qué significaron sus compañeros.', duracion_min: 24, estado: 'parcial', anime: true, en_emision: true, temporadas: [28, 12], nota: 8.9, secciones: ['anime', 'tendencias'] }),
	s({ tipo: 'serie', tmdb_id: 2008, titulo: 'The Last of Us', titulo_original: 'The Last of Us', anio: 2023, generos: ['Drama', 'Ciencia ficción'], resumen: 'Un contrabandista escolta a una adolescente a través de unos Estados Unidos devastados por una infección.', duracion_min: 55, estado: 'parcial', en_emision: true, temporadas: [9, 7], nota: 8.6, secciones: ['series'] }),
	s({ tipo: 'serie', tmdb_id: 2009, titulo: 'Entrevías', titulo_original: 'Entrevías', alternativos: ['Entrevias'], anio: 2022, generos: ['Drama', 'Crimen'], resumen: 'Un exmilitar con una ferretería en un barrio de Madrid se enfrenta a quienes amenazan a su nieta.', duracion_min: 50, estado: 'no_disponible', temporadas: [13, 9, 8, 8], nota: 7.4, secciones: ['espanolas'] }),
	s({ tipo: 'serie', tmdb_id: 2010, titulo: 'Dan Da Dan', titulo_original: 'ダンダダン', alternativos: ['Dandadan'], anio: 2024, generos: ['Animación', 'Comedia'], resumen: 'Una chica que cree en fantasmas y un chico que cree en alienígenas descubren que ambos existen.', duracion_min: 24, estado: 'no_disponible', anime: true, en_emision: true, temporadas: [12, 12], nota: 8.6, secciones: ['anime', 'estrenos'] }),
	s({ tipo: 'serie', tmdb_id: 2011, titulo: 'The Bear', titulo_original: 'The Bear', alternativos: ['El oso'], anio: 2022, generos: ['Comedia', 'Drama'], resumen: 'Un chef de alta cocina vuelve a Chicago para hacerse cargo del local de bocadillos de su familia.', duracion_min: 32, estado: 'no_disponible', en_emision: true, temporadas: [8, 10, 10], nota: 8.1, secciones: ['series', 'estrenos'] })
];

export const secciones = [
	{ id: 'tendencias', titulo: 'Tendencias esta semana' },
	{ id: 'estrenos', titulo: 'Próximos y recientes' },
	{ id: 'peliculas', titulo: 'Películas populares' },
	{ id: 'series', titulo: 'Series populares' },
	{ id: 'espanolas', titulo: 'Producción española' },
	{ id: 'anime', titulo: 'Anime' }
];
