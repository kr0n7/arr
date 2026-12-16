import { api } from '#lib/api/index.ts';

export const load = async () => {
	const [clientes, tipos] = await Promise.all([api.clientes(), api.tiposCliente().catch(() => [])]);
	return { clientes, tipos };
};
