import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
// Windows-mounted directories do not reliably emit Linux filesystem events.
export default defineConfig({ base: './', plugins: [react()], server: { watch: { usePolling: true, interval: 400 } } });
