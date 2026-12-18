<script lang="ts">
	import Carrusel from '#lib/components/Carrusel.svelte';
	import Fondo from '#lib/components/Fondo.svelte';
	import EstadoBiblioteca from '#lib/components/EstadoBiblioteca.svelte';
	import EstadoPeticion from '#lib/components/EstadoPeticion.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import { imagen } from '#lib/formato.ts';
	let { data } = $props();
	const destacado = $derived(data.secciones[0]?.items.find((t) => t.estado === 'no_disponible') ?? data.secciones[0]?.items[0]);
</script>

<svelte:head><title>Inicio · Sparrow</title></svelte:head>

{#if destacado}
	<a class="hero" href="/titulo/{destacado.tipo}/{destacado.tmdb_id}">
		<Fondo src={imagen(destacado.fondo, 'w1280')} id={destacado.tmdb_id} />
		<div class="contenedor hero-contenido">
			<div class="hero-poster"><Poster src={imagen(destacado.poster, 'w780')} titulo={destacado.titulo} id={destacado.tmdb_id} /></div>
			<div>
				<span class="etiqueta">Destacado</span>
				<h1>{destacado.titulo}</h1>
				<p class="tenue">{destacado.anio} · {destacado.tipo === 'pelicula' ? 'Película' : 'Serie'}{destacado.nota ? ` · ★ ${destacado.nota.toFixed(1)}` : ''}</p>
				<EstadoBiblioteca estado={destacado.estado} esSerie={destacado.tipo === 'serie'} enEmision={!!destacado.en_emision} faltan={destacado.faltan_emitidos ?? 0} />
			</div>
		</div>
	</a>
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

{#each data.secciones as c (c.id)}
	<Carrusel {c} />
{/each}

<style>
	.hero { position: relative; display: block; overflow: hidden; margin-top: -56px; padding-top: 56px; }
	.hero-contenido { position: relative; display: flex; align-items: flex-end; gap: 16px; padding-top: 70px; padding-bottom: 20px; }
	.hero-poster { width: 110px; flex: none; }
	.etiqueta { font-size: 11px; text-transform: uppercase; letter-spacing: 1.5px; color: var(--acento); font-weight: 700; }
	h1 { font-size: 26px; margin: 4px 0; }
	p { margin: 0 0 8px; }
	.activas h2 { font-size: 17px; margin: 16px 0 10px; }
	.lista { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
	.activa { display: flex; gap: 12px; align-items: center; padding: 8px; border-radius: var(--radio); background: var(--superficie); }
	.info { flex: 1; min-width: 0; display: grid; gap: 8px; }
	.fila { display: flex; justify-content: space-between; gap: 8px; align-items: center; }
	.fila strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	@media (min-width: 900px) {
		.hero-contenido { padding-top: 140px; padding-bottom: 36px; gap: 28px; }
		.hero-poster { width: 180px; }
		h1 { font-size: 40px; }
		.lista { grid-template-columns: repeat(3, minmax(0, 1fr)); }
	}
</style>
