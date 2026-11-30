import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
// React supplies the page; Vite starts the server and builds its files.
export default defineConfig({ plugins: [react()] });
