<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api, type Descarga, type Evento, type Peticion } from '#lib/api/index.ts';
	import { PETICION_ACTIVA, bytes, duracion, haceCuanto, imagen } from '#lib/formato.ts';
	import Fondo from '#lib/components/Fondo.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import EstadoBiblioteca from '#lib/components/EstadoBiblioteca.svelte';
	import EstadoPeticion from '#lib/components/EstadoPeticion.svelte';
	import Progreso from '#lib/components/Progreso.svelte';

	let { data } = $props();
	const f = $derived(data.ficha);

	let peticion = $state<Peticion | null>(null);
	let descarga = $state<Descarga | null>(null);
	let eventos = $state<Evento[]>([]);
	let elegidas = $state<number[]>([]);
	let enviando = $state(false);
	let fallo = $state('');

	// Sincroniza con lo que llega del load (navegación entre fichas).
	$effect(() => {
		peticion = data.peticion;
		descarga = null;
		eventos = [];
		elegidas = data.ficha.temporadas.filter((t) => t.numero > 0 && (t.estado === 'no_disponible' || t.estado === 'parcial')).map((t) => t.numero);
	});

	const activa = $derived(!!peticion && PETICION_ACTIVA.includes(peticion.estado));
	const pedibles = $derived(f.temporadas.filter((t) => t.estado === 'no_disponible' || t.estado === 'parcial'));
	const puedePedir = $derived(!activa && f.estado !== 'disponible' && (f.tipo === 'pelicula' || pedibles.length > 0));

	async function seguimiento(p: Peticion) {
		const [d, e] = await Promise.all([
			api.descargas({ obra_id: p.obra_id }).catch(() => null),
			api.eventos({ obra_id: p.obra_id }).catch(() => null)
		]);
		descarga = d?.items.find((x) => x.estado !== 'eliminada') ?? null;
		eventos = e?.items.filter((x) => x.fecha >= p.creada).slice(0, 8) ?? [];
	}

	// Sondeo mientras la petición esté viva (cada 2 s). Al terminar, recarga la ficha.
	const idActiva = $derived(activa ? peticion!.id : null);
	$effect(() => {
		const id = idActiva;
		if (!id) return;
		let vivo = true;
		const tick = async () => {
			const p = await api.peticion(id).catch(() => null);
			if (!p || !vivo) return;
			peticion = p;
			await seguimiento(p);
			if (!PETICION_ACTIVA.includes(p.estado)) refreshAll();
		};
		tick();
		const h = setInterval(tick, 2000);
		return () => { vivo = false; clearInterval(h); };
	});

	async function pedir() {
		enviando = true;
		fallo = '';
		try {
			peticion = await api.pedir({ tmdb_id: f.tmdb_id, tipo: f.tipo, ...(f.tipo === 'serie' ? { temporadas: elegidas } : {}) });
		} catch (e) {
			fallo = (e as Error).message;
		} finally {
			enviando = false;
		}
	}

	async function cancelar() {
		if (!peticion) return;
		await api.cancelarPeticion(peticion.id).catch((e) => (fallo = (e as Error).message));
		refreshAll();
	}

	const alternar = (n: number) => (elegidas = elegidas.includes(n) ? elegidas.filter((x) => x !== n) : [...elegidas, n]);
</script>

<svelte:head><title>{f.titulo} · Eco ARR</title></svelte:head>

