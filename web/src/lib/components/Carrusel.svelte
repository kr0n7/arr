<script lang="ts">
	import type { Seccion } from '#lib/api/tipos.ts';
	import Tarjeta from './Tarjeta.svelte';
	let { c }: { c: Seccion } = $props();
</script>

{#if c.items.length}
	<section>
		<h2 class="contenedor">{c.titulo}</h2>
		<div class="fila">
			{#each c.items as t (t.tipo + t.tmdb_id)}
				<div class="celda"><Tarjeta {t} /></div>
			{/each}
		</div>
	</section>
{/if}

<style>
	section { margin: 22px 0; }
	h2 { font-size: 17px; font-weight: 700; margin-bottom: 10px; }
	.fila {
		display: grid; grid-auto-flow: column; grid-auto-columns: 34%; gap: 12px;
		overflow-x: auto; scroll-snap-type: x mandatory; scroll-padding: 0 16px; padding: 0 16px 6px;
		scrollbar-width: none;
	}
	.fila::-webkit-scrollbar { display: none; }
	.celda { scroll-snap-align: start; }
	@media (min-width: 600px) { .fila { grid-auto-columns: 22%; } }
	@media (min-width: 900px) { .fila { grid-auto-columns: 160px; padding: 0 32px 6px; scroll-padding: 0 32px; gap: 16px; } }
</style>
