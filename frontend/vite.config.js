import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import federation from '@originjs/vite-plugin-federation'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

function packageFederationAssets() {
  let outDir = ''
  return {
    name: 'package-federation-assets',
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir)
    },
    closeBundle() {
      if (!outDir) return
      rmSync(resolve(outDir, 'index.html'), { force: true })
      const assetsDir = resolve(outDir, 'assets')
      const sharedVuetify = resolve(assetsDir, '__federation_shared_vuetify')
      if (existsSync(sharedVuetify)) {
        rmSync(sharedVuetify, { recursive: true, force: true })
      }

      const remoteEntry = resolve(assetsDir, 'remoteEntry.js')
      if (!existsSync(remoteEntry)) return

      let source = readFileSync(remoteEntry, 'utf8')
      source = source.replace("_='/'", "_='./'")

      // 将本次构建的精简样式内联，并在更新后主动覆盖已有 <style> 标签，避免旧 CSS 锁死
      const cssFiles = [...new Set([...source.matchAll(/[A-Za-z0-9_-]+\.css/g)].map(m => m[0]))]
      if (cssFiles.length > 0 && !source.includes('__rankingSubscribeInlineCss')) {
        const cssText = cssFiles
          .filter(f => existsSync(resolve(assetsDir, f)))
          .map(f => readFileSync(resolve(assetsDir, f), 'utf8'))
          .join('\n')
        const inlineCss =
          `const __rankingSubscribeInlineCss=${JSON.stringify(cssText)};` +
          `if(typeof document!=='undefined'){` +
          `let e=document.querySelector('style[data-ranking-subscribe-css]');` +
          `if(!e){e=document.createElement('style');e.setAttribute('data-ranking-subscribe-css','');document.head.appendChild(e);}` +
          `e.textContent=__rankingSubscribeInlineCss;` +
          `}`
        source = source.replace('const y={},', `${inlineCss};const y={},`)
      }
      writeFileSync(remoteEntry, source, 'utf8')

      // 按内容哈希归档到 dist/assets/r<hash>/，让 MP V3 federationLoader 每次发版都能识别新 URL 立即热更新
      const entries = readdirSync(assetsDir)
        .filter(name => !name.startsWith('r') || name.includes('.'))
        .sort()
      const hash = createHash('sha256')
      for (const name of entries) {
        const full = resolve(assetsDir, name)
        hash.update(name)
        hash.update(readFileSync(full))
      }
      const revision = hash.digest('hex').slice(0, 12)
      const revName = `r${revision}`
      const revDir = resolve(assetsDir, revName)
      mkdirSync(revDir, { recursive: true })

      for (const name of entries) {
        renameSync(resolve(assetsDir, name), resolve(revDir, name))
      }

      // 根目录保留兼容跳转入口
      writeFileSync(
        resolve(assetsDir, 'remoteEntry.js'),
        `export { get, init, dynamicLoadingCss } from './${revName}/remoteEntry.js';\n`,
        'utf8',
      )

      const manifest = {
        schema_version: 1,
        revision,
        path: `dist/assets/${revName}`,
      }
      writeFileSync(resolve(outDir, 'federation.json'), `${JSON.stringify(manifest, null, 2)}\n`, 'utf8')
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
    packageFederationAssets(),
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
          postcssPlugin: 'plugin-scoped-css-only',
          Root(root) {
            // 剔除所有非本插件命名空间（.rs- / .rsc-）的 Vuetify 全局工具类，防止 240KB 样式污染宿主
            root.walkRules(rule => {
              if (rule.parent && rule.parent.type === 'atrule' && rule.parent.name === 'keyframes') {
                return
              }
              const sel = rule.selector || ''
              if (!sel.includes('.rs-') && !sel.includes('.rsc-')) {
                rule.remove()
              }
            })
            root.walkAtRules('keyframes', atRule => {
              if (!atRule.params.startsWith('rs-')) {
                atRule.remove()
              }
            })
          },
        },
      ],
    },
  },
})
