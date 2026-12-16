import { api } from '#lib/api/index.ts';

export const load = async () => {
	const [lista, tipos] = await Promise.all([api.indexadores(), api.tiposIndexador().catch(() => [])]);
	const usos = Object.fromEntries(
		await Promise.all(lista.items.map(async (i) => [i.id, await api.presupuestos(i.id).catch(() => [])] as const))
	);
	return { indexadores: lista.items, tipos, usos };
};
