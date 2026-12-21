<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { PETICION_ACTIVA, bytes, duracion, fechaCorta, haceCuanto, imagen } from '#lib/formato.ts';
	import Poster from '#lib/components/Poster.svelte';
	import EstadoBiblioteca from '#lib/components/EstadoBiblioteca.svelte';
	import EstadoPeticion from '#lib/components/EstadoPeticion.svelte';
	import Progreso from '#lib/components/Progreso.svelte';
	let { data } = $props();

	let filtro = $state<'activas' | 'completadas' | 'todas'>('activas');
	const hayActivas = $derived(data.peticiones.some((p) => PETICION_ACTIVA.includes(p.estado)));
	const lista = $derived(
		filtro === 'activas'
			? data.peticiones.filter((p) => PETICION_ACTIVA.includes(p.estado))
			: filtro === 'completadas'
				? data.peticiones.filter((p) => p.estado === 'disponible')
				: data.peticiones
	);
	const descargaDe = (obraId: number) => data.descargas.find((d) => d.obra_id === obraId);

	$effect(() => {
		if (!hayActivas) return;
		const h = setInterval(() => refreshAll(), 3000);
		return () => clearInterval(h);
	});

	const ventana = (s: number) => (s >= 86400 ? `${s / 86400 === 1 ? '' : s / 86400 + ' '}día` : s >= 3600 ? `${s / 3600 === 1 ? '' : s / 3600 + ' '}hora` : `${s / 60} min`);
</script>

<svelte:head><title>Peticiones · Sparrow</title></svelte:head>

<div class="contenedor">
	<div class="cab"><h1>Peticiones</h1><a class="tenue pequeno" href="/indexadores">Indexadores</a></div>

	{#if data.presupuestos.length}
		<section class="presupuesto" aria-label="Presupuesto de indexadores">
			{#each data.presupuestos as { indexador, usos } (indexador.id)}
				{#each usos as u (u.id)}
					<div class="medidor">
						<div class="tenue pequeno">{indexador.nombre} · por {ventana(u.ventana_segundos)}</div>
						{#if u.max_consultas}
							<div class="linea"><span>Consultas</span><span>{u.usado_consultas}<span class="tenue"> / {u.max_consultas}</span></span></div>
							<Progreso valor={u.usado_consultas / u.max_consultas} />
						{/if}
						{#if u.max_grabs}
							<div class="linea"><span>Descargas</span><span>{u.usado_grabs}<span class="tenue"> / {u.max_grabs}</span></span></div>
							<Progreso valor={u.usado_grabs / u.max_grabs} />
						{/if}
						{#if u.libre_desde}<div class="aviso pequeno">Agotado hasta {new Date(u.libre_desde).toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' })}</div>{/if}
					</div>
				{/each}
			{/each}
		</section>
	{/if}

	<div class="filtros">
		<button class:activo={filtro === 'activas'} onclick={() => (filtro = 'activas')}>En curso</button>
		<button class:activo={filtro === 'completadas'} onclick={() => (filtro = 'completadas')}>Completadas</button>
		<button class:activo={filtro === 'todas'} onclick={() => (filtro = 'todas')}>Todas</button>
	</div>

	{#if !lista.length}
		<p class="tenue vacio">{filtro === 'activas' ? 'Nada en curso.' : filtro === 'completadas' ? 'Nada completado todavía.' : 'Aún no hay peticiones.'} <a href="/buscar">Buscar algo</a></p>
	{/if}

	<div class="lista">
		{#each lista as p (p.id)}
			{@const d = p.estado === 'descargando' ? descargaDe(p.obra_id) : undefined}
			<a class="item" href={p.obra ? `/titulo/${p.obra.tipo}/${p.obra.tmdb_id}` : '#'}>
				<Poster src={imagen(p.obra?.poster ?? null)} titulo="" id={p.obra_id} ancho="56px" />
				<div class="info">
					<div class="fila"><strong>{p.obra?.titulo ?? `Obra ${p.obra_id}`}</strong><EstadoPeticion estado={p.estado} /></div>
					<div class="tenue pequeno">
						{p.obra?.tipo === 'serie' ? 'Serie' : 'Película'}{p.temporadas?.length ? ` · T${p.temporadas.join(', T')}` : ''} · {p.usuario ?? ''} · {haceCuanto(p.creada)}
					</div>
					{#if p.estado_biblioteca}
						<div class="fila-bib">
							<EstadoBiblioteca estado={p.estado_biblioteca} esSerie={p.obra?.tipo === 'serie'} enEmision={!!p.en_emision} faltan={p.faltan_emitidos ?? 0} />
							{#if p.en_emision && p.proximo_episodio_fecha}<span class="tenue pequeno">Próximo episodio el {fechaCorta(p.proximo_episodio_fecha)}</span>{/if}
						</div>
					{/if}
					{#if d}
						<Progreso valor={d.progreso} />
						<div class="tenue pequeno">{Math.round(d.progreso * 100)} %{d.tamano ? ` de ${bytes(d.tamano)}` : ''}{d.eta_segundos ? ` · quedan ${duracion(d.eta_segundos)}` : ''}</div>
					{:else if p.motivo}
						<div class="tenue pequeno">{p.motivo}</div>
					{/if}
				</div>
			</a>
		{/each}
	</div>
</div>

<style>
	.cab { display: flex; justify-content: space-between; align-items: baseline; }
	h1 { font-size: 24px; margin: 14px 0; }
	.presupuesto { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }
	.medidor { background: var(--superficie); border-radius: var(--radio); padding: 10px; display: grid; gap: 6px; }
	.linea { display: flex; justify-content: space-between; font-size: 13px; font-weight: 600; }
	.pequeno { font-size: 12.5px; }
	.aviso { color: var(--aviso); }
	.filtros { display: flex; gap: 8px; margin: 16px 0 12px; }
	.filtros button { border: 1px solid var(--borde); background: transparent; padding: 6px 14px; border-radius: 999px; color: var(--tenue); cursor: pointer; }
	.filtros button.activo { background: var(--texto); color: var(--fondo); border-color: var(--texto); font-weight: 600; }
	.lista { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; }
	.item { display: flex; gap: 12px; padding: 10px; background: var(--superficie); border-radius: 12px; }
	.info { flex: 1; min-width: 0; display: grid; gap: 6px; align-content: start; }
	.fila { display: flex; justify-content: space-between; gap: 8px; align-items: center; min-width: 0; }
	.fila strong { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.fila :global(.chip) { flex: none; }
	.fila-bib { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
	.vacio { text-align: center; margin-top: 30px; }
	.vacio a { color: var(--acento); }
	@media (min-width: 900px) { .lista { grid-template-columns: repeat(2, minmax(0, 1fr)); } .presupuesto { max-width: 720px; } }
</style>
