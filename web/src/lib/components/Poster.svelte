<script lang="ts">
	import { tono } from '#lib/formato.ts';
	let { src, titulo, id, ancho = '100%' }: { src: string | null; titulo: string; id: number; ancho?: string } = $props();
	const h = $derived(tono(id));
</script>

<div class="poster" style:width={ancho} style:--h={h}>
	{#if src}
		<img {src} alt={titulo} loading="lazy" />
	{:else}
		<span>{titulo}</span>
	{/if}
</div>

<style>
	.poster {
		aspect-ratio: 2 / 3; border-radius: 8px; overflow: hidden; position: relative;
		background: linear-gradient(160deg, hsl(var(--h) 45% 32%), hsl(calc(var(--h) + 40) 40% 14%));
		box-shadow: 0 6px 18px #0008; display: flex; align-items: flex-end;
	}
	img { width: 100%; height: 100%; object-fit: cover; }
	span {
		padding: 10px; font-weight: 700; font-size: 0.95em; line-height: 1.15;
		text-shadow: 0 1px 4px #000a; overflow-wrap: anywhere;
	}
</style>
