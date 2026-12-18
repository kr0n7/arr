<script lang="ts">
	import type { ItemCatalogo } from '#lib/api/tipos.ts';
	import Poster from './Poster.svelte';
	import { fechaCorta, imagen } from '#lib/formato.ts';
	import EstadoBiblioteca from './EstadoBiblioteca.svelte';
	let { t }: { t: ItemCatalogo } = $props();
</script>

<a class="tarjeta" href="/titulo/{t.tipo}/{t.tmdb_id}">
	<div class="img">
		<Poster src={imagen(t.poster)} titulo={t.titulo} id={t.tmdb_id} />
		<div class="estado"><EstadoBiblioteca estado={t.estado} esSerie={t.tipo === 'serie'} enEmision={!!t.en_emision} faltan={t.faltan_emitidos ?? 0} /></div>
	</div>
	<div class="titulo">{t.titulo}</div>
	<div class="meta tenue">{t.anio ?? ''} · {t.tipo === 'pelicula' ? 'Película' : 'Serie'}</div>
	{#if t.en_emision && t.proximo_episodio_fecha}<div class="meta tenue">Próximo episodio el {fechaCorta(t.proximo_episodio_fecha)}</div>{/if}
	{#if t.coincide_con && t.coincide_con !== t.titulo}<div class="meta tenue alias">«{t.coincide_con}»</div>{/if}
</a>

<style>
	.tarjeta { display: block; min-width: 0; }
	.img { position: relative; transition: transform .15s; }
	.tarjeta:hover .img, .tarjeta:focus-visible .img { transform: translateY(-3px); }
	.estado { position: absolute; top: 6px; left: 6px; }
	.titulo { margin-top: 6px; font-weight: 600; font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.meta { font-size: 11.5px; }
	.alias { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-style: italic; }
</style>
