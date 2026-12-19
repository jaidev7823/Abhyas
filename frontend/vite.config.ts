import tailwindcss from '@tailwindcss/vite';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [tailwindcss(), sveltekit()],
	server: {
		// ngrok hands out a new subdomain each time, so allow the whole domain
		allowedHosts: ['.ngrok-free.dev', '.ngrok-free.app', '.ngrok.io'],
		// Same-origin API calls: /api/health -> http://127.0.0.1:8000/health
		proxy: {
			'/api': {
				target: 'http://127.0.0.1:8000',
				changeOrigin: true,
				rewrite: (path) => path.replace(/^\/api/, '')
			}
		}
	}
});
