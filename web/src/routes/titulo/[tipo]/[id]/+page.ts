import { error } from '@sveltejs/kit';
import { api, ApiError } from '#lib/api/index.ts';

export const load = async ({ params }) => {
	if (params.tipo !== 'pelicula' && params.tipo !== 'serie') error(404, 'No encontrado');
	try {
		const ficha = await api.ficha(params.tipo, Number(params.id));
		const peticion = ficha.peticion_id ? await api.peticion(ficha.peticion_id).catch(() => null) : null;
		return { ficha, peticion };
	} catch (e) {
		if (e instanceof ApiError && e.estado === 404) error(404, 'Título no encontrado');
		throw e;
	}
};
