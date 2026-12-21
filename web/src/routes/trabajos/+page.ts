import { api } from '#lib/api/index.ts';

export const load = async () => {
	const trabajos = await api.trabajos();
	return { trabajos: trabajos.items };
};