<article>
	<div class="cabecera">
		<Fondo src={imagen(f.fondo, 'w1280')} id={f.tmdb_id} />
		<div class="contenedor cab-contenido">
			<div class="poster"><Poster src={imagen(f.poster, 'w780')} titulo={f.titulo} id={f.tmdb_id} /></div>
			<div class="datos">
				<h1>{f.titulo}</h1>
				{#if f.titulo_original !== f.titulo}<div class="tenue original">{f.titulo_original}</div>{/if}
				<div class="meta">
					<span>{f.anio}</span>
					<span>{f.tipo === 'pelicula' ? 'Película' : `Serie · ${f.temporadas.filter((t) => t.numero > 0).length} temp.`}</span>
					{#if f.duracion_min}<span>{f.duracion_min} min{f.tipo === 'serie' ? '/ep' : ''}</span>{/if}
					{#if f.nota}<span>★ {f.nota.toFixed(1)}</span>{/if}
					{#if f.en_emision}<span class="emision">En emisión</span>{/if}
				</div>
				<div class="generos">{f.generos.join(' · ')}{f.anime ? ' · Anime' : ''}</div>
				<EstadoBiblioteca estado={f.estado} />
			</div>
		</div>
	</div>

	<div class="contenedor"><div class="principal">
		{#if peticion}
			<section class="tarjeta-peticion">
				<div class="fila">
					<h2>Petición</h2>
					<EstadoPeticion estado={peticion.estado} />
				</div>
				<div class="tenue pequeno">
					{peticion.usuario ?? `usuario ${peticion.usuario_id}`} · {haceCuanto(peticion.creada)}
					{#if peticion.obra?.raiz}· {peticion.obra.raiz}{/if}
					{#if peticion.temporadas?.length}· T{peticion.temporadas.join(', T')}{/if}
				</div>
				{#if peticion.motivo}<div class="pequeno">{peticion.motivo}</div>{/if}
				{#if descarga}
					<div class="descarga">
						<div class="release" title={descarga.nombre}>{descarga.nombre}</div>
						<Progreso valor={descarga.progreso} />
						<div class="tenue pequeno fila">
							<span>{Math.round(descarga.progreso * 100)} %{descarga.tamano ? ` de ${bytes(descarga.tamano)}` : ''}</span>
							<span>
								{#if descarga.velocidad_bps}{bytes(descarga.velocidad_bps)}/s{/if}
								{#if descarga.eta_segundos}· quedan {duracion(descarga.eta_segundos)}{/if}
							</span>
						</div>
						<div class="tenue pequeno">Transmission · {descarga.estado}</div>
					</div>
				{/if}
				{#if eventos.length}
					<ol class="historial">
						{#each eventos as h (h.id)}
							<li class={h.nivel}><span class="punto"></span><div><div>{h.mensaje}</div><div class="tenue pequeno">{haceCuanto(h.fecha)}</div></div></li>
						{/each}
					</ol>
				{/if}
				{#if activa && (peticion.estado === 'pendiente' || peticion.estado === 'aprobada' || peticion.estado === 'buscando')}
					<button class="boton secundario" onclick={cancelar}>Cancelar petición</button>
				{/if}
			</section>
		{/if}

		{#if puedePedir}
			<section class="pedir">
				{#if f.tipo === 'serie'}
					<h2>Temporadas</h2>
					<div class="temporadas">
						{#each f.temporadas as t (t.numero)}
							{@const libre = t.estado === 'no_disponible' || t.estado === 'parcial'}
							<label class="temporada" class:deshabilitada={!libre}>
								<input type="checkbox" disabled={!libre} checked={elegidas.includes(t.numero)} onchange={() => alternar(t.numero)} />
								<span>{t.numero === 0 ? 'Especiales' : t.nombre}</span>
								<span class="tenue pequeno">{t.episodios} ep.</span>
								<EstadoBiblioteca estado={t.estado} />
							</label>
						{/each}
					</div>
				{/if}
				<button class="boton grande" onclick={pedir} disabled={enviando || (f.tipo === 'serie' && !elegidas.length)}>
					{enviando ? 'Enviando…' : f.tipo === 'serie' ? `Pedir ${elegidas.length} temporada${elegidas.length === 1 ? '' : 's'}` : 'Pedir película'}
				</button>
				{#if fallo}<p class="error">{fallo}</p>{/if}
			</section>
		{/if}

		<section>
			<h2>Sinopsis</h2>
			<p class="sinopsis">{f.resumen || 'Sin sinopsis en español.'}</p>
		</section>

		{#if f.tipo === 'serie' && !puedePedir}
			<section>
				<h2>Temporadas</h2>
				<div class="temporadas">
					{#each f.temporadas as t (t.numero)}
						<div class="temporada"><span>{t.numero === 0 ? 'Especiales' : t.nombre}</span><span class="tenue pequeno">{t.episodios} ep.</span><EstadoBiblioteca estado={t.estado} /></div>
					{/each}
				</div>
			</section>
		{/if}
	</div></div>
</article>

<style>
	.cabecera { position: relative; margin-top: -56px; padding-top: 56px; }
	.cab-contenido { position: relative; display: flex; gap: 16px; align-items: flex-end; padding-top: 60px; padding-bottom: 18px; }
	.poster { width: 120px; flex: none; }
	.datos { min-width: 0; display: grid; gap: 6px; justify-items: start; }
	h1 { font-size: 24px; }
	.original { font-size: 13px; }
	.meta { display: flex; flex-wrap: wrap; gap: 4px 12px; font-size: 13px; color: var(--tenue); }
	.emision { color: var(--ok); }
	.generos { font-size: 13px; color: var(--tenue); }
	.principal { display: grid; gap: 22px; max-width: 760px; }
	h2 { font-size: 16px; margin-bottom: 10px; }
	.sinopsis { margin: 0; color: #cfd3dd; }
	.pequeno { font-size: 12.5px; }
	.fila { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
	.fila h2 { margin: 0; }
	.tarjeta-peticion { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 14px; display: grid; gap: 10px; }
	.descarga { display: grid; gap: 6px; padding: 10px; border-radius: var(--radio); background: var(--superficie-2); }
	.release { font-family: ui-monospace, monospace; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.historial { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
	.historial li { display: flex; gap: 10px; font-size: 13.5px; }
	.punto { width: 8px; height: 8px; border-radius: 50%; background: var(--borde); margin-top: 6px; flex: none; }
	.historial li:first-child .punto { background: var(--acento); }
	.historial li.error .punto { background: var(--error); }
	.pedir { display: grid; gap: 12px; }
	.grande { width: 100%; min-height: 50px; font-size: 16px; }
	.temporadas { display: grid; gap: 6px; }
	.temporada { display: grid; grid-template-columns: auto 1fr auto auto; align-items: center; gap: 10px; padding: 10px 12px; background: var(--superficie); border-radius: var(--radio); }
	div.temporada { grid-template-columns: 1fr auto auto; }
	.temporada input { width: 18px; height: 18px; accent-color: var(--acento); }
	.deshabilitada { opacity: .6; }
	.error { color: var(--error); margin: 0; }
	@media (min-width: 900px) {
		.cab-contenido { padding-top: 160px; padding-bottom: 32px; gap: 32px; }
		.poster { width: 220px; }
		h1 { font-size: 38px; }
		.grande { width: auto; justify-self: start; padding: 0 32px; }
	}
</style>
