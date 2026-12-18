<script lang="ts">
	let { valor }: { valor: number } = $props();
</script>

<div class="barra" role="progressbar" aria-valuenow={Math.round(valor * 100)} aria-valuemin={0} aria-valuemax={100}>
	<div style:width="{Math.round(valor * 100)}%"></div>
</div>

<style>
	.barra { height: 6px; border-radius: 3px; background: var(--chip-fondo); overflow: hidden; }
	div > div { height: 100%; background: linear-gradient(90deg, var(--acento), var(--acento-2)); transition: width .6s; }
</style>
