// 现成的软件下载页，在后台安装时由插件管理加载。站点也可以不用它，照 index.js 自己写
import { h, onErrorCaptured, reactive, ref } from 'vue'
import { createDownloads, downloadsPlugin, size } from './index.js'
import { LINES, lines } from './lines.js'
import { ago, inZone, page, stamp } from './parts.js'

const BY = { push: '推来的', pull: '拉来的', hand: '手动传的' }
const FOLLOW = { none: '只收推送', latest: '推送，另外拉最新的正式版', branch: '推送，另外拉一个分支' }
const EMPTY = { project: '', name: '', follow: 'none', repo: '', place: '', keys: '' }

// 别的插件的一栏。它画不出来时只坏这一栏
const Part = {
  props: ['of', 'app'],
  setup(props) {
    const broken = ref(false)
    onErrorCaptured(e => { console.error(e); broken.value = true; return false })
    return () => broken.value ? h('p', { class: 'bad', role: 'alert' }, ['这一栏没打开 ', h('button', { type: 'button', onClick: () => { broken.value = false } }, '再试')]) : h(props.of, { app: props.app })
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
      k.run(async () => { await d.save({ ...rest, keys: keys.split(/\n\s*\n/).map(x => x.trim()).filter(Boolean) }); go(k, rest.project); k.say(old ? '换好了' : '加上了') })
    } }, [
      h('h3', old ? `${f.project} 的 ${f.name}` : k.s.app ? '加一个渠道' : '加一个软件'),
      !old && h('div', { class: 'two' }, [!k.s.app && k.field('名字，小写字母、数字和横线', { ...put('project'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'dawn-tick' }), k.field('渠道', { ...put('name'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'release' })]),
      k.field('公钥，几把就空一行隔开。没有签名的不填', { ...put('keys'), placeholder: '-----BEGIN PUBLIC KEY-----' }, 'textarea'),
      k.field('新版从哪来', { value: f.follow, onChange: e => { f.follow = e.target.value } }, 'select', Object.entries(FOLLOW).map(([v, t]) => h('option', { value: v }, t))),
      f.follow !== 'none' && h('div', { class: 'two' }, [k.field('GitHub 仓库', { ...put('repo'), required: true, placeholder: '所有者/仓库' }), f.follow === 'branch' && k.field('分支', { ...put('place'), required: true })]),
      h('div', { class: 'acts' }, [h('button', { class: 'main', disabled: k.s.busy }, old ? '换来源' : '加上'), k.button('取消', () => { k.s.form = null })])
    ])
  }

  const uploadBox = (k, c) => h('div', { class: 'box' }, [
    h('h3', `手动换 ${c.project} 的 ${c.name}`),
    k.field('version.signed.json 和全部安装包，一起选', { type: 'file', multiple: true, disabled: k.s.busy, onChange: e => { picked = [...e.target.files]; k.s.picked = picked.length } }),
    s.sent && h('p', { role: 'status' }, `传了 ${size(s.sent.done)}，一共 ${size(s.sent.total)}`),
    h('div', { class: 'acts' }, [
      k.main('传上去并换上', async () => { const v = await d.upload(c, picked); k.s.hand = 0; k.say(`${c.name} 换成 ${v} 了`) }, { disabled: !k.s.picked }),
      k.button('取消', () => { k.s.hand = 0 })
    ])
  ])

  const versions = (k, c) => h('details', [h('summary', `留着 ${c.versions.length} 版，共 ${size(c.versions.reduce((n, v) => n + v.size, 0))}`), h('ul', c.versions.map(v => h('li', { key: v.id }, [
    h('div', { class: 'what' }, [
      h('b', v.version), h('small', [v.id === c.current ? '对外的是这一版' : v.ready ? '' : '没传完', `${stamp(v.at)} ${BY[v.by]}`, size(v.size)].filter(Boolean).join('，')),
      h('div', { class: 'files' }, v.files.flatMap(f => [v.ready && d.link(c, f.name) ? h('a', { href: d.link(c, f.name) }, f.name) : h('span', f.name), h('span', size(f.size)), h('span', s.box.counting ? `${f.times} 次` : '')]))
    ]),
    can() && v.id !== c.current && h('div', { class: 'acts' }, [
      v.ready && c.open && k.sure(`use${v.id}`, '换成这一版', `对外换成 ${v.version}`, '换', async () => { await d.use(v.id); k.say(`${c.name} 换成 ${v.version} 了`) }),
      k.sure(`drop${v.id}`, '删掉', `删掉 ${v.version}，找不回来`, '删掉', async () => { await d.drop(v.id); k.say(`删掉了 ${c.name} 的 ${v.version}`) }, { 'aria-label': `删掉 ${c.project} 的 ${c.name} ${v.version}` })])
  ])))])

  const row = (k, c) => {
    const now = d.now(c), getting = c.getting
    return h('li', { key: c.id }, [
      h('div', { class: 'what' }, [
        h('b', c.name), h('span', { class: 'version' }, now ? now.version : '还没有'),
        h('small', [!c.open && '关着，下不到', now && `${ago(now.at)}${BY[now.by]}`, now && size(now.size), now && s.box.counting && `近 30 天 ${c.times} 次`, c.refused > 0 && `太忙没让下 ${c.refused} 次`].filter(Boolean).join('，')),
        c.skip && h('small', ['退回来的，比 ', c.skip, ' 新的才会换 ', can() && k.sure(`skip${c.id}`, '不跳过了', '以后比现在新的都换上', '好', () => d.forget(c))]),
        getting && h('small', `正在取，${size(getting[0])} / ${size(getting[1])}`),
        c.problem && h('small', { class: 'bad' }, `没换成：${c.problem}`)
      ]),
      can() && h('div', { class: 'acts' }, [
        c.open ? k.sure(`off${c.id}`, '关掉', '关了就谁也下不到，文件还留着', '关掉', () => d.open(c, false)) : k.main('打开', () => d.open(c, true)),
        c.prints.length > 0 && c.open && k.button('手动换', () => { Object.assign(k.s, { hand: c.id, picked: 0, form: null }) })
      ]),
      k.s.hand === c.id && uploadBox(k, c),
      c.versions.length > 0 && versions(k, c),
      h('details', [h('summary', '来源'),
        h('p', c.prints.length ? `${FOLLOW[c.follow]}${c.repo ? `：${c.repo}${c.place ? ` 的 ${c.place}` : ''}` : ''}` : '没有签名，只收推送'),
        c.prints.length > 0 && h('small', `公钥指纹 ${c.prints.join('、')}`),
        can() && h('div', { class: 'acts' }, [
          k.button('换来源或公钥', () => { Object.assign(k.s, { form: { ...EMPTY, project: c.project, name: c.name, follow: c.follow, repo: c.repo, place: c.place, old: true }, hand: 0 }) }),
          k.sure(`gone${c.id}`, '删掉', `删掉 ${c.project} 的 ${c.name}，安装包一起删`, '删掉', async () => { await d.remove(c); k.say('删掉了') })
        ])])
    ])
  }

  const giving = (k, projects) => {
    const g = k.s.give, channels = projects.find(([p]) => p === g.project)?.[1] || []
    return h('div', { class: 'box' }, [
      h('h3', '发一把推送凭据'),
      k.field('软件', { value: g.project, onChange: e => { Object.assign(g, { project: e.target.value, names: [] }) } }, 'select', projects.map(([p]) => h('option', { value: p }, p))),
      h('div', channels.map(c => h('label', { class: 'tick', key: c.id }, [h('input', { type: 'checkbox', checked: g.names.includes(c.name), onChange: e => { g.names = e.target.checked ? [...g.names, c.name] : g.names.filter(n => n !== c.name) } }), h('span', c.name)]))),
      h('div', { class: 'acts' }, [
        k.main('发', async () => { k.s.token = await d.give(g.project, g.names); k.s.give = null; await d.load() }, { disabled: !g.names.length }),
        k.button('取消', () => { k.s.give = null })
      ])
    ])
  }

  const tokens = (k, projects) => [
    !k.s.give && projects.length > 0 && h('div', { class: 'acts' }, [k.button('发一把', () => { k.s.give = { project: projects[0][0], names: [] }; k.s.token = '' })]),
    k.s.give && giving(k, projects),
    k.s.token && h('div', { class: 'box' }, [h('p', '只显示这一次，存进项目仓库的 Secrets'), h('code', k.s.token), h('div', { class: 'acts' }, [navigator.clipboard && k.act('复制', async () => { await navigator.clipboard.writeText(k.s.token); k.say('复制好了') }), k.button('收起', () => { k.s.token = '' })])]),
    s.box.tokens.length ? h('ul', s.box.tokens.map(t => k.row(t.id, `${t.project}：${t.names.join('、')}`, `末尾 ${t.tail}，${stamp(t.at).slice(0, 10)} 发的，${t.used ? `${ago(t.used)}用过` : '还没用过'}`,
      [k.sure(`tok${t.id}`, '作废', '作废后马上不能推', '作废', async () => { await d.takeBack(t.id); k.say('作废了') })]))) : !k.s.give && k.none(projects.length ? '还没有发过' : '先加一个软件')
  ]

  // 旧版本留几版。总的一直摆着，单个项目的点开才有。会删的先列出来，按了才删
  const keeper = (k, project, close) => {
    const now = d.kept(project), was = project && !now.own ? null : now.versions
    const f = k.s.keep[project] || { versions: was, n: now.versions || 10 }, set = more => { k.s.keep[project] = { ...f, ...more } }
    const pick = (text, versions) => h('button', { type: 'button', disabled: k.s.busy, 'aria-pressed': versions === f.versions || !!versions && !!f.versions, onClick: () => set({ versions }) }, text)
    const count = n => set({ n, versions: n }), fine = !f.versions || Number.isInteger(f.n) && f.n >= 2 && f.n <= 100
    const gone = fine ? d.extra(project, f.versions) : [], dirty = f.versions !== was
    const done = () => { delete k.s.keep[project]; close?.() }
    return h('form', { class: 'box keep', onSubmit: e => { e.preventDefault(); if (fine) k.run(async () => { await d.keep(project, f.versions, gone); done(); k.say(gone.length ? `存好了，删掉了 ${gone.length} 版` : '存好了') }) } }, [
      h('h3', project ? `${project} 的旧版本留几版` : '旧版本留几版'),
      h('div', { class: 'acts' }, [project && pick('跟总的一样', null), pick('全部留着', 0), pick('只留最新几版', f.n || 10)]),
      !!f.versions && h('div', { class: 'acts count' }, [
        h('button', { type: 'button', 'aria-label': '少留一版', disabled: k.s.busy || !(f.n > 2), onClick: () => count(f.n - 1) }, '−'),
        h('input', { type: 'number', inputmode: 'numeric', min: 2, max: 100, required: true, 'aria-label': '留几版', value: f.n || '', onInput: e => { const n = Number(e.target.value); set({ n, versions: n || -1 }) } }),
        h('button', { type: 'button', 'aria-label': '多留一版', disabled: k.s.busy || !(f.n < 100), onClick: () => count((f.n || 1) + 1) }, '＋'),
        h('span', '版')]),
      !!f.versions && h('p', h('small', fine ? '每个渠道各算各的，对外的那一版也算在里面。以后来了新版，最旧的自动删掉' : '填 2 到 100')),
      !project && Object.keys(s.box.keep).length > 1 && h('p', h('small', `${Object.keys(s.box.keep).filter(Boolean).join('、')} 单独定过，不跟着这里变`)),
      dirty && fine && (gone.length ? h('div', [h('p', { class: 'bad' }, `存了就删掉这 ${gone.length} 版，共 ${size(gone.reduce((n, x) => n + x.v.size, 0))}，找不回来：`), h('ul', { class: 'gone' }, gone.map(({ c, v }) => h('li', { key: v.id }, `${c.project} 的 ${c.name} ${v.version}，${size(v.size)}`)))]) : h('p', '现在没有要删的')),
      (dirty || close) && h('div', { class: 'acts' }, [dirty && h('button', { class: 'main', disabled: k.s.busy || !fine }, gone.length ? `存，删掉 ${gone.length} 版` : '存'), k.button('取消', done)])
    ])
  }
  const said = project => { const { versions, own } = d.kept(project); return own ? versions ? `留 ${versions} 版` : '全部留着' : '留几版' }

  // 别的插件给的几栏，站点用 parts 传进来。画的时候才问，坏了的当没有
  const ask = (go, other) => { try { return go() ?? other } catch (e) { console.error(e); return other } }
  const others = () => [ask(parts, [])].flat().filter(x => ask(() => typeof x.value.title === 'string' && !!x.value.component, false) && ask(() => x.value.can?.(), true))
  const plain = x => typeof x === 'string' || typeof x === 'number' // 只收文字和数字，别的画出来会弄空整页
  const badge = (value, name) => { const got = ask(() => value.badge?.(name), ''); return plain(got) && got ? String(got) : '' } // 0 条就不写
  const go = (k, app, part = '') => { Object.assign(k.s, { app, part, form: null, hand: 0, keeping: false, ask: '' }); if (app) k.s.was = app }
  const land = on => on ? { onVnodeMounted: v => v.el.focus() } : {} // 换了一页，读屏和滚动都跟过来

  const app = (k, [name, channels], more) => {
    const wrong = channels.filter(c => c.problem).length
    return h('li', { key: name }, [
      h('button', { type: 'button', class: 'go', disabled: k.s.busy, ...land(k.s.was === name), onClick: () => { k.say(''); go(k, name) } }, [
        h('span', { class: 'what' }, [
          h('b', name),
          h('small', channels.length ? channels.map(c => `${c.name} ${d.now(c)?.version || '还没有'}${c.open ? '' : '，关着'}`).join('；') : '还没有渠道'),
          wrong > 0 && h('small', { class: 'bad' }, `${wrong} 个渠道没换成`)
        ]),
        more.map(({ plugin, value }) => { const text = badge(value, name); return text ? h('span', { class: 'badge', key: plugin }, `${value.title} ${text}`) : null })
      ])
    ])
  }

  const list = (k, more) => {
    const apps = d.apps(more.map(({ value }) => [ask(() => value.apps?.(), [])].flat().filter(x => x && typeof x === 'string')))
    return [
      h('p', [`占了 ${size(s.box.used)}，还能放 ${size(s.box.left)}`, h('br'), h('small', '放不下时不收新版')]),
      can() && keeper(k, ''),
      can() && !k.s.form && h('div', { class: 'acts' }, [
        k.button('加一个软件', () => { k.s.form = { ...EMPTY } }),
        s.box.channels.length > 0 && k.act('看有没有新版', async () => { await d.fetch(); k.say('去看了，有新的会自己换上') })
      ]),
      k.s.form && source(k),
      apps.length ? h('ul', { class: 'apps' }, apps.map(x => app(k, x, more))) : !k.s.form && k.none('还没有软件')
    ]
  }

  const packs = (k, name, channels) => [
    can() && !k.s.form && h('div', { class: 'acts' }, [
      k.button('加一个渠道', () => { Object.assign(k.s, { form: { ...EMPTY, project: name }, hand: 0 }) }),
      channels.length > 0 && k.button(said(name), () => { k.s.keeping = !k.s.keeping; delete k.s.keep[name] }, { 'aria-label': `${name} 的旧版本${said(name)}`, 'aria-expanded': k.s.keeping })
    ]),
    k.s.keeping && can() && channels.length > 0 && keeper(k, name, () => { k.s.keeping = false }),
    k.s.form && source(k),
    channels.length ? h('ul', channels.map(c => row(k, c))) : !k.s.form && k.none('还没有渠道')
  ]

  const one = (k, name, more) => {
    const part = more.find(x => x.plugin === k.s.part)
    return [
      h('h3', { key: name, class: 'app' }, [h('span', { tabindex: -1, ...land(true) }, name), k.button('全部软件', () => go(k, ''))]),
      more.length > 0 && k.tabs(part ? part.plugin : '', [['', '版本'], ...more.map(({ plugin, value }) => [plugin, [value.title, badge(value, name)].filter(Boolean).join(' ')])], to => { k.say(''); go(k, name, to) }),
      part ? h(Part, { key: `${part.plugin} ${name}`, of: part.value.component, app: name }) : packs(k, name, d.projects().find(([p]) => p === name)?.[1] || [])
    ]
  }

  return page('downloads', '软件', {
    state: { form: null, hand: 0, picked: 0, give: null, token: '', tab: 'apps', app: '', part: '', was: '', keep: {}, keeping: false, ...LINES }, load: () => d.load(), fresh: true, every: 20000,
    view: k => {
      const more = others()
      if (k.s.app) return one(k, k.s.app, more)
      const tab = k.s.tab === 'tokens' && !can() ? 'apps' : k.s.tab
      return [
        k.tabs(tab, [['apps', '软件'], ['lines', '线路'], can() && ['tokens', '推送凭据']].filter(Boolean), to => { k.s.was = ''; k.s.form = null; k.s.tab = to }),
        tab === 'lines' ? lines(k, d, can()) : tab === 'tokens' ? tokens(k, d.projects()) : list(k, more)
      ]
    }
  })
}

/** parts 由站点传，返回别的插件放进 downloads.app 的几栏：[{ plugin, value: { title, component, can, apps, badge } }]，不传就只有“版本” */
export default (host, parts = () => []) => downloadsPlugin({ blocks: [{ id: 'all', path: '/downloads', title: '软件', component: createPage(host, parts), fits: ['page'] }] })
