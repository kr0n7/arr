import { api, type ProveedorSubtitulos } from '#lib/api/index.ts';

export const load = async () => {
	const proveedores = await api.subtitulos().catch(() => null);
	return { proveedores: proveedores as ProveedorSubtitulos[] | null };
};
