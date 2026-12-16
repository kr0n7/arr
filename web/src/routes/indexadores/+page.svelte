<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api, type Indexador, type NuevoIndexador, type PerfilHuella } from '#lib/api/index.ts';
	let { data } = $props();

	const esAdmin = $derived(data.yo?.rol === 'admin');
	const PERFILES: { v: PerfilHuella; t: string }[] = [
		{ v: 'automatismo', t: 'Automatismo (igual que Prowlarr)' },
		{ v: 'usuario', t: 'Usuario (navegador, ritmo conservador)' },
		{ v: 'identificado', t: 'Identificado como Sparrow (bajo impacto)' }
	];

	let fallo = $state('');
	let aviso = $state('');
	let abierto = $state(false);
	let borrando = $state<number | null>(null);

	// Alta
	let tipo = $state('');
	let nombre = $state('');
	let url = $state('');
	let secreto = $state('');
	let perfil = $state<PerfilHuella>('automatismo');
	let prioridad = $state(25);
	let consultas = $state(300);
	let grabs = $state(10);
	let ventanaH = $state(24);
	let intervalo = $state(2);
	let ajustesTxt = $state('');

	const tipoSel = $derived(data.tipos.find((t) => t.tipo === tipo));
	function elegirTipo(v: string) {
		tipo = v;
		const t = data.tipos.find((x) => x.tipo === v);
		if (!t) return;
		url = t.url_base;
		secreto = t.secreto_ref ?? '';
		if (t.perfil_huella) perfil = t.perfil_huella;
		if (t.presupuesto) {
			consultas = t.presupuesto.max_consultas ?? 0;
			grabs = t.presupuesto.max_grabs ?? 0;
			ventanaH = t.presupuesto.ventana_segundos / 3600;
			intervalo = t.presupuesto.intervalo_min_segundos;
		}
		if (!nombre) nombre = t.nombre.split(' (')[0];
	}

	async function crear(e: SubmitEvent) {
		e.preventDefault();
		fallo = aviso = '';
		let ajustes: Record<string, unknown> | undefined;
		if (ajustesTxt.trim()) {
			try { ajustes = JSON.parse(ajustesTxt); } catch { fallo = 'Ajustes: JSON no válido'; return; }
		}
		const n: NuevoIndexador = {
			nombre: nombre.trim(), tipo, url_base: url.trim(), secreto_ref: secreto.trim() || null, perfil_huella: perfil,
			prioridad, activo: true, ...(ajustes ? { ajustes } : {}),
			presupuestos: [{ ventana_segundos: Math.round(ventanaH * 3600), max_consultas: consultas, max_grabs: grabs, intervalo_min_segundos: intervalo }]
		};
		try {
			const i = await api.crearIndexador(n);
			aviso = i.secreto_presente === false && i.secreto_ref
				? `«${i.nombre}» creado. Falta la sección [${i.secreto_ref}] en el fichero de secretos: hasta entonces no podrá conectarse.`
				: `«${i.nombre}» creado.`;
			abierto = false;
			nombre = tipo = url = secreto = ajustesTxt = '';
			refreshAll();
		} catch (err) { fallo = (err as Error).message; }
	}

	async function alternar(i: Indexador) {
		fallo = '';
		try { await api.editarIndexador(i.id, { activo: !i.activo }); refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function borrar(i: Indexador) {
		if (borrando !== i.id) { borrando = i.id; return; }
		fallo = '';
		try { await api.borrarIndexador(i.id); borrando = null; aviso = `«${i.nombre}» quitado.`; refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function probar(i: Indexador) {
		fallo = '';
		try { await api.probarIndexador(i.id); aviso = `Prueba de «${i.nombre}» encolada: el resultado sale en los eventos.`; } catch (err) { fallo = (err as Error).message; }
	}
	async function limites(i: Indexador, e: SubmitEvent) {
		e.preventDefault();
		const f = new FormData(e.currentTarget as HTMLFormElement);
		const num = (k: string) => (f.get(k) === '' ? null : Number(f.get(k)));
		fallo = '';
		try {
			await api.ponerPresupuestos(i.id, [{
				ventana_segundos: Math.round(Number(f.get('ventana')) * 3600), max_consultas: num('consultas'),
				max_grabs: num('grabs'), intervalo_min_segundos: Number(f.get('intervalo') || 0)
			}]);
			aviso = `Límites de «${i.nombre}» guardados.`;
			refreshAll();
		} catch (err) { fallo = (err as Error).message; }
	}
	const horas = (s: number) => Math.round((s / 3600) * 100) / 100;
</script>

<svelte:head><title>Indexadores · Sparrow</title></svelte:head>

<div class="contenedor">
	<div class="fila cab">
		<h1>Indexadores</h1>
		{#if esAdmin}<button class="boton" onclick={() => (abierto = !abierto)}>{abierto ? 'Cerrar' : 'Añadir'}</button>{/if}
	</div>
	{#if aviso}<p class="aviso">{aviso}</p>{/if}
	{#if fallo}<p class="error">{fallo}</p>{/if}

	{#if abierto}
		<form class="tarjeta alta" onsubmit={crear}>
			<h2>Nuevo indexador</h2>
			<label>Tipo
				<select class="campo" required value={tipo} onchange={(e) => elegirTipo((e.currentTarget as HTMLSelectElement).value)}>
					<option value="" disabled>Elige…</option>
					{#each data.tipos as t}<option value={t.tipo}>{t.nombre}</option>{/each}
				</select>
			</label>
			<label>Nombre <input class="campo" required maxlength="100" bind:value={nombre} /></label>
			<label>URL <input class="campo" required type="url" bind:value={url} placeholder="https://…" /></label>
			<label>Sección de secretos <input class="campo" bind:value={secreto} placeholder="p. ej. mi_indexador" /></label>
			{#if tipoSel}
				<p class="tenue pequeno">
					Credenciales en el fichero de secretos, sección <code>[{secreto || tipoSel.secreto_ref || '…'}]</code>: {tipoSel.claves.join(', ')}.
					{#if tipoSel.secreto_ref && secreto === tipoSel.secreto_ref}{tipoSel.secreto_presente ? 'Ya existe.' : 'No existe todavía.'}{/if}
				</p>
			{/if}
			<label>Perfil de huella
				<select class="campo" bind:value={perfil}>{#each PERFILES as p}<option value={p.v}>{p.t}</option>{/each}</select>
			</label>
			<div class="rejilla">
				<label>Consultas máx. <input class="campo" type="number" min="0" bind:value={consultas} /></label>
				<label>Descargas máx. <input class="campo" type="number" min="0" bind:value={grabs} /></label>
				<label>Cada (horas) <input class="campo" type="number" min="0.02" step="any" bind:value={ventanaH} /></label>
				<label>Pausa mín. (s) <input class="campo" type="number" min="0" bind:value={intervalo} /></label>
				<label>Prioridad <input class="campo" type="number" bind:value={prioridad} /></label>
			</div>
			<details>
				<summary class="tenue pequeno">Ajustes avanzados (JSON)</summary>
				<textarea class="campo" rows="4" bind:value={ajustesTxt} placeholder={'{"seed_ratio": 1.5}'}></textarea>
			</details>
			<button class="boton" type="submit" disabled={!tipo}>Crear</button>
		</form>
	{/if}

	{#each data.indexadores as i (i.id)}
		{@const p = data.usos[i.id]?.[0]}
		<section class="tarjeta" class:inactivo={!i.activo}>
			<div class="fila">
				<div class="min">
					<strong>{i.nombre}</strong>
					<div class="tenue pequeno corta">{i.tipo} · {i.url_base} · prioridad {i.prioridad}</div>
				</div>
				{#if esAdmin}
					<label class="interruptor"><input type="checkbox" checked={i.activo} onchange={() => alternar(i)} /> {i.activo ? 'Activo' : 'Parado'}</label>
				{/if}
			</div>
			{#if i.secreto_ref && i.secreto_presente === false}
				<p class="error pequeno">Falta la sección [{i.secreto_ref}] en el fichero de secretos.</p>
			{/if}
			{#if p}
				<div class="tenue pequeno">Uso: {p.usado_consultas}/{p.max_consultas ?? '∞'} consultas · {p.usado_grabs}/{p.max_grabs ?? '∞'} descargas cada {horas(p.ventana_segundos)} h{#if p.libre_desde} · agotado hasta {new Date(p.libre_desde).toLocaleString('es-ES')}{/if}</div>
			{/if}
			{#if esAdmin}
				<details>
					<summary class="tenue pequeno">Límites</summary>
					<form class="rejilla limites" onsubmit={(e) => limites(i, e)}>
						<label>Consultas máx. <input class="campo" name="consultas" type="number" min="0" value={p?.max_consultas ?? ''} /></label>
						<label>Descargas máx. <input class="campo" name="grabs" type="number" min="0" value={p?.max_grabs ?? ''} /></label>
						<label>Cada (horas) <input class="campo" name="ventana" type="number" min="0.02" step="any" required value={horas(p?.ventana_segundos ?? 86400)} /></label>
						<label>Pausa mín. (s) <input class="campo" name="intervalo" type="number" min="0" value={p?.intervalo_min_segundos ?? 0} /></label>
						<button class="boton secundario" type="submit">Guardar límites</button>
					</form>
				</details>
				<div class="acciones">
					<button class="boton secundario" onclick={() => probar(i)}>Probar</button>
					<button class="boton secundario peligro" onclick={() => borrar(i)}>{borrando === i.id ? 'Pulsa otra vez para quitar' : 'Quitar'}</button>
				</div>
			{/if}
		</section>
	{:else}
		<p class="tenue">No hay indexadores.</p>
	{/each}
</div>

<style>
	h1 { font-size: 24px; margin: 16px 0; }
	h2 { font-size: 16px; margin: 0; }
	.cab { margin-bottom: 4px; }
	.tarjeta { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 14px; display: grid; gap: 10px; margin-bottom: 12px; }
	.inactivo { opacity: .65; }
	.fila { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
	.min { min-width: 0; }
	.corta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.pequeno { font-size: 12.5px; }
	label { display: grid; gap: 4px; font-size: 13px; color: var(--tenue); }
	.interruptor { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
	.interruptor input { width: 18px; height: 18px; accent-color: var(--acento); }
	.rejilla { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }
	.limites { margin-top: 10px; align-items: end; }
	.acciones { display: flex; gap: 8px; flex-wrap: wrap; }
	.peligro { color: var(--error); }
	.aviso { color: var(--ok); }
	.error { color: var(--error); margin: 0; }
	textarea { font-family: ui-monospace, monospace; font-size: 13px; width: 100%; margin-top: 6px; }
	summary { cursor: pointer; }
	@media (min-width: 700px) { .rejilla { grid-template-columns: repeat(5, 1fr); } }
</style>
