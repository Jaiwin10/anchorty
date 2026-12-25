import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

/** Where links to a shared agent seem to lead. The page catches them and shows the screen instead. */
const SITE = 'https://your-site.example'

// The real screens with made-up content, as plain files that work at any address and without a server:
//   npx vite build -c scripts/preview/vite.config.ts     then look at dist-preview/
export default defineConfig({
  root: 'scripts/preview',
  base: './',
  publicDir: '../../public',
  // the same names every time, so that a new version replaces the files of the last one
  build: { outDir: '../../dist-preview', emptyOutDir: true, target: 'es2022', rollupOptions: { output: { entryFileNames: 'assets/[name].js', chunkFileNames: 'assets/[name].js', assetFileNames: 'assets/[name][extname]' } } },
  plugins: [
    react(),
    {
      name: 'no-server',
      enforce: 'pre',
      transform(code, id) {
        if (!/\/src\/.*\.tsx?$/.test(id)) return
        if (id.endsWith('/ui/framed.ts')) return 'export const framed = false' // it may well be shown in a frame, but isn't on someone's website
        return code
          .replace(/(['"` (])\/art\//g, '$1./art/')
          .replace(/\blocation\.origin\b/g, JSON.stringify(SITE))
          .replace('location.assign(next)', "dispatchEvent(new CustomEvent('preview-go', { detail: next }))")
          .replace("new URLSearchParams(location.search).has('fps')", "sessionStorage.getItem('preview-speed') === '1'")
      },
    },
  ],
})
