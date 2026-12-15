import { redirect } from '@sveltejs/kit';
import { api, ApiError, type Yo } from '#lib/api/index.ts';

// SPA: sin SSR ni prerender; el backend sirve index.html para cualquier ruta.
export const ssr = false;
export const prerender = false;

export const load = async ({ url }) => {
	if (url.pathname === '/login') return { yo: null as Yo | null };
	try {
		return { yo: (await api.yo()) as Yo | null };
	} catch (e) {
		if (e instanceof ApiError && e.estado === 401) redirect(303, `/login?volver=${encodeURIComponent(url.pathname + url.search)}`);
		throw e;
	}
};
