import { sveltekit } from '@sveltejs/kit/vite';
import adapter from '@sveltejs/adapter-static';
import { defineConfig, loadEnv, type Plugin } from 'vite';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

// GUI 100 % estática (SPA). El backend FastAPI la sirve en / desde SPARROW_WEB_DIR.
// En desarrollo, /api se reenvía al backend (VITE_BACKEND) salvo en modo mock.

/** Garantiza que la API simulada (y su usuario demo) nunca entra en el build real. */
function sinMock(mode: string, env: Record<string, string>): Plugin {
	return {
		name: 'sparrow-sin-mock',
		apply: 'build',
		config() {
			if (mode !== 'mock' && env.VITE_API_MOCK === '1') throw new Error('VITE_API_MOCK=1 solo se permite con --mode mock');
		},
		closeBundle() {
			if (mode === 'mock') return;
			const raiz = join(process.cwd(), '.svelte-kit', 'output');
			const revisar = (d: string): void => {
				for (const f of readdirSync(d)) {
					const ruta = join(d, f);
					if (statSync(ruta).isDirectory()) revisar(ruta);
					else if (/\.(js|html)$/.test(f) && readFileSync(ruta, 'utf8').includes('__SPARROW_API_MOCK__'))
						throw new Error(`La API simulada se ha colado en el build real: ${ruta}`);
				}
			};
			try { revisar(raiz); } catch (e) { if ((e as NodeJS.ErrnoException).code !== 'ENOENT') throw e; }
		}
	};
}

export default defineConfig(({ mode }) => {
	const env = loadEnv(mode, process.cwd(), 'VITE_');
	return {
		plugins: [sinMock(mode, env), sveltekit({ adapter: adapter({ fallback: 'index.html' }) })],
		server: {
			proxy: mode === 'mock' ? undefined : { '/api': env.VITE_BACKEND || 'http://localhost:8080' }
		}
	};
});
