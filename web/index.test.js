import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readdirSync } from 'node:fs'
import { register } from 'node:module'
import { test } from 'node:test'

// 检查时不装 eavekit-web，给最小的替身。认不认得由框架那边拿真的再查一遍
const stub = 'data:text/javascript,' + encodeURIComponent('export const definePlugin = x => x; export const h = (tag, more, inside) => more && !Array.isArray(more) && typeof more === "object" ? { tag, more, inside } : { tag, more: {}, inside: more }; export const [reactive, watch, onMounted, onUnmounted, ref, onErrorCaptured] = [x => x, () => {}, f => globalThis.mounted = f, () => {}, value => ({ value }), f => globalThis.caught = f]')
// 取文字的那份用 vendor 里真的
const vendor = new URL('../vendor/', import.meta.url), file = readdirSync(vendor).filter(x => x.startsWith('eavekit-web-')).sort().at(-1)
const i18n = 'data:text/javascript,' + encodeURIComponent(execFileSync('tar', ['-xzOf', file, 'package/i18n.js'], { cwd: vendor, encoding: 'utf8' }))
const fake = JSON.stringify({ 'eavekit-web': stub, vue: stub, 'eavekit-web/i18n.js': i18n })
register('data:text/javascript,' + encodeURIComponent(`const fake = ${fake}; export const resolve = (name, at, next) => fake[name] ? { url: fake[name], shortCircuit: true } : next(name, at)`))
const { createDownloads, downloadsPlugin, size } = await import('./index.js'), { LINES, lines } = await import('./lines.js')

