<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api, type Descarga, type EpisodioFicha, type EpisodioRef, type EstadoBiblioteca as Estado, type Evento, type Peticion, type TemporadaFicha } from '#lib/api/index.ts';
	import { PETICION_ACTIVA, bytes, duracion, fechaCorta, haceCuanto, imagen } from '#lib/formato.ts';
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
	let enviando = $state(false);
	let fallo = $state('');
	// Selección: temporadas completas (número mostrado) y episodios sueltos (clave TMDB «t:n»).
	let completas = $state<number[]>([]);
	let sueltos = $state<Record<string, EpisodioRef>>({});
	let abiertas = $state<number[]>([]);
	let listas = $state<Record<number, EpisodioFicha[]>>({});
	let cargandoLista = $state<number | null>(null);

	const PEDIBLE_T: Estado[] = ['no_disponible', 'vigilado', 'parcial'];
	const PEDIBLE_E: Estado[] = ['no_disponible', 'vigilado'];
	const clave = (e: { tmdb_temporada: number; tmdb_numero: number }) => `${e.tmdb_temporada}:${e.tmdb_numero}`;

	// Sincroniza con lo que llega del load (navegación entre fichas).
	$effect(() => {
		peticion = data.peticion;
		descarga = null;
		eventos = [];
		sueltos = {};
		abiertas = [];
		listas = Object.fromEntries(data.ficha.temporadas.filter((t) => t.lista.length).map((t) => [t.numero, t.lista]));
		// Sin nada en la biblioteca se proponen todas las temporadas; si ya hay algo, nada marcado.
		completas = data.ficha.temporadas.every((t) => t.estado === 'no_disponible')
			? data.ficha.temporadas.filter((t) => t.numero > 0).map((t) => t.numero) : [];
	});

	const activa = $derived(!!peticion && PETICION_ACTIVA.includes(peticion.estado));
	const pedibles = $derived(f.temporadas.filter((t) => PEDIBLE_T.includes(t.estado)));
	const puedePedir = $derived(!activa && (f.tipo === 'pelicula' ? f.estado !== 'disponible' && f.estado !== 'descargando' : pedibles.length > 0));
	const nSueltos = $derived(Object.values(sueltos).filter((e) => !completas.includes(mostrada(e))).length);
	const hayAlgo = $derived(completas.length > 0 || nSueltos > 0);

	/** Temporada mostrada de un episodio elegido (puede no coincidir con la TMDB si hay mapa). */
	function mostrada(e: EpisodioRef): number {
		for (const [n, l] of Object.entries(listas)) if (l.some((x) => x.tmdb_temporada === e.temporada && x.tmdb_numero === e.numero)) return Number(n);
		return -1;
	}

	async function abrir(t: TemporadaFicha) {
		if (abiertas.includes(t.numero)) {
			abiertas = abiertas.filter((n) => n !== t.numero);
			return;
		}
		abiertas = [...abiertas, t.numero];
		if (listas[t.numero]) return;
		cargandoLista = t.numero;
		try {
			listas[t.numero] = await api.episodios(f.tmdb_id, t.numero);
		} catch (e) {
			fallo = (e as Error).message;
			abiertas = abiertas.filter((n) => n !== t.numero);
		} finally {
			cargandoLista = null;
		}
	}

	function alternarTemporada(n: number) {
		if (completas.includes(n)) completas = completas.filter((x) => x !== n);
		else {
			completas = [...completas, n];
			// los sueltos de esa temporada quedan cubiertos por la temporada entera
			const l = listas[n] ?? [];
			sueltos = Object.fromEntries(Object.entries(sueltos).filter(([k]) => !l.some((e) => clave(e) === k)));
		}
	}

	function alternarEpisodio(t: TemporadaFicha, e: EpisodioFicha) {
		const k = clave(e);
		if (completas.includes(t.numero)) {
			// desmarcar un episodio de una temporada entera: pasa a lista de sueltos sin él
			completas = completas.filter((x) => x !== t.numero);
			const resto = (listas[t.numero] ?? []).filter((x) => PEDIBLE_E.includes(x.estado) && clave(x) !== k);
			sueltos = { ...sueltos, ...Object.fromEntries(resto.map((x) => [clave(x), { temporada: x.tmdb_temporada, numero: x.tmdb_numero }])) };
			return;
		}
		if (sueltos[k]) {
			const { [k]: _, ...resto } = sueltos;
			sueltos = resto;
		} else sueltos = { ...sueltos, [k]: { temporada: e.tmdb_temporada, numero: e.tmdb_numero } };
	}

	const marcado = (t: TemporadaFicha, e: EpisodioFicha) => completas.includes(t.numero) ? PEDIBLE_E.includes(e.estado) : !!sueltos[clave(e)];

	/** Temporada mostrada = temporada TMDB entera (sin mapa): se pide como temporada; si no, por episodios. */
	function cuerpoSerie(): { temporadas: number[]; episodios: EpisodioRef[] } {
		const temporadas: number[] = [];
		const episodios: EpisodioRef[] = Object.values(sueltos).filter((e) => !completas.includes(mostrada(e)));
		for (const n of completas) {
			const t = f.temporadas.find((x) => x.numero === n);
			const l = listas[n];
			const igualTmdb = t && t.tmdb_temporadas.length === 1 && t.tmdb_temporadas[0] === n &&
				(!l || l.every((e) => e.tmdb_temporada === n && e.numero === e.tmdb_numero));
			if (igualTmdb) temporadas.push(n);
			else for (const e of l ?? []) if (PEDIBLE_E.includes(e.estado)) episodios.push({ temporada: e.tmdb_temporada, numero: e.tmdb_numero });
		}
		return { temporadas, episodios };
	}

	function textoBoton(): string {
		if (enviando) return 'Enviando…';
		if (f.tipo === 'pelicula') return 'Pedir película';
		const partes = [];
		if (completas.length) partes.push(`${completas.length} temporada${completas.length === 1 ? '' : 's'}`);
		if (nSueltos) partes.push(`${nSueltos} episodio${nSueltos === 1 ? '' : 's'}`);
		return partes.length ? `Pedir ${partes.join(' y ')}` : 'Elige temporadas o episodios';
	}

	const etiquetaEp = (e: EpisodioFicha) => (e.temporada === 0 ? `E${e.numero}` : `${e.temporada}x${String(e.numero).padStart(2, '0')}`);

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
			peticion = await api.pedir({ tmdb_id: f.tmdb_id, tipo: f.tipo, ...(f.tipo === 'serie' ? cuerpoSerie() : {}) });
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
</script>

