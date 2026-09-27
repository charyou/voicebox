import path from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { changelogPlugin } from './plugins/changelog';

const voiceboxApiUrl = process.env.VOICEBOX_API_URL || 'http://127.0.0.1:17493';
const studioMode = process.env.VOICEBOX_STUDIO_MODE === '1';

const proxy: Record<string, object> = {
  '/api': {
    target: voiceboxApiUrl,
    changeOrigin: true,
    rewrite: (requestPath: string) => requestPath.replace(/^\/api/, ''),
  },
};

if (process.env.VOICEBOX_STUDIO_CONTROL_URL) {
  proxy['/studio-control'] = {
    target: process.env.VOICEBOX_STUDIO_CONTROL_URL,
    changeOrigin: true,
    headers: {
      'X-Voicebox-Studio-Token': process.env.VOICEBOX_STUDIO_CONTROL_TOKEN || '',
    },
    rewrite: (requestPath: string) => requestPath.replace(/^\/studio-control/, ''),
  };
}

export default defineConfig({
  plugins: [
    tailwindcss(),
    react(),
    studioMode && {
      name: 'voicebox-studio-root-redirect',
      configureServer(server) {
        server.middlewares.use((request, response, next) => {
          if (request.url === '/' || request.url?.startsWith('/?')) {
            response.statusCode = 302;
            response.setHeader('Location', '/studio.html');
            response.end();
            return;
          }
          next();
        });
      },
    },
    changelogPlugin(path.resolve(__dirname, '..')),
  ],
  define: {
    __VOICEBOX_API_URL__: JSON.stringify(voiceboxApiUrl),
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    proxy,
  },
  build: {
    rollupOptions: {
      input: {
        app: path.resolve(__dirname, 'index.html'),
        studio: path.resolve(__dirname, 'studio.html'),
      },
    },
  },
});
