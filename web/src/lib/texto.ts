/** Normaliza para buscar: minúsculas, sin tildes ni diéresis, sin signos. */
export function normalizar(s: string): string {
	return s
		.normalize('NFD')
		.replace(/[̀-ͯ]/g, '')
		.toLowerCase()
		.replace(/[^a-z0-9 ]+/g, ' ')
		.replace(/\s+/g, ' ')
		.trim();
}