<svelte:head><title>{f.titulo} · Sparrow</title></svelte:head>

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
				<EstadoBiblioteca estado={f.estado} esSerie={f.tipo === 'serie'} enEmision={f.en_emision} faltan={f.faltan_emitidos ?? 0} />
				{#if f.en_emision && f.proximo_episodio_fecha}<div class="tenue pequeno">Próximo episodio el {fechaCorta(f.proximo_episodio_fecha)}</div>{/if}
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
					{#if peticion.episodios?.length}· {peticion.episodios.length} episodio{peticion.episodios.length === 1 ? '' : 's'}{:else if peticion.temporadas?.length}· T{peticion.temporadas.join(', T')}{/if}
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
						<div class="tenue pequeno">Cliente de descarga · {descarga.estado}</div>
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

		{#if f.tipo === 'serie' && f.temporadas.length}
			<section class="pedir">
				<h2>Temporadas</h2>
				<div class="temporadas">
					{#each f.temporadas as t (t.numero)}
						{@const libre = puedePedir && PEDIBLE_T.includes(t.estado)}
						{@const abierta = abiertas.includes(t.numero)}
						<div class="temporada" class:deshabilitada={puedePedir && !libre}>
							{#if puedePedir}
								<input type="checkbox" aria-label="Pedir {t.nombre}" disabled={!libre} checked={completas.includes(t.numero)} onchange={() => alternarTemporada(t.numero)} />
							{/if}
							<button class="desplegar" onclick={() => abrir(t)} aria-expanded={abierta}>
								<span class="nombre">{t.numero === 0 ? 'Especiales' : t.nombre}</span>
								<span class="tenue pequeno">{t.episodios} ep.</span>
								<svg class:girada={abierta} viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M9 6l6 6-6 6" /></svg>
							</button>
							<EstadoBiblioteca estado={t.estado} esSerie enEmision={f.en_emision} faltan={t.faltan_emitidos ?? 0} />
						</div>
						{#if abierta}
							<div class="episodios">
								{#if cargandoLista === t.numero}
									<div class="tenue pequeno">Cargando episodios…</div>
								{:else}
									{#each listas[t.numero] ?? [] as e (clave(e))}
										{@const libreE = puedePedir && PEDIBLE_E.includes(e.estado)}
										<label class="episodio" class:deshabilitada={puedePedir && !libreE}>
											{#if puedePedir}
												<input type="checkbox" disabled={!libreE} checked={marcado(t, e)} onchange={() => alternarEpisodio(t, e)} />
											{/if}
											<span class="num">{etiquetaEp(e)}</span>
											<span class="titulo-ep">{e.titulo ?? `Episodio ${e.numero}`}{#if e.fecha_emision}<span class="tenue pequeno"> · {e.fecha_emision}</span>{/if}</span>
											<EstadoBiblioteca estado={e.estado} />
										</label>
									{:else}
										<div class="tenue pequeno">Sin episodios en TMDB.</div>
									{/each}
								{/if}
							</div>
						{/if}
					{/each}
				</div>
				{#if puedePedir}
					<button class="boton grande" onclick={pedir} disabled={enviando || !hayAlgo}>{textoBoton()}</button>
				{/if}
				{#if fallo}<p class="error">{fallo}</p>{/if}
			</section>
		{:else if puedePedir}
			<section class="pedir">
				<button class="boton grande" onclick={pedir} disabled={enviando}>{textoBoton()}</button>
				{#if fallo}<p class="error">{fallo}</p>{/if}
			</section>
		{/if}

		<section>
			<h2>Sinopsis</h2>
			<p class="sinopsis">{f.resumen || 'Sin sinopsis en español.'}</p>
		</section>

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
	.sinopsis { margin: 0; color: var(--texto-suave); }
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
	.temporada { display: flex; align-items: center; gap: 10px; padding: 6px 12px; background: var(--superficie); border-radius: var(--radio); }
	.temporada input, .episodio input { width: 18px; height: 18px; accent-color: var(--acento); flex: none; }
	.desplegar { flex: 1; min-width: 0; display: flex; align-items: center; gap: 10px; min-height: 40px; background: none; border: 0; color: inherit; font: inherit; text-align: left; cursor: pointer; padding: 0; }
	.desplegar .nombre { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.desplegar svg { transition: transform .15s; color: var(--tenue); flex: none; }
	.desplegar svg.girada { transform: rotate(90deg); }
	.episodios { display: grid; gap: 2px; margin: -2px 0 6px 18px; padding-left: 10px; border-left: 2px solid var(--borde); }
	.episodio { display: flex; align-items: center; gap: 10px; padding: 6px 4px; min-height: 40px; font-size: 14px; }
	.episodio .num { font-family: ui-monospace, monospace; font-size: 12.5px; color: var(--tenue); flex: none; min-width: 44px; }
	.titulo-ep { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.deshabilitada { opacity: .6; }
	.error { color: var(--error); margin: 0; }
	@media (min-width: 900px) {
		.cab-contenido { padding-top: 160px; padding-bottom: 32px; gap: 32px; }
		.poster { width: 220px; }
		h1 { font-size: 38px; }
		.grande { width: auto; justify-self: start; padding: 0 32px; }
	}
</style>
