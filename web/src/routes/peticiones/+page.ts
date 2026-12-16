import { api } from '#lib/api/index.ts';

export const load = async () => {
	const [peticiones, descargas, indexadores] = await Promise.all([
		api.peticiones(),
		api.descargas({ estado: 'descargando' }).catch(() => null),
		api.indexadores().catch(() => null)
	]);
	const presupuestos = await Promise.all(
		(indexadores?.items ?? []).filter((i) => i.activo).map(async (i) => ({ indexador: i, usos: await api.presupuestos(i.id).catch(() => []) }))
	);
	return { peticiones: peticiones.items, descargas: descargas?.items ?? [], presupuestos };
};
