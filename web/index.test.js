import assert from 'node:assert/strict'
import { register } from 'node:module'
import { test } from 'node:test'

// 检查时不装 eavekit-web，给最小的替身。认不认得由框架那边拿真的再查一遍
const stub = 'data:text/javascript,' + encodeURIComponent('export const definePlugin = x => x; export const h = (tag, more, inside) => more && !Array.isArray(more) && typeof more === "object" ? { tag, more, inside } : { tag, more: {}, inside: more }; export const [reactive, watch, onMounted, onUnmounted] = []')
register('data:text/javascript,' + encodeURIComponent(`export const resolve = (name, at, next) => ['eavekit-web', 'vue'].includes(name) ? { url: ${JSON.stringify(stub)}, shortCircuit: true } : next(name, at)`))
const { createDownloads, downloadsPlugin, size } = await import('./index.js'), { LINES, lines } = await import('./lines.js')

test('报名字、版本和菜单', () => {
  assert.deepEqual(downloadsPlugin(), { name: 'downloads', protocol: '0.1', blocks: [] })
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
test('改成留几版会删哪些：对外的不删，单独定过的项目不跟总的', () => {
  const c = (project, current, ...ids) => ({ project, name: 'release', current, versions: ids.map(id => ({ id, version: `v${id}`, ready: true })) })
  const d = createDownloads({ api: {} })
  d.s.box = { keep: { '': 0, b: 2 }, channels: [c('a', 1, 4, 3, 2, 1), c('b', 8, 8, 7)] }
  const gone = (...x) => d.extra(...x).map(({ v }) => v.id)
  assert.deepEqual([gone('', 0), gone('', 2), gone('', 3), gone('a', 2), gone('b', null), d.kept('a'), d.kept('b')], [[], [3, 2], [2], [3, 2], [], { versions: 0, own: false }, { versions: 2, own: true }])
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

// 线路那一栏不用真的 Vue 也画得出来：h 换成一棵普通的树，从里面找按钮和表单
const desk = () => {
  const kinds = { release: { base: 'https://github.com/', sample: '', sha256: '' } }, one = id => ({ id, name: id, open: true, urls: { release: `https://${id}/{url}` } })
  const there = { version: 1, checks: {}, sources: [{ id: 'github', name: 'GitHub', open: true, kinds, mirrors: ['a.cn', 'b.cn', 'c.cn'].map(one) }] }
  const copy = () => ({ url: '', lines: JSON.parse(JSON.stringify(there)) })
  const api = {
    get: async () => copy(),
    post: async (path, { version, sources }) => {
      if (version !== there.version) throw new Error('409')
      Object.assign(there, { version: version + 1, sources })
      return copy()
    }
  }
  const d = createDownloads({ api }), s = { ...LINES, testing: {}, said: '', wrong: '' }
  let doing
  const button = (text, go, more = {}) => ({ tag: 'button', more: { ...more, text, onClick: go }, inside: text })
  const k = { s, button, say: text => { s.said = text }, field: () => null, run: what => (doing = Promise.resolve().then(what).catch(e => { s.wrong = e.message })), act: (text, what, more) => button(text, () => k.run(what), more), sure: (id, text, why, yes, what) => button(`真的${why}`, () => k.run(what)) }
  const all = (x = lines(k, d, true)) => [x].flat(9).filter(Boolean).flatMap(y => typeof y === 'object' ? [y, ...all(y.inside || [])] : [])
  return {
    d, s, there, one, elsewhere: change => { change(there.sources[0].mirrors); there.version++ }, ids: () => there.sources[0].mirrors.map(x => x.id),
    press: async (text, by = 'text') => { all().find(x => x.more[by] === text).more.onClick(); await doing },
    submit: async () => { all().find(x => x.tag === 'form').more.onSubmit({ preventDefault() {} }); await doing }
  }
}
test('表单开着时别处改过、页面又取了一次，存和删都不盖掉别人的', async () => {
  const add = x => x.unshift(desk().one('new.cn')), drop = x => x.shift()
  for (const [open, change, go] of [
    ['改 GitHub', add, 'submit'], ['改 GitHub', add, '真的删掉 GitHub 和它的镜像'], ['改 b.cn', drop, 'submit'], ['改 b.cn', drop, '真的删掉 b.cn'], ['给 GitHub 加一个镜像', drop, 'submit']
  ]) {
    const p = desk()
    await p.d.load()
    await p.press(open, 'aria-label')
    p.elsewhere(change)
    await p.d.load()
    const was = JSON.stringify(p.there)
    await (go === 'submit' ? p.submit() : p.press(go))
    assert.equal(p.s.wrong, '409', open + go)
    assert.equal(JSON.stringify(p.there), was)
  }
})
test('没人抢着改，改的和删的就是那一条；没存上会取新的，重新打开就能改', async () => {
  const p = desk()
  await p.d.load()
  await p.press('改 b.cn', 'aria-label')
  p.s.mirror.name = '乙'
  await p.submit()
  assert.deepEqual([p.there.sources[0].mirrors[1].name, p.s.mirror, p.s.said], ['乙', null, '存好了，已经对外'])
  await p.press('改 乙', 'aria-label')
  p.elsewhere(x => x.shift())
  await p.press('真的删掉 乙')
  assert.equal(p.s.wrong, '409')
  await p.press('改 乙', 'aria-label')
  await p.press('真的删掉 乙')
  assert.deepEqual(p.ids(), ['c.cn'])
})
