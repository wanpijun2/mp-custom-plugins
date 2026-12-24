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
        let source = readFileSync(remoteEntry, 'utf8')
        // 联邦入口会异步插入 CSS。MP 立即挂载组件时，JS 可能先于 CSS 完成，
        // 更新后首次打开就会短暂出现无样式页面。让 remoteEntry 在导出模块前
        // 等待本次构建生成的 CSS 完成加载，避免裸页面和海报原尺寸闪现。
        source = source.replace("_='/'", "_='./'")
        const cssFiles = [...source.matchAll(/[A-Za-z0-9_-]+\.css/g)].map(match => match[0])
        const uniqueCssFiles = [...new Set(cssFiles)]
        if (uniqueCssFiles.length > 0 && !source.includes('__rankingSubscribeInlineCss')) {
          const cssText = uniqueCssFiles
            .map(file => readFileSync(resolve(outDir, 'assets', file), 'utf8'))
            .join('\n')
          const inlineCss = `const __rankingSubscribeInlineCss=${JSON.stringify(cssText)};if(typeof document!=='undefined'&&!document.querySelector('[data-ranking-subscribe-css]')){const e=document.createElement('style');e.setAttribute('data-ranking-subscribe-css','');e.textContent=__rankingSubscribeInlineCss;document.head.appendChild(e)}`
          source = source.replace('const y={},', `${inlineCss};const y={},`)
        }
        writeFileSync(remoteEntry, source, 'utf8')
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
    cssCodeSplit: false,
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
