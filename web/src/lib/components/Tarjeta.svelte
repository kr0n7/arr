<script lang="ts">
	import type { ItemCatalogo } from '#lib/api/tipos.ts';
	import type { NuevaPeticion } from '#lib/api/tipos.ts';
	import { api } from '#lib/api/index.ts';
	import Poster from './Poster.svelte';
	import Chip from './Chip.svelte';
	import { fechaCorta, imagen } from '#lib/formato.ts';
	import EstadoBiblioteca from './EstadoBiblioteca.svelte';
	let { t, pedible = false }: { t: ItemCatalogo; pedible?: boolean } = $props();

	// Pedir en un clic (solo en las estanterías de recomendaciones): usa el
	// flujo de peticiones de siempre; en series pide la serie completa,
	// para temporadas sueltas está la ficha. Si la tarjeta es una serie
	// suya a medias (parcial), el botón es «Completar» y pide solo las
	// temporadas que faltan de su obra (que puede ser otra edición).
	let pidiendo = $state(false);
	let pedida = $state(false);
	let fallo = $state('');
	const completable = $derived(
		pedible && t.estado === 'parcial' && !!t.faltan_temporadas?.length
	);

	async function enviar(peticion: NuevaPeticion) {
		if (pidiendo || pedida) return;
		pidiendo = true;
		fallo = '';
		try {
			await api.pedir(peticion);
			pedida = true;
		} catch (e) {
			fallo = (e as Error).message;
		} finally {
			pidiendo = false;
		}
	}

	const pedir = () => enviar({ tmdb_id: t.tmdb_id, tipo: t.tipo });
	const completar = () =>
		enviar({
			tmdb_id: t.completar_tmdb_id ?? t.tmdb_id,
			tipo: t.tipo,
			temporadas: t.faltan_temporadas
		});
</script>

<div class="tarjeta">
	<a class="enlace" href="/titulo/{t.tipo}/{t.tmdb_id}">
		<div class="img">
			<Poster src={imagen(t.poster)} titulo={t.titulo} id={t.tmdb_id} />
			<div class="estado">
				{#if t.otra_edicion_anio}
					<Chip texto={`Tienes la de ${t.otra_edicion_anio}`} tipo="neutro" />
				{:else}
					<EstadoBiblioteca estado={t.estado} esSerie={t.tipo === 'serie'} enEmision={!!t.en_emision} faltan={t.faltan_emitidos ?? 0} />
				{/if}
			</div>
		</div>
		<div class="titulo">{t.titulo}</div>
		<div class="meta tenue">{t.anio ?? ''} · {t.tipo === 'pelicula' ? 'Película' : 'Serie'}{t.nota ? ` · ★ ${t.nota.toFixed(1)}` : ''}</div>
		{#if t.en_emision && t.proximo_episodio_fecha}<div class="meta tenue">Próximo episodio el {fechaCorta(t.proximo_episodio_fecha)}</div>{/if}
		{#if t.coincide_con && t.coincide_con !== t.titulo}<div class="meta tenue alias">«{t.coincide_con}»</div>{/if}
	</a>
	{#if t.motivo}<div class="meta tenue motivo">{t.motivo}</div>{/if}
	{#if completable}
		<button class="pedir" onclick={completar} disabled={pidiendo || pedida}>
			{pedida ? '✓ Pedida' : pidiendo ? 'Pidiendo…' : 'Completar'}
		</button>
		{#if fallo}<div class="meta error">{fallo}</div>{/if}
	{:else if pedible && t.estado === 'no_disponible'}
		<button class="pedir" onclick={pedir} disabled={pidiendo || pedida}>
			{pedida ? '✓ Pedida' : pidiendo ? 'Pidiendo…' : '＋ Pedir'}
		</button>
		{#if fallo}<div class="meta error">{fallo}</div>{/if}
	{/if}
</div>

<style>
	.tarjeta { display: block; min-width: 0; }
	.enlace { display: block; }
	.img { position: relative; transition: transform .15s; }
	.tarjeta:hover .img, .tarjeta:focus-within .img { transform: translateY(-3px); }
	.estado { position: absolute; top: 6px; left: 6px; }
	.titulo { margin-top: 6px; font-weight: 600; font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.meta { font-size: 11.5px; }
	.alias { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-style: italic; }
	.motivo { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.pedir {
		margin-top: 6px; width: 100%; padding: 5px 8px; font-size: 12px; font-weight: 650;
		border: 1px solid var(--borde); border-radius: 999px; background: var(--superficie);
		color: var(--acento); cursor: pointer;
	}
	.pedir:disabled { opacity: .6; cursor: default; }
	.error { color: var(--error); }
</style>
