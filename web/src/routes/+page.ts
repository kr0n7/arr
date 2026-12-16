import { api } from '#lib/api/index.ts';
import { PETICION_ACTIVA } from '#lib/formato.ts';

export const load = async () => {
	const [secciones, peticiones] = await Promise.all([api.novedades(), api.peticiones()]);
	return { secciones, activas: peticiones.items.filter((p) => PETICION_ACTIVA.includes(p.estado)) };
};
