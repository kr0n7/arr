<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { esMock } from '#lib/api/index.ts';
	let { children, data } = $props();

	const enlaces = [
		{ href: '/', texto: 'Inicio', icono: 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z' },
		{ href: '/buscar', texto: 'Buscar', icono: 'M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zM20 20l-4.8-4.8' },
		{ href: '/peticiones', texto: 'Peticiones', icono: 'M12 3v12m0 0l-5-5m5 5l5-5M4 19h16' },
		{ href: '/trabajos', texto: 'Trabajos', icono: 'M12 8v5l3 2M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18z' },
		{ href: '/cuenta', texto: 'Cuenta', icono: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-8 9a8 8 0 0 1 16 0' }
	];
	const activo = (href: string) => (href === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(href));

	// Tema: auto (sistema) → claro → oscuro. La elección se guarda y el
	// script de app.html la aplica antes del primer pintado.
	type ModoTema = 'auto' | 'claro' | 'oscuro';
	let tema = $state<ModoTema>('auto');
	const ETIQUETA_TEMA: Record<ModoTema, string> = { auto: 'Auto', claro: 'Claro', oscuro: 'Oscuro' };
	function aplicarTema(modo: ModoTema) {
		const claro =
			modo === 'claro' || (modo === 'auto' && window.matchMedia('(prefers-color-scheme: light)').matches);
		document.documentElement.dataset.tema = claro ? 'claro' : 'oscuro';
		const meta = document.querySelector('meta[name="theme-color"]');
		if (meta) meta.setAttribute('content', claro ? '#f4f5f8' : '#0b0d12');
	}
	function cambiarTema() {
		tema = tema === 'auto' ? 'claro' : tema === 'claro' ? 'oscuro' : 'auto';
		try {
			if (tema === 'auto') localStorage.removeItem('sparrow-tema');
			else localStorage.setItem('sparrow-tema', tema);
		} catch {}
		aplicarTema(tema);
	}
	onMount(() => {
		try {
			const t = localStorage.getItem('sparrow-tema');
			tema = t === 'claro' || t === 'oscuro' ? t : 'auto';
		} catch {}
	});
</script>

<svelte:head><title>Sparrow</title></svelte:head>

{#if data.yo}
	<header class="cabecera">
		<a class="marca" href="/"><span class="logo"></span>Sparrow{#if esMock}<span class="demo">demo</span>{/if}</a>
		<nav class="nav-sup">
			{#each enlaces as e}
				<a href={e.href} class:activo={activo(e.href)}>{e.texto}</a>
			{/each}
		</nav>
		<button class="tema" onclick={cambiarTema} title="Tema de la interfaz">Tema: {ETIQUETA_TEMA[tema]}</button>
	</header>
{/if}

<main class:con-nav={!!data.yo}>
	{@render children()}
</main>

{#if data.yo}
	<nav class="nav-inf">
		{#each enlaces as e}
			<a href={e.href} class:activo={activo(e.href)} aria-label={e.texto}>
				<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d={e.icono} /></svg>
				<span>{e.texto}</span>
			</a>
		{/each}
	</nav>
{/if}

<style>
	.cabecera {
		position: sticky; top: 0; z-index: 20; display: flex; align-items: center; gap: 28px;
		height: 56px; padding: env(safe-area-inset-top) 16px 0;
		background: linear-gradient(var(--cabecera-1), var(--cabecera-2)); backdrop-filter: blur(12px);
	}
	.tema {
		margin-left: auto; border: 1px solid var(--borde); background: transparent; border-radius: 999px;
		padding: 5px 12px; font-size: 12.5px; font-weight: 600; color: var(--tenue); cursor: pointer; white-space: nowrap;
	}
	.marca { display: flex; align-items: center; gap: 8px; font-weight: 800; letter-spacing: .3px; font-size: 18px; }
	.logo { width: 22px; height: 22px; border-radius: 6px; background: conic-gradient(from 200deg, var(--acento), var(--acento-2), var(--acento)); }
	.demo { font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: 1px; padding: 2px 6px; border-radius: 4px; background: #fbbf2426; color: var(--aviso); }
	.nav-sup { display: none; gap: 22px; }
	.nav-sup a { color: var(--tenue); font-weight: 600; }
	.nav-sup a.activo { color: var(--texto); }
	main.con-nav { padding-bottom: calc(var(--nav-alto) + env(safe-area-inset-bottom) + 12px); }
	.nav-inf {
		position: fixed; bottom: 0; left: 0; right: 0; z-index: 20;
		display: grid; grid-template-columns: repeat(5, 1fr);
		height: calc(var(--nav-alto) + env(safe-area-inset-bottom)); padding-bottom: env(safe-area-inset-bottom);
		background: var(--nav-fondo); border-top: 1px solid var(--borde); backdrop-filter: blur(12px);
	}
	.nav-inf a { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; font-size: 11px; color: var(--tenue); }
	.nav-inf a.activo { color: var(--acento); }
	@media (min-width: 900px) {
		.cabecera { padding: 0 32px; }
		.nav-sup { display: flex; }
		.nav-inf { display: none; }
		main.con-nav { padding-bottom: 40px; }
	}
</style>
