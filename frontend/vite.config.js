import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import federation from '@originjs/vite-plugin-federation'
import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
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
      // MoviePilot 加载 remoteEntry 时，联邦插件生成的 CSS 根路径会指向 /assets。
      // remoteEntry 位于插件自己的 dist/assets 目录，改为相对路径才能在 MP 中稳定加载。
      const remoteEntry = resolve(outDir, 'assets/remoteEntry.js')
      if (existsSync(remoteEntry)) {
        const source = readFileSync(remoteEntry, 'utf8')
        writeFileSync(remoteEntry, source.replace("_='/'", "_='./'"), 'utf8')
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
