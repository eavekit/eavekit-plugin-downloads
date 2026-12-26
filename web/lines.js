// 线路那一栏：每个来源的原地址和镜像。改一处存一次，存完马上对外
import { h } from 'vue'
import { size } from './index.js'
import { ago } from './parts.js'

export const LINES = { source: null, mirror: null, testing: {}, left: 0 }
const move = (list, i, by) => { const [one] = list.splice(i, 1); list.splice(i + by, 0, one) }
const host = url => /^https:\/\/([^/]+)/.exec(url)?.[1] || ''
const whole = url => url && !/\{(url|path)\}$/.test(url) ? `${url.replace(/\/*$/, '/')}{url}` : url

const said = (got, kind) => got === 'on' ? h('small', '在测') : !got ? h('small', '还没测过')
  : got.wrong ? h('small', { class: 'bad' }, `${got.wrong}，${ago(got.at)}测的`)
  : h('small', [h('span', { class: 'good' }, `${size(got.speed)}/s`), `，${got.ms} 毫秒回话${kind?.sha256 ? '' : '，内容会变，没核对'}，${ago(got.at)}测的`])

export const lines = (k, d, can) => {
  const { s } = d, L = k.s, box = s.box.lines, all = box.sources, key = (o, m, kind) => `${o.id}/${m?.id || ''}/${kind}`
  // 表单开着的时候页面会再取，所以存表单要交打开时的那一版。没存上就取一次新的，重新打开看到的才对
  const save = async (change, text, version = box.version) => {
    const next = d.lines()
    try {
      if (version === s.box.lines.version) change(next)
      await d.saveLines(next, version)
    } catch (e) { await d.load().catch(() => {}); throw e }
    L.source = L.mirror = null
    k.say(text)
  }
  const test = async (o, m, kind) => {
    const id = key(o, m, kind)
    L.testing[id] = 'on'
    try { box.checks[id] = await d.test(o.kinds[kind], m?.urls[kind], id) } finally { delete L.testing[id] }
  }
  const jobs = (o, m) => Object.keys(o.kinds).filter(kind => o.kinds[kind].sample && (!m || m.urls[kind])).map(kind => () => test(o, m, kind))
  const run = async todo => { L.left = todo.length; await Promise.all([1, 2, 3, 4].map(async () => { for (let one; one = todo.shift();) { try { await one() } finally { L.left-- } } })) }
  const name = kind => ({ release: '发布包', raw: '原始文件', package: '包', index: '索引', file: '文件', wheel: '安装包' })[kind] || kind

  const results = (o, m) => h('div', { class: 'tried' }, Object.keys(o.kinds).filter(kind => !m || m.urls[kind]).map(kind => h('div', { key: kind }, [
    h('span', name(kind)), h('code', m ? m.urls[kind] : o.kinds[kind].base), o.kinds[kind].sample ? said(L.testing[key(o, m, kind)] || box.checks[key(o, m, kind)], o.kinds[kind]) : h('small', '没有试用文件，测不了')])))

  const steps = (list, i, put) => [
    k.button('上移', () => k.run(() => save(next => move(put(next), i, -1), '换好先后了')), { disabled: !i, 'aria-label': `${list[i].name} 上移` }),
    k.button('下移', () => k.run(() => save(next => move(put(next), i, 1), '换好先后了')), { disabled: i === list.length - 1, 'aria-label': `${list[i].name} 下移` })]
  const flip = (one, find) => k.act(one.open ? '停用' : '启用', () => save(next => { find(next).open = !one.open }, one.open ? `停用了 ${one.name}` : `启用了 ${one.name}`))

  const mirrorForm = (o, m) => {
    const f = L.mirror, at = list => list.findIndex(x => x.id === f.id), kinds = Object.keys(o.kinds)
    const put = () => ({ id: f.id || host(Object.values(f.urls).find(Boolean) || ''), name: f.name.trim() || host(Object.values(f.urls).find(Boolean) || ''), open: f.open, urls: Object.fromEntries(kinds.map(kind => [kind, whole((f.urls[kind] || '').trim())]).filter(([, url]) => url)) })
    return h('form', { class: 'box', onSubmit: e => { e.preventDefault(); k.run(() => save(next => { const { mirrors } = next.find(x => x.id === o.id); if (m) mirrors[at(mirrors)] = put(); else mirrors.push(put()) }, '存好了，已经对外', f.version)) } }, [
      h('h3', m ? `改 ${m.name}` : `给 ${o.name} 加一个镜像`),
      k.field('名字，空着就用域名', { value: f.name, maxlength: 40, onInput: e => { f.name = e.target.value } }),
      kinds.map(kind => h('div', { key: kind }, [
        k.field(`${name(kind)}的地址${kinds.length > 1 ? '，不支持就空着' : ''}`, { value: f.urls[kind] || '', placeholder: 'https://镜像的域名/{url}', onInput: e => { f.urls[kind] = e.target.value; delete f.got[kind] } }),
        f.got[kind] && h('p', said(f.got[kind], o.kinds[kind]))])),
      h('p', h('small', '{url} 换成整个原地址，{path} 换成原地址后半段')),
      h('div', { class: 'acts' }, [
        k.act('先测一下', async () => { for (const [kind, url] of Object.entries(put().urls)) if (o.kinds[kind].sample) { f.got[kind] = 'on'; try { f.got[kind] = await d.test(o.kinds[kind], url) } catch (e) { delete f.got[kind]; throw e } } }),
        h('button', { class: 'main', disabled: k.s.busy }, '存'), k.button('取消', () => { L.mirror = null }),
        m && k.sure(`mirror ${o.id} ${f.id}`, '删掉', `删掉 ${m.name}`, '删掉', () => save(next => { const { mirrors } = next.find(x => x.id === o.id); mirrors.splice(at(mirrors), 1) }, '删掉了', f.version))])
    ])
  }

  const sourceForm = (o, i) => {
    const f = L.source, set = (one, what) => ({ value: one[what], onInput: e => { one[what] = e.target.value; one.sha256 = ''; delete one.got } })
    const put = () => ({ id: f.id, name: f.name.trim(), open: f.open, mirrors: f.mirrors, kinds: Object.fromEntries(f.kinds.map(({ kind, base, sample, sha256 }) => [kind, { base: base.trim(), sample: sample.trim(), sha256 }])) })
    return h('form', { class: 'box', onSubmit: e => { e.preventDefault(); k.run(() => save(next => { const i = next.findIndex(x => x.id === f.old); if (i < 0) next.push(put()); else next[i] = put() }, '存好了，已经对外', f.version)) } }, [
      h('h3', o ? `改 ${o.name}` : '加一个来源'),
      o && h('div', { class: 'acts' }, [...steps(all, i, next => next), flip(o, next => next.find(x => x.id === o.id))]),
      h('div', { class: 'two' }, [k.field('名字', { value: f.name, required: true, maxlength: 40, onInput: e => { f.name = e.target.value } }), !f.old && k.field('代号，软件认它，定了不能改', { value: f.id, required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'pypi', onInput: e => { f.id = e.target.value } })]),
      f.old !== 'site' && f.kinds.map((one, i) => h('fieldset', { key: i }, [
        k.field('类型的代号', { value: one.kind, required: true, disabled: one.old, pattern: '[a-z][a-z0-9\\-]*', placeholder: 'file', onInput: e => { one.kind = e.target.value } }),
        k.field('原地址，用 / 结尾', { ...set(one, 'base'), required: true, placeholder: 'https://pypi.org/simple/' }),
        k.field('试用文件，内容不会变的，256 KB 以上最准', set(one, 'sample')),
        one.got && h('p', said(one.got, one)),
        h('div', { class: 'acts' }, [k.act('测直连，记下内容', async () => { one.got = await d.test({ base: one.base.trim(), sample: one.sample.trim(), sha256: '' }); if (!one.got.wrong) one.sha256 = one.got.sha256 }, { disabled: !one.sample }), f.kinds.length > 1 && !one.old && k.button('去掉这种', () => { f.kinds.splice(i, 1) })])])),
      h('div', { class: 'acts' }, [
        f.old !== 'site' && f.kinds.length < 6 && k.button('再加一种类型', () => { f.kinds.push({ kind: '', base: '', sample: '', sha256: '' }) }),
        h('button', { class: 'main', disabled: k.s.busy }, '存'), k.button('取消', () => { L.source = null }),
        f.old && f.old !== 'site' && k.sure(`source ${f.old}`, '删掉', `删掉 ${f.name} 和它的镜像`, '删掉', () => save(next => { next.splice(next.findIndex(x => x.id === f.old), 1) }, '删掉了', f.version))])
    ])
  }

  return [
    h('p', ['清单第 ', String(box.version), ' 版', s.box.url && ['，', h('a', { href: `${s.box.url}/lines.json`, target: '_blank', rel: 'noreferrer' }, '看对外的那份')]]),
    can && h('div', { class: 'acts' }, [
      k.act(L.left ? `在测，还剩 ${L.left} 条` : '从服务器测一遍', () => run(all.filter(o => o.open).flatMap(o => [null, ...o.mirrors.filter(m => m.open)].flatMap(m => jobs(o, m))))),
      h('a', { class: 'button', href: s.here, target: '_blank', rel: 'noreferrer' }, '从我这台设备测'),
      k.button('加一个来源', () => { L.mirror = null; L.source = { version: box.version, old: '', id: '', name: '', open: true, mirrors: [], kinds: [{ kind: 'file', base: '', sample: '', sha256: '' }] } })]),
    h('p', h('small', '下面的快慢是从服务器测的，和你这边、用软件的人那边都不一样。软件会自己再测一次，挑最快的。')),
    L.source && !L.source.old && sourceForm(),
    all.map((o, i) => h('section', { key: o.id, class: o.open ? '' : 'off' }, [
      h('h3', [h('span', [o.name, !o.open && '，停用了']), can && h('div', { class: 'acts' }, [
        k.button('改', () => { L.mirror = null; L.source = { ...JSON.parse(JSON.stringify(o)), version: box.version, old: o.id, kinds: Object.entries(o.kinds).map(([kind, x]) => ({ ...x, kind, old: true })) } }, { 'aria-label': `改 ${o.name}` })])]),
      L.source?.old === o.id && sourceForm(o, i),
      o.id === 'site' ? h('p', h('small', '自己的网站，只放自己的软件，没有镜像')) : h('ul', [
        h('li', { key: '' }, [h('div', { class: 'what' }, [h('b', '直连'), results(o)]), can && h('div', { class: 'acts' }, [k.act('测', () => run(jobs(o)), { 'aria-label': `测 ${o.name} 直连` })])]),
        o.mirrors.map((m, j) => h('li', { key: m.id, class: m.open ? '' : 'off' }, [
          h('div', { class: 'what' }, [h('b', m.name), !m.open && h('span', { class: 'version' }, '停用了'), results(o, m)]),
          can && h('div', { class: 'acts' }, [k.act('测', () => run(jobs(o, m)), { 'aria-label': `测 ${o.name} 的 ${m.name}` }), ...steps(o.mirrors, j, next => next.find(x => x.id === o.id).mirrors), flip(m, next => next.find(x => x.id === o.id).mirrors.find(x => x.id === m.id)),
            k.button('改', () => { L.source = null; L.mirror = { ...JSON.parse(JSON.stringify(m)), version: box.version, of: o.id, got: {} } }, { 'aria-label': `改 ${m.name}` })]),
          L.mirror?.of === o.id && L.mirror.id === m.id && mirrorForm(o, m)]))]),
      can && o.id !== 'site' && (L.mirror?.of === o.id && !L.mirror.id ? mirrorForm(o) : h('div', { class: 'acts' }, [k.button('加一个镜像', () => { L.source = null; L.mirror = { version: box.version, of: o.id, id: '', name: '', open: true, urls: {}, got: {} } }, { 'aria-label': `给 ${o.name} 加一个镜像` })]))
    ]))
  ]
}
