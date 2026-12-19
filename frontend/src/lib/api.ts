import axios from 'axios';

// Relative URL: Vite proxies /api to the FastAPI backend (see vite.config.ts),
// so this works on localhost, LAN, Tailscale and ngrok without mixed content.
export const API_BASE_URL = '/api';
const TOKEN_KEY = 'abhyas_auth_token';

export const api = axios.create({
	baseURL: API_BASE_URL
});

export function getAuthToken(): string | null {
	if (typeof window === 'undefined') return null;
	try {
		return window.localStorage.getItem(TOKEN_KEY);
	} catch {
		return null;
	}
}

export function setAuthToken(token: string | null): void {
	if (typeof window === 'undefined') return;
	try {
		if (token) {
			window.localStorage.setItem(TOKEN_KEY, token);
		} else {
			window.localStorage.removeItem(TOKEN_KEY);
		}
	} catch {
		// ignore storage errors
	}
}

api.interceptors.request.use((config) => {
	const token = getAuthToken();
	if (token) {
		config.headers = config.headers ?? {};
		config.headers.Authorization = `Bearer ${token}`;
	}
	return config;
});

export function resolveApiUrl(path: string | null | undefined): string | null {
	if (!path) return null;
	const full = /^https?:\/\//i.test(path)
		? path
		: `${API_BASE_URL}${path.startsWith('/') ? '' : '/'}${path}`;
	const token = getAuthToken();
	if (!token) return full;
	try {
		const url = new URL(full);
		if (!url.searchParams.has('token')) {
			url.searchParams.set('token', token);
		}
		return url.toString();
	} catch {
		const sep = full.includes('?') ? '&' : '?';
		return `${full}${sep}token=${encodeURIComponent(token)}`;
	}
}
