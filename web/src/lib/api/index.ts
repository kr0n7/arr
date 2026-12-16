import { crearApiHttp, type Api } from './cliente.ts';

export const esMock = import.meta.env.VITE_API_MOCK === '1';

/**
 * Instancia única. Con VITE_API_MOCK=1 (npm run dev:mock) usa datos simulados
 * en el navegador; si no, el backend real en /api/v1.
 * El mock se carga con import dinámico para que no entre en el build real.
 */
const instancia: Promise<Api> = esMock
	? import('./mock/index.ts').then((m) => m.apiMock)
	: Promise.resolve(crearApiHttp());

export const api: Api = new Proxy({} as Api, {
	get:
		(_, metodo: string) =>
		async (...args: unknown[]) =>
			((await instancia) as unknown as Record<string, (...a: unknown[]) => unknown>)[metodo](...args)
});

export { ApiError } from './cliente.ts';
export type * from './tipos.ts';

/** Texto de ayuda del login en modo demo; en el build real no existe. */
export const pistaDemo = (): Promise<string | null> =>
	esMock ? import('./mock/index.ts').then((m) => m.PISTA_DEMO) : Promise.resolve(null);
