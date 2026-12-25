import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createDownloads, downloadsPlugin, size } from './index.js'

test('报名字、版本和菜单', () => {
  assert.deepEqual(downloadsPlugin(), { name: 'downloads', protocol: '0.1', requires: [], menus: [] })
})
test('大小写成人看的', () => {
  assert.deepEqual([500, 2048, 11276183, 2 ** 31].map(size), ['500 B', '2 KB', '10.8 MB', '2.0 GB'])
})
test('按项目分开，关着的没有链接', async () => {
  const c = (project, name, open = true) => ({ project, name, open, versions: [{ id: 1 }], current: 1 })
  const d = createDownloads({ api: { get: async () => ({ url: 'https://x.cn/dl', channels: [c('a', 'release'), c('b', 'release'), c('a', 'beta', false)] }) } })
  await d.load()
  assert.deepEqual(d.projects().map(([p, cs]) => [p, cs.map(x => x.name)]), [['a', ['release', 'beta']], ['b', ['release']]])
  assert.equal(d.link(d.projects()[0][1][0], 'snapshot/x y.json'), 'https://x.cn/dl/a/release/snapshot/x%20y.json')
  assert.equal(d.link(d.projects()[0][1][1]), '')
})
test('手动换：接着传没传完的，每段都对，最后才换上', async () => {
  const body = new Uint8Array(2.5 * 2 ** 20).map((_, i) => i * 7), got = new Uint8Array(body), asked = []
  got.fill(0, 100)
  const api = {
    post: async (path, data) => {
      asked.push(path)
      if (path.endsWith('/offer')) return { id: 9, version: '1.0', files: [{ name: 'a.apk', sha256: 'x', size: body.length, have: 100 }, { name: 'old.exe', sha256: 'y', size: 5, have: 5 }] }
      if (path.endsWith('/parts')) { const part = Buffer.from(data.data, 'base64'); got.set(part, data.at); return { have: data.at + part.length } }
      return { channels: [] }
    }
  }
  const d = createDownloads({ api }), files = [new File([body], 'a.apk'), new File(['{}'], 'version.signed.json')]
  assert.equal(await d.upload({ id: 3 }, files), '1.0')
  assert.deepEqual(got, body)
  assert.deepEqual(asked, ['/downloads/channels/3/offer', '/downloads/parts', '/downloads/parts', '/downloads/parts', '/downloads/versions/9/use'])
  assert.equal(d.s.sent, null)
})
test('少选了文件，先说清楚，不开始传', async () => {
  const api = { post: async () => ({ id: 1, version: '1', files: [{ name: 'a.apk', size: 5, have: 0 }] }) }, d = createDownloads({ api })
  await assert.rejects(d.upload({ id: 1 }, [new File(['x'], 'a.apk')]), /version.signed.json/)
  await assert.rejects(d.upload({ id: 1 }, [new File(['{}'], 'version.signed.json')]), /a\.apk/)
})
