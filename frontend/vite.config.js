import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import federation from '@originjs/vite-plugin-federation'
import { existsSync, rmSync } from 'node:fs'
import { resolve } from 'node:path'

function cleanArtifacts() {
  let outDir = ''
  return {
    name: 'clean-federation-artifacts',
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir)
    },
    closeBundle() {
      if (!outDir) return
      rmSync(resolve(outDir, 'index.html'), { force: true })
      const sharedVuetify = resolve(outDir, 'assets/__federation_shared_vuetify')
      if (existsSync(sharedVuetify)) {
        rmSync(sharedVuetify, { recursive: true, force: true })
      }
    },
  }
}

export default defineConfig({
  plugins: [
    vue(),
    federation({
      name: 'RankingSubscribe',
      filename: 'remoteEntry.js',
      exposes: {
        './Page': './src/components/Page.vue',
        './AppPage': './src/components/AppPage.vue',
        './Config': './src/components/Config.vue',
      },
      shared: {
        vue: { requiredVersion: false, generate: false },
        vuetify: { requiredVersion: false, generate: false, singleton: true },
        'vuetify/styles': { requiredVersion: false, generate: false, singleton: true },
      },
      format: 'esm',
    }),
    cleanArtifacts(),
  ],
  build: {
    outDir: '../plugins.v3/rankingsubscribe/dist',
    emptyOutDir: true,
    target: 'esnext',
    minify: true,
    cssCodeSplit: true,
  },
  css: {
    postcss: {
      plugins: [
        {
          postcssPlugin: 'vuetify-filter',
          Root(root) {
            root.walkRules(rule => {
              if (rule.selector && (rule.selector.includes('.v-') || rule.selector.includes('.mdi-'))) {
                rule.remove()
              }
            })
          },
        },
      ],
    },
  },
})
