<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api } from '#lib/api/index.ts';
	let { data } = $props();

	const esAdmin = $derived(data.yo?.rol === 'admin');
	// svelte-ignore state_referenced_locally
	let pelicula = $state(data.raices.pelicula ?? '');
	// svelte-ignore state_referenced_locally
	let serie = $state(data.raices.serie ?? '');
	// svelte-ignore state_referenced_locally
	let animePeli = $state(data.raices.anime_pelicula ?? '');
	// svelte-ignore state_referenced_locally
	let animeSerie = $state(data.raices.anime_serie ?? '');
	let msg = $state('');
	let fallo = $state('');

	async function guardar(e: SubmitEvent) {
		e.preventDefault();
		msg = fallo = '';
		try {
			await api.ponerAjuste('importacion.raices', {
				pelicula: pelicula.trim(), serie: serie.trim(),
				anime_pelicula: animePeli.trim() || null, anime_serie: animeSerie.trim() || null
			});
			msg = 'Carpetas guardadas. Se aplican a lo que se importe a partir de ahora.';
			refreshAll();
		} catch (err) { fallo = (err as Error).message; }
	}
</script>

<svelte:head><title>Carpetas · Sparrow</title></svelte:head>

<div class="contenedor">
	<h1>Carpetas de la biblioteca</h1>
	<form class="tarjeta" onsubmit={guardar}>
		<p class="tenue pequeno">
			Dónde se colocan las películas y series terminadas, con rutas <strong>tal como las ve el contenedor de Sparrow</strong>.
			Deben estar en el mismo sistema de ficheros que las descargas: la importación usa enlaces duros, sin copiar ni mover.
			Las carpetas de descarga se configuran en cada <a href="/clientes">cliente de descarga</a>.
			{#if data.defecto}<br />Ahora mismo se usan los valores por defecto.{/if}
		</p>
		<div class="rejilla">
			<label>Películas <input class="campo" required bind:value={pelicula} placeholder="/media/peliculas" disabled={!esAdmin} /></label>
			<label>Series <input class="campo" required bind:value={serie} placeholder="/media/series" disabled={!esAdmin} /></label>
			<label>Películas de anime <span class="tenue">(opcional)</span><input class="campo" bind:value={animePeli} placeholder="vacío = Películas" disabled={!esAdmin} /></label>
			<label>Series de anime <span class="tenue">(opcional)</span><input class="campo" bind:value={animeSerie} placeholder="vacío = Series" disabled={!esAdmin} /></label>
		</div>
		<p class="tenue pequeno">Anime = animación de idioma original japonés según TMDB. Una obra que ya tiene carpeta en la biblioteca sigue en la suya.</p>
		{#if esAdmin}<button class="boton" type="submit">Guardar</button>{/if}
		{#if msg}<p class="aviso pequeno">{msg}</p>{/if}
		{#if fallo}<p class="error pequeno">{fallo}</p>{/if}
	</form>
</div>

<style>
	h1 { font-size: 24px; margin: 16px 0; }
	.tarjeta { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 14px; display: grid; gap: 12px; max-width: 720px; }
	.pequeno { font-size: 12.5px; margin: 0; }
	label { display: grid; gap: 4px; font-size: 13px; color: var(--tenue); }
	.rejilla { display: grid; grid-template-columns: 1fr; gap: 10px; }
	.aviso { color: var(--ok); }
	.error { color: var(--error); }
	@media (min-width: 600px) { .rejilla { grid-template-columns: 1fr 1fr; } }
</style>