test('报名字、版本和菜单', () => {
  assert.deepEqual(downloadsPlugin(), { name: 'downloads', protocol: '0.1', blocks: [] })
})
// 整页也一样：把画出来的树摊平，按字找按钮
const whole = async (parts, can = () => true) => {
  globalThis.document = { styleSheets: [], querySelector: () => ({}), addEventListener() {} }
  globalThis.setInterval = () => 0
  const v = (id, version) => ({ id, version, at: 1, by: 'push', ready: true, size: 9, files: [] }), c = (id, project, name) => ({ id, project, name, open: true, current: id, versions: [v(id, `${id}.0`)], prints: [], follow: 'none', problem: '', refused: 0 })
  const box = { url: '', used: 1, left: 9, keep: { '': 0 }, tokens: [], channels: [c(1, 'dawn', 'release'), c(2, 'dawn', 'beta'), c(3, 'ink', 'release')] }
  const { default: make } = await import('./page.js')
  const draw = make({ api: { get: async () => box, post: async () => box }, can }, parts).blocks[0].component.setup({}, {})
  globalThis.mounted()
  await new Promise(r => setTimeout(r, 5))
  const all = (x = [draw()]) => [x].flat(9).filter(Boolean).flatMap(y => typeof y === 'object' ? [y, ...all(y.inside ?? [])] : [])
  const text = x => [x].flat(9).filter(y => y || y === 0).map(y => typeof y === 'object' ? text(y.inside ?? []) : y).join('')
  const buttons = () => all().filter(x => x.tag === 'button')
  return { all, text: () => text(draw()), buttons: () => buttons().map(text), press: t => buttons().find(x => text(x).startsWith(t)).more.onClick() }
}
test('软件列表、一个软件一页，没有别的插件时不多出一栏', async () => {
  const p = await whole()
  assert.match(p.text(), /dawnrelease 1\.0；beta 2\.0/)
  p.press('dawn')
  assert.deepEqual([p.buttons().includes('版本'), p.text().includes('ink'), p.buttons().includes('全部软件')], [false, false, true])
  p.press('添加渠道')
  assert.ok(!p.all().some(x => x.more?.placeholder === 'dawn-tick'))
  p.press('全部软件')
  p.press('添加软件')
  assert.ok(p.all().some(x => x.more?.placeholder === 'dawn-tick'))
  const guest = await whole(undefined, () => false)
  assert.ok(!guest.buttons().some(x => ['推送凭据', '添加软件', '保留全部'].includes(x)))
})
test('别的插件放进来的一栏：名字合起来，没权限的不放，坏了的不连累这一页', async t => {
  t.mock.method(console, 'error', () => {})
  const boom = () => { throw new Error('坏了') }, component = { name: 'X' }
  const p = await whole(() => [
    { plugin: 'collect', value: { title: '收集', component, apps: () => ['syncoj', 'ink'], badge: a => a === 'ink' ? 2 : 0 } },
    { plugin: 'hidden', value: { title: '看不到', component, can: () => false, apps: () => ['secret'] } },
    { plugin: 'bad', value: { title: '坏的', component, apps: boom, badge: boom } }
  ])
  assert.deepEqual(['dawn', 'ink', 'syncoj', 'secret', '看不到'].map(x => p.text().split(x).length - 1), [1, 1, 1, 0, 0])
  p.press('ink')
  assert.deepEqual(['版本', '收集 2', '坏的'].map(x => p.buttons().includes(x)), [true, true, true])
  p.press('收集')
  const part = p.all().find(x => x.more.of)
  assert.deepEqual([part.more.of, part.more.app, p.text().includes('release')], [component, 'ink', false])
  const draw = part.tag.setup({ of: component, app: 'ink' })
  assert.equal(draw().tag, component)
  assert.equal(globalThis.caught(new Error('画不出来')), false)
  assert.equal(draw().tag, 'p')
  p.press('全部软件')
  p.press('syncoj')
  assert.match(p.text(), /暂无渠道/)
  for (const [bad, title] of [[{ badge: () => Symbol('x') }, '乙'], [{ badge: () => Object.create(null) }, '乙'], [{ badge: () => 0 }, '乙'], [{ badge: async () => 1, apps: async () => ['x'] }, '乙'], [{ apps: () => [Symbol('x'), null, 3] }, '乙'], [null], [{ title: Symbol('x') }], [{ component: undefined }]]) {
    const q = await whole(() => [{ plugin: 'bad', value: bad && { title: '乙', component, ...bad } }])
    assert.ok(q.text().endsWith('ink' + 'release 3.0'), q.text())
    q.press('ink')
    assert.deepEqual(q.buttons().slice(1, title ? 3 : 2), title ? ['版本', title] : ['添加渠道'])
  }
  for (const [label, name] of [[() => 'Submissions', 'Submissions'], [() => '', '收集'], [boom, '收集'], [() => Symbol('x'), '收集'], [() => ({}), '收集'], ['Submissions', '收集']]) { // 名称跟着界面语言，给不出来的用原来的
    const q = await whole(() => [{ plugin: 'collect', value: { title: '收集', label, component, badge: () => 2 } }])
    assert.ok(q.text().includes(`${name} 2`), q.text())
    q.press('ink')
    assert.ok(q.buttons().includes(`${name} 2`), q.buttons().join())
  }
  const lone = await whole(boom)
  assert.match(lone.text(), /dawn/)
})
test('大小写成人看的', () => {
  assert.deepEqual([500, 2048, 11276183, 2 ** 31].map(size), ['500 B', '2 KB', '10.8 MB', '2 GB'])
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
    ['编辑 GitHub', add, 'submit'], ['编辑 GitHub', add, '真的将删除 GitHub 及其镜像，无法恢复'], ['编辑 b.cn', drop, 'submit'], ['编辑 b.cn', drop, '真的将删除 b.cn，无法恢复'], ['为 GitHub 添加镜像', drop, 'submit']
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
  await p.press('编辑 b.cn', 'aria-label')
  p.s.mirror.name = '乙'
  await p.submit()
  assert.deepEqual([p.there.sources[0].mirrors[1].name, p.s.mirror, p.s.said], ['乙', null, '已保存并生效'])
  await p.press('编辑 乙', 'aria-label')
  p.elsewhere(x => x.shift())
  await p.press('真的将删除 乙，无法恢复')
  assert.equal(p.s.wrong, '409')
  await p.press('编辑 乙', 'aria-label')
  await p.press('真的将删除 乙，无法恢复')
  assert.deepEqual(p.ids(), ['c.cn'])
})
