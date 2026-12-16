<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api, type AjustesClienteDescarga, type ClienteDescarga, type NuevoClienteDescarga, type TipoClienteDescarga } from '#lib/api/index.ts';
	let { data } = $props();

	const esAdmin = $derived(data.yo?.rol === 'admin');

	let fallo = $state('');
	let aviso = $state('');
	let editando = $state<number | 'nuevo' | null>(null);
	let borrando = $state<number | null>(null);
	let pruebas = $state<Record<number, string>>({});

	// Formulario (alta y edición)
	let tipo = $state<TipoClienteDescarga | ''>('');
	let nombre = $state('');
	let url = $state('');
	let secreto = $state('');
	let usuario = $state('');
	let carpeta = $state('');
	let carpetaPeli = $state('');
	let etiquetaPeli = $state('');
	let carpetaSerie = $state('');
	let etiquetaSerie = $state('');
	let remota = $state('');
	let local = $state('');
	let prioridad = $state(25);

	const tipoSel = $derived(data.tipos.find((t) => t.tipo === tipo));

	function limpiar() {
		tipo = ''; nombre = url = secreto = usuario = carpeta = carpetaPeli = etiquetaPeli = '';
		carpetaSerie = etiquetaSerie = remota = local = ''; prioridad = 25;
	}
	function nuevo() {
		limpiar();
		editando = editando === 'nuevo' ? null : 'nuevo';
	}
	function editar(c: ClienteDescarga) {
		if (editando === c.id) { editando = null; return; }
		const a = c.ajustes ?? {};
		tipo = c.tipo; nombre = c.nombre; url = c.url; secreto = c.secreto_ref ?? ''; usuario = a.usuario ?? '';
		carpeta = a.carpeta ?? '';
		carpetaPeli = a.categorias?.pelicula?.carpeta ?? ''; etiquetaPeli = a.categorias?.pelicula?.etiqueta ?? '';
		carpetaSerie = a.categorias?.serie?.carpeta ?? ''; etiquetaSerie = a.categorias?.serie?.etiqueta ?? '';
		remota = a.mapeo_rutas?.remota ?? ''; local = a.mapeo_rutas?.local ?? '';
		prioridad = c.prioridad;
		editando = c.id;
	}
	function elegirTipo(v: string) {
		tipo = v as TipoClienteDescarga;
		const t = data.tipos.find((x) => x.tipo === v);
		if (!t) return;
		if (!url) url = t.url_ejemplo;
		if (!secreto) secreto = t.secreto_ref;
		if (!nombre) nombre = t.nombre.split(' (')[0];
	}

	const txt = (s: string) => s.trim() || null;
	function ajustes(): AjustesClienteDescarga {
		const cat = (c: string, e: string) => (txt(c) || txt(e) ? { carpeta: txt(c), etiqueta: txt(e) } : undefined);
		const categorias: AjustesClienteDescarga['categorias'] = {};
		const p = cat(carpetaPeli, etiquetaPeli), s = cat(carpetaSerie, etiquetaSerie);
		if (p) categorias.pelicula = p;
		if (s) categorias.serie = s;
		return {
			usuario: txt(usuario), carpeta: txt(carpeta), categorias,
			mapeo_rutas: txt(remota) && txt(local) ? { remota: remota.trim(), local: local.trim() } : null
		};
	}

	async function guardar(e: SubmitEvent) {
		e.preventDefault();
		fallo = aviso = '';
		if (!tipo) return;
		const n: NuevoClienteDescarga = {
			nombre: nombre.trim(), tipo, url: url.trim(), secreto_ref: txt(secreto), ajustes: ajustes(), prioridad, activo: true
		};
		try {
			const c = editando === 'nuevo' ? await api.crearCliente(n)
				: await api.editarCliente(editando as number, { ...n, activo: undefined });
			aviso = c.secreto_ref && !c.secreto_presente
				? `«${c.nombre}» guardado. Falta la sección [${c.secreto_ref}] en el fichero de secretos.`
				: `«${c.nombre}» guardado.`;
			editando = null;
			limpiar();
			refreshAll();
		} catch (err) { fallo = (err as Error).message; }
	}
	async function alternar(c: ClienteDescarga) {
		fallo = '';
		try { await api.editarCliente(c.id, { activo: !c.activo }); refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function borrar(c: ClienteDescarga) {
		if (borrando !== c.id) { borrando = c.id; return; }
		fallo = '';
		try { await api.borrarCliente(c.id); borrando = null; aviso = `«${c.nombre}» quitado.`; refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function probar(c: ClienteDescarga) {
		pruebas[c.id] = 'Probando…';
		try {
			const r = await api.probarCliente(c.id);
			pruebas[c.id] = r.ok ? `Conectado: ${r.version}` : `Error: ${r.detalle}`;
		} catch (err) { pruebas[c.id] = `Error: ${(err as Error).message}`; }
	}
</script>

<svelte:head><title>Clientes de descarga · Sparrow</title></svelte:head>

{#snippet formulario()}
	<form class="tarjeta alta" onsubmit={guardar}>
		<h2>{editando === 'nuevo' ? 'Nuevo cliente' : `Editar «${nombre}»`}</h2>
		<label>Tipo
			<select class="campo" required value={tipo} onchange={(e) => elegirTipo((e.currentTarget as HTMLSelectElement).value)}>
				<option value="" disabled>Elige…</option>
				{#each data.tipos as t}<option value={t.tipo}>{t.nombre}</option>{/each}
			</select>
		</label>
		<label>Nombre <input class="campo" required maxlength="100" bind:value={nombre} /></label>
		<label>URL <input class="campo" required type="url" bind:value={url} placeholder={tipoSel?.url_ejemplo ?? 'http://…'} /></label>
		<div class="rejilla">
			<label>Sección de secretos <input class="campo" bind:value={secreto} placeholder="p. ej. transmission" /></label>
			<label>Usuario (si no va en secretos) <input class="campo" bind:value={usuario} autocomplete="off" /></label>
		</div>
		{#if tipoSel}
			<p class="tenue pequeno">Credenciales en el fichero de secretos, sección <code>[{secreto || '…'}]</code>: {tipoSel.claves.join(', ')}. La contraseña nunca se guarda en la base de datos.</p>
		{/if}
		<h3>Carpetas de descarga <span class="tenue pequeno">(rutas tal como las ve el cliente)</span></h3>
		<label>Por defecto <input class="campo" bind:value={carpeta} placeholder="vacío = la del cliente" /></label>
		<div class="rejilla">
			<label>Películas: carpeta <input class="campo" bind:value={carpetaPeli} placeholder="p. ej. /downloads/peliculas" /></label>
			<label>Películas: etiqueta <input class="campo" bind:value={etiquetaPeli} placeholder="p. ej. peliculas" /></label>
			<label>Series: carpeta <input class="campo" bind:value={carpetaSerie} placeholder="p. ej. /downloads/series" /></label>
			<label>Series: etiqueta <input class="campo" bind:value={etiquetaSerie} placeholder="p. ej. series" /></label>
		</div>
		<h3>Mapeo de rutas <span class="tenue pequeno">(si el cliente y Sparrow ven las descargas en rutas distintas)</span></h3>
		<div class="rejilla">
			<label>Ruta en el cliente <input class="campo" bind:value={remota} placeholder="p. ej. /downloads" /></label>
			<label>Misma ruta en Sparrow <input class="campo" bind:value={local} placeholder="p. ej. /media/downloads" /></label>
		</div>
		<label class="corto">Prioridad <span class="tenue pequeno">(el activo con número más bajo recibe las descargas)</span>
			<input class="campo" type="number" bind:value={prioridad} />
		</label>
		<div class="acciones">
			<button class="boton" type="submit" disabled={!tipo}>Guardar</button>
			<button class="boton secundario" type="button" onclick={() => (editando = null)}>Cancelar</button>
		</div>
	</form>
{/snippet}

<div class="contenedor">
	<div class="fila cab">
		<h1>Clientes de descarga</h1>
		{#if esAdmin}<button class="boton" onclick={nuevo}>{editando === 'nuevo' ? 'Cerrar' : 'Añadir'}</button>{/if}
	</div>
	{#if aviso}<p class="aviso">{aviso}</p>{/if}
	{#if fallo}<p class="error">{fallo}</p>{/if}

	{#if editando === 'nuevo'}{@render formulario()}{/if}

	{#each data.clientes as c, k (c.id)}
		<section class="tarjeta" class:inactivo={!c.activo}>
			<div class="fila">
				<div class="min">
					<strong>{c.nombre}</strong>{#if c.activo && k === data.clientes.findIndex((x) => x.activo)} <span class="chip">en uso</span>{/if}
					<div class="tenue pequeno corta">{c.tipo} · {c.url} · prioridad {c.prioridad}</div>
				</div>
				{#if esAdmin}
					<label class="interruptor"><input type="checkbox" checked={c.activo} onchange={() => alternar(c)} /> {c.activo ? 'Activo' : 'Parado'}</label>
				{/if}
			</div>
			{#if c.secreto_ref && !c.secreto_presente}
				<p class="error pequeno">Falta la sección [{c.secreto_ref}] en el fichero de secretos.</p>
			{/if}
			<div class="tenue pequeno">
				Descargas en {c.ajustes?.carpeta || 'la carpeta del cliente'}
				{#if c.ajustes?.categorias?.pelicula}· películas: {c.ajustes.categorias.pelicula.carpeta ?? '—'}{c.ajustes.categorias.pelicula.etiqueta ? ` (${c.ajustes.categorias.pelicula.etiqueta})` : ''}{/if}
				{#if c.ajustes?.categorias?.serie}· series: {c.ajustes.categorias.serie.carpeta ?? '—'}{c.ajustes.categorias.serie.etiqueta ? ` (${c.ajustes.categorias.serie.etiqueta})` : ''}{/if}
				{#if c.ajustes?.mapeo_rutas}· {c.ajustes.mapeo_rutas.remota} → {c.ajustes.mapeo_rutas.local}{/if}
			</div>
			{#if pruebas[c.id]}<p class="pequeno" class:error={pruebas[c.id].startsWith('Error')} class:aviso={pruebas[c.id].startsWith('Conectado')}>{pruebas[c.id]}</p>{/if}
			{#if esAdmin}
				<div class="acciones">
					<button class="boton secundario" onclick={() => probar(c)}>Probar</button>
					<button class="boton secundario" onclick={() => editar(c)}>{editando === c.id ? 'Cerrar' : 'Editar'}</button>
					<button class="boton secundario peligro" onclick={() => borrar(c)}>{borrando === c.id ? 'Pulsa otra vez para quitar' : 'Quitar'}</button>
				</div>
			{/if}
		</section>
		{#if editando === c.id}{@render formulario()}{/if}
	{:else}
		<p class="tenue">No hay clientes de descarga. Sin uno activo no se puede descargar nada.</p>
	{/each}
</div>

<style>
	h1 { font-size: 24px; margin: 16px 0; }
	h2 { font-size: 16px; margin: 0; }
	h3 { font-size: 14px; margin: 6px 0 0; }
	.cab { margin-bottom: 4px; }
	.tarjeta { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 14px; display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; margin-bottom: 12px; overflow-wrap: anywhere; }
	.inactivo { opacity: .65; }
	.fila { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
	.min { min-width: 0; flex: 1; }
	.corta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.pequeno { font-size: 12.5px; margin: 0; }
	.chip { font-size: 11px; padding: 1px 8px; border-radius: 99px; background: var(--superficie-2); color: var(--acento); margin-left: 6px; }
	label { display: grid; gap: 4px; font-size: 13px; color: var(--tenue); }
	.corto { max-width: 320px; }
	.interruptor { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
	.interruptor input { width: 18px; height: 18px; accent-color: var(--acento); }
	.rejilla { display: grid; grid-template-columns: 1fr; gap: 10px; }
	.acciones { display: flex; gap: 8px; flex-wrap: wrap; }
	.peligro { color: var(--error); }
	.aviso { color: var(--ok); }
	.error { color: var(--error); margin: 0; }
	code { font-family: ui-monospace, monospace; font-size: 12px; }
	@media (min-width: 700px) { .rejilla { grid-template-columns: repeat(2, 1fr); } }
</style>
