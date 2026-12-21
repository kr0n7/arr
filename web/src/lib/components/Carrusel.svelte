<script lang="ts">
	import type { ItemCatalogo, Seccion } from '#lib/api/tipos.ts';
	import { api } from '#lib/api/index.ts';
	import Tarjeta from './Tarjeta.svelte';
	let { c }: { c: Seccion } = $props();

	// «Ver más»: la portada ya trae las páginas 1-2 de cada sección (máx. 20);
	// se sigue paginando contra la API hasta agotar la sección. Las
	// secciones fijas (recomendaciones) no paginan: son la foto calculada.
	// Las de recomendaciones permiten pedir en un clic desde la tarjeta.
	let items = $state<ItemCatalogo[]>(c.items);
	let pagina = $state(2);
	let hayMas = $state(!c.fija && c.items.length >= 20);
	let cargando = $state(false);
	const pedible = c.id.startsWith('rec_');

	async function verMas() {
		if (cargando || !hayMas) return;
		cargando = true;
		try {
			const p = await api.masDeSeccion(c.id, pagina + 1);
			pagina = p.pagina;
			const vistos = new Set(items.map((t) => `${t.tipo}-${t.tmdb_id}`));
			const nuevos = p.items.filter((t) => !vistos.has(`${t.tipo}-${t.tmdb_id}`));
			items = [...items, ...nuevos];
			hayMas = p.pagina < p.total_paginas && nuevos.length > 0;
		} catch {
			hayMas = false;
		} finally {
			cargando = false;
		}
	}
</script>

{#if items.length}
	<section>
		<h2 class="contenedor">{c.titulo}</h2>
		<div class="fila">
			{#each items as t (t.tipo + t.tmdb_id)}
				<div class="celda"><Tarjeta {t} {pedible} /></div>
			{/each}
			{#if hayMas}
				<div class="celda mas">
					<button class="ver-mas" onclick={verMas} disabled={cargando}>{cargando ? 'Cargando…' : 'Ver más ›'}</button>
				</div>
			{/if}
		</div>
	</section>
{/if}

<style>
	section { margin: 22px 0; }
	h2 { font-size: 17px; font-weight: 700; margin-bottom: 10px; }
	.fila {
		display: grid; grid-auto-flow: column; grid-auto-columns: 26%; gap: 10px;
		overflow-x: auto; scroll-snap-type: x mandatory; scroll-padding: 0 16px; padding: 0 16px 6px;
		scrollbar-width: none;
	}
	.fila::-webkit-scrollbar { display: none; }
	.celda { scroll-snap-align: start; }
	.mas { display: flex; align-items: stretch; }
	.ver-mas {
		flex: 1; min-height: 120px; border: 1px dashed var(--borde); border-radius: var(--radio);
		background: transparent; color: var(--acento); font-weight: 650; cursor: pointer;
	}
	.ver-mas:disabled { opacity: .55; cursor: default; }
	@media (min-width: 600px) { .fila { grid-auto-columns: 17%; } }
	@media (min-width: 900px) { .fila { grid-auto-columns: 124px; padding: 0 32px 6px; scroll-padding: 0 32px; gap: 12px; } }
</style>
