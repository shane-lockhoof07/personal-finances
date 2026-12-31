// Plugins
import Components from 'unplugin-vue-components/vite'
import Vue from '@vitejs/plugin-vue'
import Vuetify, { transformAssetUrls } from 'vite-plugin-vuetify'
import VueRouter from 'unplugin-vue-router/vite'

// Utilities
import { defineConfig } from 'vite'
import { fileURLToPath, URL } from 'node:url'

// https://vitejs.dev/config/
export default defineConfig({
  // Served behind the ingress at /finances, so built asset URLs must carry
  // that prefix -- otherwise they resolve to /assets/... at the host root and
  // collide with the other apps sharing this hostname.
  base: '/finances/',
  plugins: [
    VueRouter(),
    Vue({
      template: { transformAssetUrls }
    }),
    // https://github.com/vuetifyjs/vuetify-loader/tree/master/packages/vite-plugin#readme
    Vuetify({
      autoImport: true,
      styles: {
        configFile: 'src/styles/settings.scss',
      },
    }),
    Components(),
  ],
  define: { 'process.env': {} },
  build: {
    // Each page is its own chunk of code, but all the styles load at once, with
    // App.vue's last, as before the split. Its phone rules must come after
    // Vuetify's: a component's styles arriving later, with the first page that
    // uses it, would override them.
    cssCodeSplit: false,
    rollupOptions: {
      output: {
        manualChunks: (id) => {
          const isStyle = /\.(css|sass|scss)$|[?&]type=style/.test(id)
          return isStyle && !/\/src\/App\.vue/.test(id) ? 'styles' : undefined
        },
      },
    },
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    },
    extensions: [
      '.js',
      '.json',
      '.jsx',
      '.mjs',
      '.ts',
      '.tsx',
      '.vue',
    ],
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    // The API in development: `uvicorn main:app --port 8000` in api/.
    proxy: {
      "/finances/_api": {
        target: process.env.API_URL || "http://127.0.0.1:8000",
        rewrite: (path) => path.replace(/^\/finances\/_api/, ""),
        changeOrigin: true,
      },
    },
  },
  css: {
    preprocessorOptions: {
      sass: {
        api: 'modern-compiler',
      },
    },
  },
})
