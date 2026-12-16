import { api, type Raices } from '#lib/api/index.ts';

export const load = async () => {
	const r = await api.ajuste('importacion.raices').catch(() => null);
	return { raices: (r?.valor ?? { pelicula: '', serie: '' }) as Raices, defecto: r?.defecto ?? true };
};
