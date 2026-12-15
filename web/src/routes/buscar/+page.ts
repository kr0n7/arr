import { api, type TipoObra } from '#lib/api/index.ts';

export const load = async ({ url }) => {
	const q = url.searchParams.get('q') ?? '';
	const t = url.searchParams.get('tipo');
	const tipo = t === 'pelicula' || t === 'serie' ? (t as TipoObra) : undefined;
	const resultados = q.trim() ? (await api.buscar(q, tipo)).items : [];
	return { q, tipo, resultados };
};
