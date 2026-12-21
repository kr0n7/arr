import { api } from '#lib/api/index.ts';
import { PETICION_ACTIVA } from '#lib/formato.ts';

export const load = async () => {
	const [secciones, peticiones, recomendaciones] = await Promise.all([
		api.novedades(),
		api.peticiones(),
		api.recomendaciones().catch(() => null)
	]);
	return {
		secciones,
		recomendadas: recomendaciones?.secciones ?? [],
		perfil: recomendaciones?.perfil ?? null,
		generadoEn: recomendaciones?.generado_en ?? null,
		activas: peticiones.items.filter((p) => PETICION_ACTIVA.includes(p.estado))
	};
};
