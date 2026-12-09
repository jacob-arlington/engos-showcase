import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  root: 'test-fixtures/integration-browser', plugins: [react()], publicDir: '../../public',
  build: { outDir: '../../test-results/integration-browser-app', emptyOutDir: true, cssMinify: false },
});
