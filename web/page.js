// 现成的软件下载页，在后台安装时由插件管理加载。站点也可以不用它，照 index.js 自己写
import { h, onErrorCaptured, reactive, ref } from 'vue'
import { createDownloads, downloadsPlugin, size } from './index.js'
import { LINES, lines } from './lines.js'
import { ago, hint, inZone, page, stamp, t } from './parts.js'
import { words } from './text.js'

const by = x => t(`by.${x}`), follow = x => t(`follow.${x}`)
const EMPTY = { project: '', name: '', follow: 'none', repo: '', place: '', keys: '' }

// 别的插件的一栏。它画不出来时只坏这一栏
const Part = {
  props: ['of', 'app'],
  setup(props) {
    const broken = ref(false)
    onErrorCaptured(e => { console.error(e); broken.value = true; return false })
    return () => broken.value ? h('p', { class: 'bad', role: 'alert' }, [t('broken'), ' ', h('button', { type: 'button', onClick: () => { broken.value = false } }, t('again'))]) : h(props.of, { app: props.app })
  }
}

export const createPage = (host, parts = () => []) => {
  inZone(host)
  const d = createDownloads(host, { reactive }), { s } = d, can = () => host.can('downloads:manage')
  let picked = []

  const source = k => {
    const f = k.s.form, put = key => ({ value: f[key], onInput: e => { f[key] = e.target.value } }), old = f.old
    return h('form', { class: 'box', onSubmit: e => {
      e.preventDefault()
      const { old: _, keys, ...rest } = f
      k.run(async () => { await d.save({ ...rest, keys: keys.split(/\n\s*\n/).map(x => x.trim()).filter(Boolean) }); go(k, rest.project); k.say(old ? t('saved') : t('added')) })
    } }, [
      h('h3', old ? t('what', { project: f.project, name: f.name }) : k.s.app ? t('channel.add') : t('app.add')),
      !old && h('div', { class: 'two' }, [!k.s.app && k.field(t('name'), { ...put('project'), title: t('slug'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'dawn-tick' }), k.field(t('channel'), { ...put('name'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'release' })]),
      !old && hint(t('slug')),
      k.field(t('keys'), { ...put('keys'), placeholder: '-----BEGIN PUBLIC KEY-----' }, 'textarea'), hint(t('keys.help')),
      k.field(t('follow'), { value: f.follow, onChange: e => { f.follow = e.target.value } }, 'select', ['none', 'latest', 'branch'].map(v => h('option', { value: v }, follow(v)))),
      f.follow !== 'none' && h('div', { class: 'two' }, [k.field(t('repo'), { ...put('repo'), required: true, placeholder: t('repo.like') }), f.follow === 'branch' && k.field(t('branch'), { ...put('place'), required: true })]),
      h('div', { class: 'acts' }, [h('button', { class: 'main', disabled: k.s.busy }, t('save')), k.button(t('cancel'), () => { k.s.form = null })])
    ])
  }

  const uploadBox = (k, c) => h('div', { class: 'box' }, [
    h('h3', t('hand.title', { project: c.project, name: c.name })),
    k.field(t('hand.files'), { type: 'file', multiple: true, disabled: k.s.busy, onChange: e => { picked = [...e.target.files]; k.s.picked = picked.length } }),
    s.sent && h('p', { role: 'status' }, t('hand.sent', { done: size(s.sent.done), total: size(s.sent.total) })),
    h('div', { class: 'acts' }, [
      k.main(t('hand.go'), async () => { const v = await d.upload(c, picked); k.s.hand = 0; k.say(t('switched', { name: c.name, version: v })) }, { disabled: !k.s.picked }),
      k.button(t('cancel'), () => { k.s.hand = 0 })
    ])
  ])

  const versions = (k, c) => h('details', [h('summary', t('versions.sum', { n: c.versions.length, size: size(c.versions.reduce((n, v) => n + v.size, 0)) })), h('ul', c.versions.map(v => h('li', { key: v.id }, [
    h('div', { class: 'what' }, [
      h('b', v.version), h('small', [v.id === c.current ? t('version.now') : v.ready ? '' : t('version.part'), t('version.at', { when: stamp(v.at), how: by(v.by) }), size(v.size)].filter(Boolean).join(t('comma'))),
      h('div', { class: 'files' }, v.files.flatMap(f => [v.ready && d.link(c, f.name) ? h('a', { href: d.link(c, f.name) }, f.name) : h('span', f.name), h('span', size(f.size)), h('span', s.box.counting ? t('times', { n: f.times }) : '')]))
    ]),
    can() && v.id !== c.current && h('div', { class: 'acts' }, [
      v.ready && c.open && k.sure(`use${v.id}`, t('use'), t('use.why', { version: v.version }), t('use'), async () => { await d.use(v.id); k.say(t('switched', { name: c.name, version: v.version })) }),
      k.sure(`drop${v.id}`, t('delete'), t('drop.why', { version: v.version }), t('delete'), async () => { await d.drop(v.id); k.say(t('dropped', { name: c.name, version: v.version })) }, { 'aria-label': t('drop.label', { project: c.project, name: c.name, version: v.version }) })])
  ])))])

  const row = (k, c) => {
    const now = d.now(c), getting = c.getting
    return h('li', { key: c.id }, [
      h('div', { class: 'what' }, [
        h('b', c.name), h('span', { class: 'version' }, now ? now.version : t('version.none')),
        h('small', [!c.open && t('off.now'), now && t('now.at', { when: ago(now.at), how: by(now.by) }), now && size(now.size), now && s.box.counting && t('times.month', { n: c.times }), c.refused > 0 && t('refused', { n: c.refused })].filter(Boolean).join(t('comma'))),
        c.skip && h('small', [t('skip', { version: c.skip }), ' ', can() && k.sure(`skip${c.id}`, t('skip.stop'), t('skip.why'), t('skip.stop'), () => d.forget(c))]),
        getting && h('small', t('getting', { done: size(getting[0]), total: size(getting[1]) })),
        c.problem && h('small', { class: 'bad' }, t('failed', { why: c.problem }))
      ]),
      can() && h('div', { class: 'acts' }, [
        c.open ? k.sure(`off${c.id}`, t('off'), t('off.why'), t('off'), () => d.open(c, false)) : k.main(t('on'), () => d.open(c, true)),
        c.prints.length > 0 && c.open && k.button(t('hand'), () => { Object.assign(k.s, { hand: c.id, picked: 0, form: null }) })
      ]),
      k.s.hand === c.id && uploadBox(k, c),
      c.versions.length > 0 && versions(k, c),
      h('details', [h('summary', t('source')),
        h('p', c.prints.length ? c.repo ? t('source.at', { follow: follow(c.follow), repo: c.place ? t('source.branch', { repo: c.repo, place: c.place }) : c.repo }) : follow(c.follow) : t('unsigned')),
        c.prints.length > 0 && h('small', t('prints', { prints: c.prints })),
        can() && h('div', { class: 'acts' }, [
          k.button(t('source.edit'), () => { Object.assign(k.s, { form: { ...EMPTY, project: c.project, name: c.name, follow: c.follow, repo: c.repo, place: c.place, old: true }, hand: 0 }) }),
          k.sure(`gone${c.id}`, t('delete'), t('gone.why', { project: c.project, name: c.name }), t('delete'), async () => { await d.remove(c); k.say(t('gone')) })
        ])])
    ])
  }

  const giving = (k, projects) => {
    const g = k.s.give, channels = projects.find(([p]) => p === g.project)?.[1] || []
    return h('div', { class: 'box' }, [
      h('h3', t('token.new')),
      k.field(t('app'), { value: g.project, onChange: e => { Object.assign(g, { project: e.target.value, names: [] }) } }, 'select', projects.map(([p]) => h('option', { value: p }, p))),
      h('div', channels.map(c => h('label', { class: 'tick', key: c.id }, [h('input', { type: 'checkbox', checked: g.names.includes(c.name), onChange: e => { g.names = e.target.checked ? [...g.names, c.name] : g.names.filter(n => n !== c.name) } }), h('span', c.name)]))),
      h('div', { class: 'acts' }, [
        k.main(t('create'), async () => { k.s.token = await d.give(g.project, g.names); k.s.give = null; await d.load() }, { disabled: !g.names.length }),
        k.button(t('cancel'), () => { k.s.give = null })
      ])
    ])
  }

  const tokens = (k, projects) => [
    !k.s.give && projects.length > 0 && h('div', { class: 'acts' }, [k.button(t('token.add'), () => { k.s.give = { project: projects[0][0], names: [] }; k.s.token = '' })]),
    k.s.give && giving(k, projects),
    k.s.token && h('div', { class: 'box' }, [h('p', t('token.once')), h('code', k.s.token), h('div', { class: 'acts' }, [navigator.clipboard && k.act(t('copy'), async () => { await navigator.clipboard.writeText(k.s.token); k.say(t('copied')) }), k.button(t('close'), () => { k.s.token = '' })])]),
    s.box.tokens.length ? h('ul', s.box.tokens.map(x => k.row(x.id, t('token.row', { project: x.project, names: x.names }), t('token.about', { tail: x.tail, day: stamp(x.at).slice(0, 10), used: x.used ? t('token.used', { when: ago(x.used) }) : t('token.unused') }),
      [k.sure(`tok${x.id}`, t('token.off'), t('token.off.why'), t('token.off'), async () => { await d.takeBack(x.id); k.say(t('token.gone')) })]))) : !k.s.give && k.none(projects.length ? t('token.none') : t('app.first'))
  ]

  // 旧版本留几版。总的一直摆着，单个项目的点开才有。会删的先列出来，按了才删
  const keeper = (k, project, close) => {
    const now = d.kept(project), was = project && !now.own ? null : now.versions
    const f = k.s.keep[project] || { versions: was, n: now.versions || 10 }, set = more => { k.s.keep[project] = { ...f, ...more } }
    const pick = (text, versions) => h('button', { type: 'button', disabled: k.s.busy, 'aria-pressed': versions === f.versions || !!versions && !!f.versions, onClick: () => set({ versions }) }, text)
    const count = n => set({ n, versions: n }), fine = !f.versions || Number.isInteger(f.n) && f.n >= 2 && f.n <= 100
    const gone = fine ? d.extra(project, f.versions) : [], dirty = f.versions !== was
    const done = () => { delete k.s.keep[project]; close?.() }
    return h('form', { class: 'box keep', onSubmit: e => { e.preventDefault(); if (fine) k.run(async () => { await d.keep(project, f.versions, gone); done(); k.say(gone.length ? t('keep.done', { n: gone.length }) : t('saved')) }) } }, [
      h('h3', project ? t('keep.of', { project }) : t('keep')),
      h('div', { class: 'acts' }, [project && pick(t('keep.global'), null), pick(t('keep.all'), 0), pick(t('keep.some'), f.n || 10)]),
      !!f.versions && h('div', { class: 'acts count' }, [
        h('button', { type: 'button', 'aria-label': t('keep.less'), disabled: k.s.busy || !(f.n > 2), onClick: () => count(f.n - 1) }, '−'),
        h('input', { type: 'number', inputmode: 'numeric', min: 2, max: 100, required: true, 'aria-label': t('keep.n'), value: f.n || '', onInput: e => { const n = Number(e.target.value); set({ n, versions: n || -1 }) } }),
        h('button', { type: 'button', 'aria-label': t('keep.more'), disabled: k.s.busy || !(f.n < 100), onClick: () => count((f.n || 1) + 1) }, '＋'),
        h('span', t('keep.unit'))]),
      !!f.versions && h('p', h('small', fine ? t('keep.help') : t('keep.range'))),
      !project && Object.keys(s.box.keep).length > 1 && h('p', h('small', t('keep.own', { names: Object.keys(s.box.keep).filter(Boolean) }))),
      dirty && fine && (gone.length ? h('div', [h('p', { class: 'bad' }, t('keep.will', { n: gone.length, size: size(gone.reduce((n, x) => n + x.v.size, 0)) })), h('ul', { class: 'gone' }, gone.map(({ c, v }) => h('li', { key: v.id }, t('keep.row', { project: c.project, name: c.name, version: v.version, size: size(v.size) }))))]) : h('p', t('keep.nothing'))),
      (dirty || close) && h('div', { class: 'acts' }, [dirty && h('button', { class: 'main', disabled: k.s.busy || !fine }, gone.length ? t('keep.go', { n: gone.length }) : t('save')), k.button(t('cancel'), done)])
    ])
  }
  const said = project => { const { versions, own } = d.kept(project); return own ? versions ? t('keep.now', { n: versions }) : t('keep.now.all') : t('keep') }

  // 别的插件给的几栏，站点用 parts 传进来。画的时候才问，坏了的当没有
  const ask = (go, other) => { try { return go() ?? other } catch (e) { console.error(e); return other } }
  const others = () => [ask(parts, [])].flat().filter(x => ask(() => typeof x.value.title === 'string' && !!x.value.component, false) && ask(() => x.value.can?.(), true))
  const plain = x => typeof x === 'string' || typeof x === 'number' // 只收文字和数字，别的画出来会弄空整页
  const badge = (value, name) => { const got = ask(() => value.badge?.(name), ''); return plain(got) && got ? String(got) : '' } // 0 条就不写
  const called = value => { const got = ask(() => value.label?.(), ''); return typeof got === 'string' && got ? got : value.title } // label 能换语言，没写或坏了就用 title
  const go = (k, app, part = '') => { Object.assign(k.s, { app, part, form: null, hand: 0, keeping: false, ask: '' }); if (app) k.s.was = app }
  const land = on => on ? { onVnodeMounted: v => v.el.focus() } : {} // 换了一页，读屏和滚动都跟过来

  const app = (k, [name, channels], more) => {
    const wrong = channels.filter(c => c.problem).length
    return h('li', { key: name }, [
      h('button', { type: 'button', class: 'go', disabled: k.s.busy, ...land(k.s.was === name), onClick: () => { k.say(''); go(k, name) } }, [
        h('span', { class: 'what' }, [
          h('b', name),
          h('small', channels.length ? channels.map(c => t('channel.row', { name: c.name, version: d.now(c)?.version || t('version.none'), off: c.open ? 'no' : 'yes' })).join(t('semi')) : t('channel.none')),
          wrong > 0 && h('small', { class: 'bad' }, t('wrong', { n: wrong }))
        ]),
        more.map(({ plugin, value }) => { const text = badge(value, name); return text ? h('span', { class: 'badge', key: plugin }, `${called(value)} ${text}`) : null })
      ])
    ])
  }

  const list = (k, more) => {
    const apps = d.apps(more.map(({ value }) => [ask(() => value.apps?.(), [])].flat().filter(x => x && typeof x === 'string')))
    return [
      h('p', [t('space', { used: size(s.box.used), left: size(s.box.left) }), h('br'), h('small', t('space.help'))]),
      can() && keeper(k, ''),
      can() && !k.s.form && h('div', { class: 'acts' }, [
        k.button(t('app.add'), () => { k.s.form = { ...EMPTY } }, { class: 'main' }),
        s.box.channels.length > 0 && k.act(t('check'), async () => { await d.fetch(); k.say(t('checking')) })
      ]),
      k.s.form && source(k),
      apps.length ? h('ul', { class: 'apps' }, apps.map(x => app(k, x, more))) : !k.s.form && k.none(t('app.none'))
    ]
  }

  const packs = (k, name, channels) => [
    can() && !k.s.form && h('div', { class: 'acts' }, [
      k.button(t('channel.add'), () => { Object.assign(k.s, { form: { ...EMPTY, project: name }, hand: 0 }) }),
      channels.length > 0 && k.button(said(name), () => { k.s.keeping = !k.s.keeping; delete k.s.keep[name] }, { 'aria-label': t('keep.label', { name, now: said(name) }), 'aria-expanded': k.s.keeping })
    ]),
    k.s.keeping && can() && channels.length > 0 && keeper(k, name, () => { k.s.keeping = false }),
    k.s.form && source(k),
    channels.length ? h('ul', channels.map(c => row(k, c))) : !k.s.form && k.none(t('channel.none'))
  ]

  const one = (k, name, more) => {
    const part = more.find(x => x.plugin === k.s.part)
    return [
      h('h3', { key: name, class: 'app' }, [h('span', { tabindex: -1, ...land(true) }, name), k.button(t('apps.all'), () => go(k, ''))]),
      more.length > 0 && k.tabs(part ? part.plugin : '', [['', t('tab.versions')], ...more.map(({ plugin, value }) => [plugin, [called(value), badge(value, name)].filter(Boolean).join(' ')])], to => { k.say(''); go(k, name, to) }),
      part ? h(Part, { key: `${part.plugin} ${name}`, of: part.value.component, app: name }) : packs(k, name, d.projects().find(([p]) => p === name)?.[1] || [])
    ]
  }

  return page('downloads', () => t('page.title'), {
    state: { form: null, hand: 0, picked: 0, give: null, token: '', tab: 'apps', app: '', part: '', was: '', keep: {}, keeping: false, ...LINES }, load: () => d.load(), fresh: true, every: 20000,
    view: k => {
      const more = others()
      if (k.s.app) return one(k, k.s.app, more)
      const tab = k.s.tab === 'tokens' && !can() ? 'apps' : k.s.tab
      return [
        k.tabs(tab, [['apps', t('tab.apps')], ['lines', t('tab.lines')], can() && ['tokens', t('tab.tokens')]].filter(Boolean), to => { k.s.was = ''; k.s.form = null; k.s.tab = to }),
        tab === 'lines' ? lines(k, d, can()) : tab === 'tokens' ? tokens(k, d.projects()) : list(k, more)
      ]
    }
  })
}

/** parts 由站点传，返回别的插件放进 downloads.app 的几栏：[{ plugin, value: { title, component, can, apps, badge } }]，不传就只有“版本” */
export default (host, parts = () => []) => downloadsPlugin({ blocks: [{ id: 'all', path: '/downloads', title: '软件下载', label: () => words(host)('page.title'), perm: 'downloads:read', component: createPage(host, parts), fits: ['page'] }] }) // i18n: 旧版框架只认 title
