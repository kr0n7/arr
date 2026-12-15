<script lang="ts">
	import { goto } from '$app/navigation';
	import { untrack } from 'svelte';
	import Tarjeta from '#lib/components/Tarjeta.svelte';
	let { data } = $props();

	let q = $state('');
	// Solo sincroniza desde la URL si cambió fuera del input (atrás/adelante).
	$effect.pre(() => {
		const desdeUrl = data.q;
		untrack(() => {
			if (desdeUrl !== q.trim()) q = desdeUrl;
		});
	});
	let temporizador: ReturnType<typeof setTimeout>;
	const filtros = [
		{ v: undefined, t: 'Todo' },
		{ v: 'pelicula', t: 'Películas' },
		{ v: 'serie', t: 'Series' }
	] as const;

	function ir(texto: string, tipo = data.tipo) {
		const p = new URLSearchParams();
		if (texto.trim()) p.set('q', texto.trim());
		if (tipo) p.set('tipo', tipo);
		goto(`/buscar${p.size ? '?' + p : ''}`, { replace: true, reset: false });
	}
	function alEscribir() {
		clearTimeout(temporizador);
		temporizador = setTimeout(() => ir(q), 250);
	}
</script>

<svelte:head><title>Buscar · Eco ARR</title></svelte:head>

<div class="contenedor">
	<form class="barra" role="search" onsubmit={(e) => { e.preventDefault(); ir(q); }}>
		<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5" /><path d="M20 20l-4.8-4.8" /></svg>
		<!-- svelte-ignore a11y_autofocus -->
		<input class="campo" type="search" placeholder="Película o serie, en español o título original" bind:value={q} oninput={alEscribir} autofocus enterkeyhint="search" autocomplete="off" />
	</form>

	<div class="filtros">
		{#each filtros as f}
			<button class:activo={data.tipo === f.v} onclick={() => ir(q, f.v)}>{f.t}</button>
		{/each}
	</div>

	{#if data.q && !data.resultados.length}
		<p class="tenue vacio">Sin resultados para «{data.q}».</p>
	{:else if !data.q}
		<p class="tenue vacio">Busca por título en español, título original o año. Tildes opcionales.</p>
	{:else}
		<div class="rejilla">
			{#each data.resultados as t (t.tipo + t.tmdb_id)}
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
	@media (min-width: 600px) { .rejilla { grid-template-columns: repeat(4, 1fr); } }
	@media (min-width: 900px) { .rejilla { grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 24px 16px; } }
</style>
