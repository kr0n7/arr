<script lang="ts">
	import { goto } from '$app/navigation';
	import Carrusel from '#lib/components/Carrusel.svelte';
	import EstadoBiblioteca from '#lib/components/EstadoBiblioteca.svelte';
	import EstadoPeticion from '#lib/components/EstadoPeticion.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import { imagen } from '#lib/formato.ts';
	let { data } = $props();

	let q = $state('');
	function buscar(e: SubmitEvent) {
		e.preventDefault();
		const texto = q.trim();
		if (texto) goto(`/buscar?q=${encodeURIComponent(texto)}`);
	}

	// Destacados: la primera sección (tendencias) con varios títulos, no uno
	// solo. El principal sigue siendo el que aún no está en la biblioteca.
	const destacados = $derived.by(() => {
		const items = data.secciones[0]?.items ?? [];
		const principal = items.find((t) => t.estado === 'no_disponible') ?? items[0];
		if (!principal) return [];
		return [principal, ...items.filter((t) => t !== principal)].slice(0, 6);
	});
</script>

<svelte:head><title>Inicio · Sparrow</title></svelte:head>

<form class="contenedor buscador" role="search" onsubmit={buscar}>
	<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5" /><path d="M20 20l-4.8-4.8" /></svg>
	<input class="campo" type="search" placeholder="Buscar película o serie…" bind:value={q} enterkeyhint="search" autocomplete="off" aria-label="Buscar película o serie" />
</form>

{#if destacados.length}
	<section class="contenedor destacados">
		<h2>Destacados</h2>
		<div class="rejilla-dest">
			{#each destacados as t, i (t.tipo + t.tmdb_id)}
				<a class="dest" class:principal={i === 0} href="/titulo/{t.tipo}/{t.tmdb_id}">
					{#if t.fondo || t.poster}<img src={imagen(t.fondo ?? t.poster, 'w780')} alt="" loading="lazy" />{/if}
					<div class="sombra"></div>
					<div class="dest-info">
						{#if i === 0}<span class="etiqueta">Destacado</span>{/if}
						<div class="dest-titulo">{t.titulo}</div>
						<div class="dest-meta">{t.anio ?? ''} · {t.tipo === 'pelicula' ? 'Película' : 'Serie'}{t.nota ? ` · ★ ${t.nota.toFixed(1)}` : ''}</div>
						<EstadoBiblioteca estado={t.estado} esSerie={t.tipo === 'serie'} enEmision={!!t.en_emision} faltan={t.faltan_emitidos ?? 0} />
					</div>
				</a>
			{/each}
		</div>
	</section>
{/if}

{#if data.activas.length}
	<section class="contenedor activas">
		<h2><a href="/peticiones">En curso <span class="tenue">›</span></a></h2>
		<div class="lista">
			{#each data.activas.slice(0, 3) as p (p.id)}
				<a class="activa" href={p.obra ? `/titulo/${p.obra.tipo}/${p.obra.tmdb_id}` : '/peticiones'}>
					<Poster src={imagen(p.obra?.poster ?? null)} titulo="" id={p.obra_id} ancho="40px" />
					<div class="info">
						<div class="fila"><strong>{p.obra?.titulo ?? `Obra ${p.obra_id}`}</strong><EstadoPeticion estado={p.estado} /></div>

					</div>
				</a>
			{/each}
		</div>
	</section>
{/if}

{#if data.recomendadas.length}
	<section class="contenedor para-ti">
		<h2>Para ti</h2>
		{#if data.perfil}
			<p class="tenue resumen">
				Desde tu biblioteca ({data.perfil.series} series, {data.perfil.peliculas} películas,
				{data.perfil.anime_series} series de anime): en series tiran
				{data.perfil.generos_series.slice(0, 3).join(', ').toLowerCase()};
				en películas, {data.perfil.generos_peliculas.slice(0, 3).join(', ').toLowerCase()}.
				{#if data.generadoEn}· Actualizado el {new Date(data.generadoEn).toLocaleDateString('es-ES', { day: 'numeric', month: 'long' })}{/if}
			</p>
		{/if}
	</section>
	{#each data.recomendadas as c (c.id)}
		<Carrusel {c} />
	{/each}
{/if}

{#each data.secciones as c (c.id)}
	<Carrusel {c} />
{/each}

<style>
	.buscador { position: relative; margin-top: 14px; }
	.buscador svg { position: absolute; left: 30px; top: 13px; color: var(--tenue); pointer-events: none; }
	.buscador input { padding-left: 40px; font-size: 16px; border-radius: 999px; }
	.destacados { margin-top: 20px; }
	.destacados h2 { font-size: 17px; font-weight: 700; margin-bottom: 10px; }
	.rejilla-dest { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
	.dest {
		position: relative; display: block; overflow: hidden; border-radius: var(--radio);
		aspect-ratio: 16 / 10; background: var(--superficie-2);
	}
	.dest.principal { grid-column: 1 / -1; aspect-ratio: 16 / 8; }
	.dest img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
	.dest .sombra { position: absolute; inset: 0; background: linear-gradient(180deg, transparent 30%, #000a 100%); }
	.dest-info { position: absolute; left: 0; right: 0; bottom: 0; padding: 10px 12px; display: grid; gap: 3px; justify-items: start; color: #fff; }
	.etiqueta { font-size: 11px; text-transform: uppercase; letter-spacing: 1.5px; color: #bcd0ff; font-weight: 700; }
	.dest-titulo { font-weight: 700; font-size: 15px; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 100%; text-shadow: 0 1px 4px #000a; }
	.dest.principal .dest-titulo { font-size: 22px; }
	.dest-meta { font-size: 12px; color: #ffffffc9; }
	.activas h2 { font-size: 17px; margin: 16px 0 10px; }
	.para-ti { margin-top: 22px; }
	.para-ti h2 { font-size: 17px; font-weight: 700; margin-bottom: 4px; }
	.para-ti .resumen { font-size: 12.5px; margin: 0; }
	.lista { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
	.activa { display: flex; gap: 12px; align-items: center; padding: 8px; border-radius: var(--radio); background: var(--superficie); }
	.info { flex: 1; min-width: 0; display: grid; gap: 8px; }
	.fila { display: flex; justify-content: space-between; gap: 8px; align-items: center; min-width: 0; }
	.fila strong { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.fila :global(.chip) { flex: none; }
	@media (min-width: 900px) {
		.rejilla-dest { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
		.dest.principal { grid-column: span 2; grid-row: span 2; aspect-ratio: auto; }
		.dest.principal .dest-titulo { font-size: 28px; }
		.lista { grid-template-columns: repeat(3, minmax(0, 1fr)); }
	}
</style>
