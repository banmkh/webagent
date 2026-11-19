// Manifest and build-output checks. The dist checks run against an existing `npm run build`
// output (CI runs build before test via `npm run check`); they are skipped when dist is absent.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const ROOT = resolve(__dirname, '../..')
const manifest = JSON.parse(readFileSync(join(ROOT, 'public/manifest.json'), 'utf8'))

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? files(join(dir, f)) : [join(dir, f)]))
}

describe('manifest', () => {
  it('manifest CSP forbids remote img', () => {
    const csp: string = manifest.content_security_policy.extension_pages
    expect(csp).toContain("script-src 'self'")
    expect(csp).toContain("img-src 'self' data:")
    expect(csp).toContain("frame-src 'none'")
    expect(csp).not.toMatch(/https?:|\*/)
  })

  it('manifest has no content_scripts or externally_connectable', () => {
    expect(manifest.content_scripts).toBeUndefined()
    expect(manifest.externally_connectable).toBeUndefined()
    expect(manifest.host_permissions).toBeUndefined()
    expect(manifest.web_accessible_resources).toBeUndefined()
    expect(manifest.permissions.sort()).toEqual(['scripting', 'sidePanel', 'storage', 'tabs'])
    expect(manifest.minimum_chrome_version).toBe('116')
    expect(manifest.manifest_version).toBe(3)
  })

  it('shared widget modules import only within the include set', () => {
    const tsconfig = JSON.parse(readFileSync(join(ROOT, 'tsconfig.json'), 'utf8'))
    const shared = (tsconfig.include as string[]).filter((p) => p.startsWith('../widget/'))
    for (const rel of shared) {
      const src = readFileSync(join(ROOT, rel), 'utf8')
      for (const m of src.matchAll(/from '(\.[^']+)'/g)) {
        const target = `../widget/src/${m[1].replace('./', '')}.ts`
        expect([rel, shared.includes(target)]).toEqual([rel, true])
      }
    }
    for (const f of files(join(ROOT, 'src')).filter((f) => f.endsWith('.ts') && !f.includes('__tests__'))) {
      for (const m of readFileSync(f, 'utf8').matchAll(/from '(\.\.\/\.\.\/widget\/src\/[^']+)'/g)) {
        expect(shared).toContain(`../widget/src/${m[1].split('/').pop()}.ts`)
      }
    }
  })
})

const DIST = join(ROOT, 'dist')
describe.skipIf(!existsSync(join(DIST, 'manifest.json')))('production dist', () => {
  it('production dist has no autostart hook (grep dist)', () => {
    for (const f of files(DIST)) expect([f, readFileSync(f, 'utf8').includes('autostart')]).toEqual([f, false])
  })

  it('dist manifest has no static host permissions', () => {
    expect(JSON.parse(readFileSync(join(DIST, 'manifest.json'), 'utf8')).host_permissions).toBeUndefined()
  })

  it('content.js is a classic script (no ESM import/export)', () => {
    const src = readFileSync(join(DIST, 'content.js'), 'utf8')
    expect(src).not.toMatch(/^\s*(import|export)\s/m)
  })
})
