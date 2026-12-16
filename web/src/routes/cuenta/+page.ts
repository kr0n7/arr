import { api } from '#lib/api/index.ts';
export const load = async () => ({ tokens: (await api.tokens()).items });
