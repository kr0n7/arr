<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { api, type ClienteDescarga, type NuevoClienteDescarga, type TipoClienteDescarga } from '#lib/api/index.ts';
	let { data } = $props();

	const esAdmin = $derived(data.yo?.rol === 'admin');
	let fallo = $state('');
	let aviso = $state('');
	let abierto = $state(false);
	let borrando = $state<number | null>(null);
	let pruebas = $state<Record<number, string>>({});

	let tipo = $state<TipoClienteDescarga | ''>('');
	let nombre = $state('');
	let url = $state('');
	let usuario = $state('');
	let secreto = $state('');
	let prioridad = $state(1);

	const tipoSel = $derived(data.tipos.find((t) => t.tipo === tipo));
	function elegirTipo(v: TipoClienteDescarga) {
		tipo = v;
		const t = data.tipos.find((x) => x.tipo === v);
		if (!t) return;
		url = t.url;
		secreto = t.secreto_ref;
		if (!nombre) nombre = t.nombre;
	}

	async function crear(e: SubmitEvent) {
		e.preventDefault();
		if (!tipo) return;
		fallo = aviso = '';
		const n: NuevoClienteDescarga = {
			nombre: nombre.trim(), tipo, url: url.trim(), usuario: usuario.trim() || null,
			secreto_ref: secreto.trim() || null, prioridad, activo: true
		};
		try {
			const c = await api.crearCliente(n);
			aviso = c.secreto_ref && !c.secreto_presente
				? `«${c.nombre}» creado. Falta la sección [${c.secreto_ref}] con password en el fichero de secretos.`
				: `«${c.nombre}» creado.`;
			abierto = false;
			nombre = url = usuario = secreto = '';
			tipo = '';
			refreshAll();
		} catch (err) { fallo = (err as Error).message; }
	}

	async function alternar(c: ClienteDescarga) {
		fallo = '';
		try { await api.editarCliente(c.id, { activo: !c.activo }); refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function guardarPrioridad(c: ClienteDescarga, e: SubmitEvent) {
		e.preventDefault();
		const v = Number(new FormData(e.currentTarget as HTMLFormElement).get('prioridad'));
		fallo = '';
		try { await api.editarCliente(c.id, { prioridad: v }); aviso = `Prioridad de «${c.nombre}» guardada.`; refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function borrar(c: ClienteDescarga) {
		if (borrando !== c.id) { borrando = c.id; return; }
		fallo = '';
		try { await api.borrarCliente(c.id); borrando = null; aviso = `«${c.nombre}» quitado.`; refreshAll(); } catch (err) { fallo = (err as Error).message; }
	}
	async function probar(c: ClienteDescarga) {
		fallo = '';
		pruebas[c.id] = 'Probando…';
		try {
			const r = await api.probarCliente(c.id);
			pruebas[c.id] = r.ok ? `Conectado: ${r.version}` : `Error: ${r.error}`;
		} catch (err) { pruebas[c.id] = `Error: ${(err as Error).message}`; }
	}
</script>

<svelte:head><title>Clientes de descarga · Eco ARR</title></svelte:head>

<div class="contenedor">
	<div class="fila cab">
		<h1>Clientes de descarga</h1>
		{#if esAdmin}<button class="boton" onclick={() => (abierto = !abierto)}>{abierto ? 'Cerrar' : 'Añadir'}</button>{/if}
	</div>
	<p class="tenue pequeno">Las descargas nuevas van al cliente activo de menor prioridad. Cada descarga se sigue en el cliente al que se envió.</p>
	{#if aviso}<p class="aviso">{aviso}</p>{/if}
	{#if fallo}<p class="error">{fallo}</p>{/if}

	{#if abierto}
		<form class="tarjeta alta" onsubmit={crear}>
			<h2>Nuevo cliente</h2>
			<label>Tipo
				<select class="campo" required value={tipo} onchange={(e) => elegirTipo((e.currentTarget as HTMLSelectElement).value as TipoClienteDescarga)}>
					<option value="" disabled>Elige…</option>
					{#each data.tipos as t}<option value={t.tipo}>{t.nombre}</option>{/each}
				</select>
			</label>
			<label>Nombre <input class="campo" required maxlength="100" bind:value={nombre} /></label>
			<label>URL <input class="campo" required type="url" bind:value={url} placeholder="http://servidor:9091/transmission/rpc" /></label>
			<label>Usuario <input class="campo" bind:value={usuario} placeholder="vacío si no pide login" autocomplete="off" /></label>
			<label>Sección de secretos <input class="campo" bind:value={secreto} placeholder="p. ej. transmission" /></label>
			{#if tipoSel}
				<p class="tenue pequeno">
					La contraseña va en el fichero de secretos: <code>[{secreto || tipoSel.secreto_ref}] password = "…"</code>.
					{#if secreto === tipoSel.secreto_ref}{tipoSel.secreto_presente ? 'Ya existe.' : 'No existe todavía.'}{/if}
				</p>
			{/if}
			<label>Prioridad (menor = preferido) <input class="campo" type="number" min="0" bind:value={prioridad} /></label>
			<button class="boton" type="submit" disabled={!tipo}>Crear</button>
		</form>
	{/if}

	{#each data.clientes as c (c.id)}
		<section class="tarjeta" class:inactivo={!c.activo}>
			<div class="fila">
				<div class="min">
					<strong>{c.nombre}</strong>{#if c.preferido} <span class="chip">preferido</span>{/if}
					<div class="tenue pequeno corta">{c.tipo} · {c.url} · prioridad {c.prioridad}</div>
				</div>
				{#if esAdmin}
					<label class="interruptor"><input type="checkbox" checked={c.activo} onchange={() => alternar(c)} /> {c.activo ? 'Activo' : 'Parado'}</label>
				{/if}
			</div>
			{#if c.secreto_ref && !c.secreto_presente}
				<p class="error pequeno">Falta la sección [{c.secreto_ref}] en el fichero de secretos.</p>
			{/if}
			{#if pruebas[c.id]}<p class="pequeno">{pruebas[c.id]}</p>{/if}
			{#if esAdmin}
				<form class="fila prioridad" onsubmit={(e) => guardarPrioridad(c, e)}>
					<label>Prioridad <input class="campo" name="prioridad" type="number" min="0" value={c.prioridad} /></label>
					<button class="boton secundario" type="submit">Guardar</button>
				</form>
				<div class="acciones">
					<button class="boton secundario" onclick={() => probar(c)}>Probar conexión</button>
					<button class="boton secundario peligro" onclick={() => borrar(c)}>{borrando === c.id ? 'Pulsa otra vez para quitar' : 'Quitar'}</button>
				</div>
			{/if}
		</section>
	{:else}
		<p class="tenue">No hay clientes. Sin ninguno, EcoARR usa el de la configuración (ECOARR_TRANSMISSION_URL), si existe.</p>
	{/each}
</div>

<style>
	h1 { font-size: 24px; margin: 16px 0; }
	h2 { font-size: 16px; margin: 0; }
	.cab { margin-bottom: 4px; }
	.tarjeta { background: var(--superficie); border: 1px solid var(--borde); border-radius: 14px; padding: 14px; display: grid; gap: 10px; margin-bottom: 12px; }
	.inactivo { opacity: .65; }
	.fila { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
	.prioridad { justify-content: flex-start; align-items: end; }
	.min { min-width: 0; }
	.corta { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
	.pequeno { font-size: 12.5px; }
	.chip { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: var(--acento); color: #0b0d12; margin-left: 6px; }
	label { display: grid; gap: 4px; font-size: 13px; color: var(--tenue); }
	.interruptor { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
	.interruptor input { width: 18px; height: 18px; accent-color: var(--acento); }
	.acciones { display: flex; gap: 8px; flex-wrap: wrap; }
	.peligro { color: var(--error); }
	.aviso { color: var(--ok); }
	.error { color: var(--error); margin: 0; }
	p { margin: 0; }
</style>
