// 线路那一栏：每个来源的原地址和镜像。改一处存一次，存完马上对外
import { h } from 'vue'
import { size } from './index.js'
import { ago, hint, t } from './parts.js'

export const LINES = { source: null, mirror: null, testing: {}, left: 0 }
const move = (list, i, by) => { const [one] = list.splice(i, 1); list.splice(i + by, 0, one) }
const host = url => /^https:\/\/([^/]+)/.exec(url)?.[1] || ''
const whole = url => url && !/\{(url|path)\}$/.test(url) ? `${url.replace(/\/*$/, '/')}{url}` : url

const said = (got, kind) => got === 'on' ? h('small', t('testing')) : !got ? h('small', t('untested'))
  : got.wrong ? h('small', { class: 'bad' }, t('line.bad', { why: got.wrong, when: ago(got.at) }))
  : h('small', [h('span', { class: 'good' }, `${size(got.speed)}/s`), t('line.good', { ms: got.ms, fixed: kind?.sha256 ? 'yes' : 'no', when: ago(got.at) })])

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
  const name = kind => ['release', 'raw', 'package', 'index', 'file', 'wheel'].includes(kind) ? t(`kind.${kind}`) : kind

  const results = (o, m) => h('div', { class: 'tried' }, Object.keys(o.kinds).filter(kind => !m || m.urls[kind]).map(kind => h('div', { key: kind }, [
    h('span', name(kind)), h('code', m ? m.urls[kind] : o.kinds[kind].base), o.kinds[kind].sample ? said(L.testing[key(o, m, kind)] || box.checks[key(o, m, kind)], o.kinds[kind]) : h('small', t('line.nosample'))])))

  const steps = (list, i, put) => [
    k.button(t('up'), () => k.run(() => save(next => move(put(next), i, -1), t('moved'))), { disabled: !i, 'aria-label': t('up.of', { name: list[i].name }) }),
    k.button(t('down'), () => k.run(() => save(next => move(put(next), i, 1), t('moved'))), { disabled: i === list.length - 1, 'aria-label': t('down.of', { name: list[i].name }) })]
  const flip = (one, find) => k.act(one.open ? t('off') : t('on'), () => save(next => { find(next).open = !one.open }, one.open ? t('off.done', { name: one.name }) : t('on.done', { name: one.name })))

  const mirrorForm = (o, m) => {
    const f = L.mirror, at = list => list.findIndex(x => x.id === f.id), kinds = Object.keys(o.kinds)
    const put = () => ({ id: f.id || host(Object.values(f.urls).find(Boolean) || ''), name: f.name.trim() || host(Object.values(f.urls).find(Boolean) || ''), open: f.open, urls: Object.fromEntries(kinds.map(kind => [kind, whole((f.urls[kind] || '').trim())]).filter(([, url]) => url)) })
    return h('form', { class: 'box', onSubmit: e => { e.preventDefault(); k.run(() => save(next => { const { mirrors } = next.find(x => x.id === o.id); if (m) mirrors[at(mirrors)] = put(); else mirrors.push(put()) }, t('live'), f.version)) } }, [
      h('h3', m ? t('edit.of', { name: m.name }) : t('mirror.add.to', { name: o.name })),
      k.field(t('name'), { value: f.name, maxlength: 40, placeholder: t('mirror.name'), onInput: e => { f.name = e.target.value } }),
      kinds.map(kind => h('div', { key: kind }, [
        k.field(t('mirror.url', { kind: name(kind), more: kinds.length > 1 ? 'yes' : 'no' }), { value: f.urls[kind] || '', placeholder: t('mirror.like', { a: '{url}' }), onInput: e => { f.urls[kind] = e.target.value; delete f.got[kind] } }),
        f.got[kind] && h('p', said(f.got[kind], o.kinds[kind]))])),
      h('p', h('small', t('mirror.help', { a: '{url}', b: '{path}' }))),
      h('div', { class: 'acts' }, [
        k.act(t('test'), async () => { for (const [kind, url] of Object.entries(put().urls)) if (o.kinds[kind].sample) { f.got[kind] = 'on'; try { f.got[kind] = await d.test(o.kinds[kind], url) } catch (e) { delete f.got[kind]; throw e } } }),
        h('button', { class: 'main', disabled: k.s.busy }, t('save')), k.button(t('cancel'), () => { L.mirror = null }),
        m && k.sure(`mirror ${o.id} ${f.id}`, t('delete'), t('remove.why', { name: m.name }), t('delete'), () => save(next => { const { mirrors } = next.find(x => x.id === o.id); mirrors.splice(at(mirrors), 1) }, t('deleted'), f.version))])
    ])
  }

  const sourceForm = (o, i) => {
    const f = L.source, set = (one, what) => ({ value: one[what], onInput: e => { one[what] = e.target.value; one.sha256 = ''; delete one.got } })
    const put = () => ({ id: f.id, name: f.name.trim(), open: f.open, mirrors: f.mirrors, kinds: Object.fromEntries(f.kinds.map(({ kind, base, sample, sha256 }) => [kind, { base: base.trim(), sample: sample.trim(), sha256 }])) })
    return h('form', { class: 'box', onSubmit: e => { e.preventDefault(); k.run(() => save(next => { const i = next.findIndex(x => x.id === f.old); if (i < 0) next.push(put()); else next[i] = put() }, t('live'), f.version)) } }, [
      h('h3', o ? t('edit.of', { name: o.name }) : t('source.add')),
      o && h('div', { class: 'acts' }, [...steps(all, i, next => next), flip(o, next => next.find(x => x.id === o.id))]),
      h('div', { class: 'two' }, [k.field(t('name'), { value: f.name, required: true, maxlength: 40, onInput: e => { f.name = e.target.value } }), !f.old && k.field(t('id'), { title: t('slug'), value: f.id, required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'pypi', onInput: e => { f.id = e.target.value } })]),
      !f.old && hint(t('id.help')),
      f.old !== 'site' && f.kinds.map((one, i) => h('fieldset', { key: i }, [
        k.field(t('type.id'), { value: one.kind, required: true, disabled: one.old, pattern: '[a-z][a-z0-9\\-]*', placeholder: 'file', onInput: e => { one.kind = e.target.value } }),
        k.field(t('base'), { ...set(one, 'base'), required: true, placeholder: 'https://pypi.org/simple/' }), hint(t('base.help')),
        k.field(t('sample'), set(one, 'sample')), hint(t('sample.help')),
        one.got && h('p', said(one.got, one)),
        h('div', { class: 'acts' }, [k.act(t('type.test'), async () => { one.got = await d.test({ base: one.base.trim(), sample: one.sample.trim(), sha256: '' }); if (!one.got.wrong) one.sha256 = one.got.sha256 }, { disabled: !one.sample }), f.kinds.length > 1 && !one.old && k.button(t('type.remove'), () => { f.kinds.splice(i, 1) })])])),
      h('div', { class: 'acts' }, [
        f.old !== 'site' && f.kinds.length < 6 && k.button(t('type.add'), () => { f.kinds.push({ kind: '', base: '', sample: '', sha256: '' }) }),
        h('button', { class: 'main', disabled: k.s.busy }, t('save')), k.button(t('cancel'), () => { L.source = null }),
        f.old && f.old !== 'site' && k.sure(`source ${f.old}`, t('delete'), t('source.why', { name: f.name }), t('delete'), () => save(next => { next.splice(next.findIndex(x => x.id === f.old), 1) }, t('deleted'), f.version))])
    ])
  }

  return [
    h('p', [t('list.version', { n: box.version }), s.box.url && [t('comma'), h('a', { href: `${s.box.url}/lines.json`, target: '_blank', rel: 'noreferrer' }, t('list.open'))]]),
    can && h('div', { class: 'acts' }, [
      k.act(L.left ? t('test.left', { n: L.left }) : t('test.all'), () => run(all.filter(o => o.open).flatMap(o => [null, ...o.mirrors.filter(m => m.open)].flatMap(m => jobs(o, m))))),
      h('a', { class: 'button', href: s.here, target: '_blank', rel: 'noreferrer' }, t('test.here')),
      k.button(t('source.add'), () => { L.mirror = null; L.source = { version: box.version, old: '', id: '', name: '', open: true, mirrors: [], kinds: [{ kind: 'file', base: '', sample: '', sha256: '' }] } })]),
    h('p', h('small', t('speed.help'))),
    L.source && !L.source.old && sourceForm(),
    all.map((o, i) => h('section', { key: o.id, class: o.open ? '' : 'off' }, [
      h('h3', [h('span', [o.name, !o.open && t('is.off')]), can && h('div', { class: 'acts' }, [
        k.button(t('edit'), () => { L.mirror = null; L.source = { ...JSON.parse(JSON.stringify(o)), version: box.version, old: o.id, kinds: Object.entries(o.kinds).map(([kind, x]) => ({ ...x, kind, old: true })) } }, { 'aria-label': t('edit.of', { name: o.name }) })])]),
      L.source?.old === o.id && sourceForm(o, i),
      o.id === 'site' ? h('p', h('small', t('site.help'))) : h('ul', [
        h('li', { key: '' }, [h('div', { class: 'what' }, [h('b', t('direct')), results(o)]), can && h('div', { class: 'acts' }, [k.act(t('test'), () => run(jobs(o)), { 'aria-label': t('test.direct', { name: o.name }) })])]),
        o.mirrors.map((m, j) => h('li', { key: m.id, class: m.open ? '' : 'off' }, [
          h('div', { class: 'what' }, [h('b', m.name), !m.open && h('span', { class: 'version' }, t('disabled')), results(o, m)]),
          can && h('div', { class: 'acts' }, [k.act(t('test'), () => run(jobs(o, m)), { 'aria-label': t('test.of', { source: o.name, name: m.name }) }), ...steps(o.mirrors, j, next => next.find(x => x.id === o.id).mirrors), flip(m, next => next.find(x => x.id === o.id).mirrors.find(x => x.id === m.id)),
            k.button(t('edit'), () => { L.source = null; L.mirror = { ...JSON.parse(JSON.stringify(m)), version: box.version, of: o.id, got: {} } }, { 'aria-label': t('edit.of', { name: m.name }) })]),
          L.mirror?.of === o.id && L.mirror.id === m.id && mirrorForm(o, m)]))]),
      can && o.id !== 'site' && (L.mirror?.of === o.id && !L.mirror.id ? mirrorForm(o) : h('div', { class: 'acts' }, [k.button(t('mirror.add'), () => { L.source = null; L.mirror = { version: box.version, of: o.id, id: '', name: '', open: true, urls: {}, got: {} } }, { 'aria-label': t('mirror.add.to', { name: o.name }) })]))
    ]))
  ]
}
