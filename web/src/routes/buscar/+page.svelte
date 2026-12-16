<script lang="ts">
	import { replaceState } from '$app/navigation';
	import { untrack } from 'svelte';
	import { api, type ItemCatalogo, type TipoObra } from '#lib/api/index.ts';
	import Tarjeta from '#lib/components/Tarjeta.svelte';
	let { data } = $props();

	// La búsqueda vive en la página, no en el load: escribir nunca dispara una navegación,
	// así que el input no se bloquea ni se pisa con un valor viejo mientras carga.
	let q = $state(untrack(() => data.q));
	let tipo = $state<TipoObra | undefined>(untrack(() => data.tipo));
	let buscado = $state(untrack(() => data.q.trim()));
	let resultados = $state<ItemCatalogo[]>(untrack(() => data.resultados));
	let cargando = $state(false);
	let fallo = $state('');
	let temporizador: ReturnType<typeof setTimeout> | undefined;
	let turno = 0; // descarta respuestas que llegan tarde

	// Atrás/adelante o enlace a /buscar?q=…: el load trae otra consulta.
	$effect.pre(() => {
		const d = data;
		untrack(() => {
			if (d.q.trim() !== buscado || d.tipo !== tipo) {
				q = d.q;
				tipo = d.tipo;
				buscado = d.q.trim();
				resultados = d.resultados;
			}
		});
	});

	const filtros = [
		{ v: undefined, t: 'Todo' },
		{ v: 'pelicula', t: 'Películas' },
		{ v: 'serie', t: 'Series' }
	] as const;

	async function buscar() {
		clearTimeout(temporizador);
		const texto = q.trim();
		const p = new URLSearchParams();
		if (texto) p.set('q', texto);
		if (tipo) p.set('tipo', tipo);
		replaceState(`/buscar${p.size ? '?' + p : ''}`, {});
		const mio = ++turno;
		buscado = texto;
		fallo = '';
		if (!texto) {
			resultados = [];
			cargando = false;
			return;
		}
		cargando = true;
		try {
			const r = await api.buscar(texto, tipo);
			if (mio === turno) resultados = r.items;
		} catch (e) {
			if (mio === turno) fallo = (e as Error).message;
		} finally {
			if (mio === turno) cargando = false;
		}
	}
	function alEscribir() {
		clearTimeout(temporizador);
		temporizador = setTimeout(buscar, 350);
	}
	function filtrar(v: TipoObra | undefined) {
		tipo = v;
		buscar();
	}
</script>

<svelte:head><title>Buscar · Sparrow</title></svelte:head>

<div class="contenedor">
	<form class="barra" role="search" onsubmit={(e) => { e.preventDefault(); buscar(); }}>
		<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5" /><path d="M20 20l-4.8-4.8" /></svg>
		<!-- svelte-ignore a11y_autofocus -->
		<input class="campo" type="search" placeholder="Película o serie, en español o título original" bind:value={q} oninput={alEscribir} autofocus enterkeyhint="search" autocomplete="off" />
		{#if cargando}<span class="girando" aria-label="Buscando"></span>{/if}
	</form>

	<div class="filtros">
		{#each filtros as f}
			<button class:activo={tipo === f.v} onclick={() => filtrar(f.v)}>{f.t}</button>
		{/each}
	</div>

	{#if fallo}
		<p class="error vacio">{fallo}</p>
	{:else if buscado && !resultados.length && !cargando}
		<p class="tenue vacio">Sin resultados para «{buscado}».</p>
	{:else if !buscado}
		<p class="tenue vacio">Busca por título en español, título original o año. Tildes opcionales.</p>
	{:else}
		<div class="rejilla" class:atenuada={cargando}>
			{#each resultados as t (t.tipo + t.tmdb_id)}
				<Tarjeta {t} />
			{/each}
		</div>
	{/if}
</div>

<style>
	.barra { position: relative; margin-top: 12px; }
	.barra svg { position: absolute; left: 14px; top: 13px; color: var(--tenue); }
	.barra input { padding-left: 40px; font-size: 16px; border-radius: 999px; }
	.filtros { display: flex; gap: 8px; margin: 14px 0; }
	.filtros button { border: 1px solid var(--borde); background: transparent; padding: 6px 14px; border-radius: 999px; color: var(--tenue); cursor: pointer; }
	.filtros button.activo { background: var(--texto); color: var(--fondo); border-color: var(--texto); font-weight: 600; }
	.rejilla { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px 12px; }
	.vacio { margin-top: 32px; text-align: center; }
	.error { color: var(--error); }
	.atenuada { opacity: .6; transition: opacity .15s; }
	.girando { position: absolute; right: 14px; top: 13px; width: 18px; height: 18px; border-radius: 50%; border: 2px solid var(--borde); border-top-color: var(--acento); animation: giro .8s linear infinite; }
	@keyframes giro { to { transform: rotate(360deg); } }
	@media (min-width: 600px) { .rejilla { grid-template-columns: repeat(4, 1fr); } }
	@media (min-width: 900px) { .rejilla { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 24px 16px; } }
</style>
