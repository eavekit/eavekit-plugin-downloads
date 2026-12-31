// 现成的软件下载页，在后台安装时由插件管理加载。站点也可以不用它，照 index.js 自己写
import { h, onErrorCaptured, reactive, ref } from 'vue'
import { createDownloads, downloadsPlugin, size } from './index.js'
import { LINES, lines } from './lines.js'
import { ago, hint, inZone, page, stamp } from './parts.js'

const BY = { push: '推送', pull: '拉取', hand: '手动上传' }
const FOLLOW = { none: '仅推送', latest: '推送，并拉取最新正式版', branch: '推送，并拉取指定分支' }
const EMPTY = { project: '', name: '', follow: 'none', repo: '', place: '', keys: '' }

// 别的插件的一栏。它画不出来时只坏这一栏
const Part = {
  props: ['of', 'app'],
  setup(props) {
    const broken = ref(false)
    onErrorCaptured(e => { console.error(e); broken.value = true; return false })
    return () => broken.value ? h('p', { class: 'bad', role: 'alert' }, ['加载失败 ', h('button', { type: 'button', onClick: () => { broken.value = false } }, '重试')]) : h(props.of, { app: props.app })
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
      k.run(async () => { await d.save({ ...rest, keys: keys.split(/\n\s*\n/).map(x => x.trim()).filter(Boolean) }); go(k, rest.project); k.say(old ? '已保存' : '已添加') })
    } }, [
      h('h3', old ? `${f.project} 的 ${f.name}` : k.s.app ? '添加渠道' : '添加软件'),
      !old && h('div', { class: 'two' }, [!k.s.app && k.field('名称', { ...put('project'), title: '只能使用小写字母、数字和横线', required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'dawn-tick' }), k.field('渠道', { ...put('name'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'release' })]),
      !old && hint('只能使用小写字母、数字和横线'),
      k.field('公钥', { ...put('keys'), placeholder: '-----BEGIN PUBLIC KEY-----' }, 'textarea'), hint('多个公钥用空行分隔，未签名则留空'),
      k.field('更新方式', { value: f.follow, onChange: e => { f.follow = e.target.value } }, 'select', Object.entries(FOLLOW).map(([v, t]) => h('option', { value: v }, t))),
      f.follow !== 'none' && h('div', { class: 'two' }, [k.field('GitHub 仓库', { ...put('repo'), required: true, placeholder: '所有者/仓库' }), f.follow === 'branch' && k.field('分支', { ...put('place'), required: true })]),
      h('div', { class: 'acts' }, [h('button', { class: 'main', disabled: k.s.busy }, old ? '保存' : '保存'), k.button('取消', () => { k.s.form = null })])
    ])
  }

  const uploadBox = (k, c) => h('div', { class: 'box' }, [
    h('h3', `手动上传：${c.project} 的 ${c.name}`),
    k.field('同时选择 version.signed.json 和全部安装包', { type: 'file', multiple: true, disabled: k.s.busy, onChange: e => { picked = [...e.target.files]; k.s.picked = picked.length } }),
    s.sent && h('p', { role: 'status' }, `已上传 ${size(s.sent.done)}，共 ${size(s.sent.total)}`),
    h('div', { class: 'acts' }, [
      k.main('上传并发布', async () => { const v = await d.upload(c, picked); k.s.hand = 0; k.say(`${c.name} 已切换到 ${v}`) }, { disabled: !k.s.picked }),
      k.button('取消', () => { k.s.hand = 0 })
    ])
  ])

  const versions = (k, c) => h('details', [h('summary', `${c.versions.length} 个版本，共 ${size(c.versions.reduce((n, v) => n + v.size, 0))}`), h('ul', c.versions.map(v => h('li', { key: v.id }, [
    h('div', { class: 'what' }, [
      h('b', v.version), h('small', [v.id === c.current ? '当前版本' : v.ready ? '' : '上传未完成', `${stamp(v.at)} ${BY[v.by]}`, size(v.size)].filter(Boolean).join('，')),
      h('div', { class: 'files' }, v.files.flatMap(f => [v.ready && d.link(c, f.name) ? h('a', { href: d.link(c, f.name) }, f.name) : h('span', f.name), h('span', size(f.size)), h('span', s.box.counting ? `${f.times} 次` : '')]))
    ]),
    can() && v.id !== c.current && h('div', { class: 'acts' }, [
      v.ready && c.open && k.sure(`use${v.id}`, '设为当前版本', `将当前版本切换为 ${v.version}`, '设为当前版本', async () => { await d.use(v.id); k.say(`${c.name} 已切换到 ${v.version}`) }),
      k.sure(`drop${v.id}`, '删除', `将删除 ${v.version}，无法恢复`, '删除', async () => { await d.drop(v.id); k.say(`已删除 ${c.name} 的 ${v.version}`) }, { 'aria-label': `删除 ${c.project} 的 ${c.name} ${v.version}` })])
  ])))])

  const row = (k, c) => {
    const now = d.now(c), getting = c.getting
    return h('li', { key: c.id }, [
      h('div', { class: 'what' }, [
        h('b', c.name), h('span', { class: 'version' }, now ? now.version : '暂无版本'),
        h('small', [!c.open && '已停用，无法下载', now && `${ago(now.at)}${BY[now.by]}`, now && size(now.size), now && s.box.counting && `近 30 天 ${c.times} 次`, c.refused > 0 && `因限流拒绝 ${c.refused} 次`].filter(Boolean).join('，')),
        c.skip && h('small', ['已回退，仅自动更新到高于 ', c.skip, ' 的版本 ', can() && k.sure(`skip${c.id}`, '取消跳过', '以后所有新版本都会自动更新', '取消跳过', () => d.forget(c))]),
        getting && h('small', `正在拉取，${size(getting[0])} / ${size(getting[1])}`),
        c.problem && h('small', { class: 'bad' }, `更新失败：${c.problem}`)
      ]),
      can() && h('div', { class: 'acts' }, [
        c.open ? k.sure(`off${c.id}`, '停用', '停用后无法下载，文件保留', '停用', () => d.open(c, false)) : k.main('启用', () => d.open(c, true)),
        c.prints.length > 0 && c.open && k.button('手动上传', () => { Object.assign(k.s, { hand: c.id, picked: 0, form: null }) })
      ]),
      k.s.hand === c.id && uploadBox(k, c),
      c.versions.length > 0 && versions(k, c),
      h('details', [h('summary', '来源'),
        h('p', c.prints.length ? `${FOLLOW[c.follow]}${c.repo ? `：${c.repo}${c.place ? ` 的 ${c.place}` : ''}` : ''}` : '未签名，仅推送'),
        c.prints.length > 0 && h('small', `公钥指纹 ${c.prints.join('、')}`),
        can() && h('div', { class: 'acts' }, [
          k.button('编辑来源和公钥', () => { Object.assign(k.s, { form: { ...EMPTY, project: c.project, name: c.name, follow: c.follow, repo: c.repo, place: c.place, old: true }, hand: 0 }) }),
          k.sure(`gone${c.id}`, '删除', `将删除 ${c.project} 的 ${c.name} 及其全部安装包，无法恢复`, '删除', async () => { await d.remove(c); k.say('渠道已删除') })
        ])])
    ])
  }

  const giving = (k, projects) => {
    const g = k.s.give, channels = projects.find(([p]) => p === g.project)?.[1] || []
    return h('div', { class: 'box' }, [
      h('h3', '创建推送凭据'),
      k.field('软件', { value: g.project, onChange: e => { Object.assign(g, { project: e.target.value, names: [] }) } }, 'select', projects.map(([p]) => h('option', { value: p }, p))),
      h('div', channels.map(c => h('label', { class: 'tick', key: c.id }, [h('input', { type: 'checkbox', checked: g.names.includes(c.name), onChange: e => { g.names = e.target.checked ? [...g.names, c.name] : g.names.filter(n => n !== c.name) } }), h('span', c.name)]))),
      h('div', { class: 'acts' }, [
        k.main('创建', async () => { k.s.token = await d.give(g.project, g.names); k.s.give = null; await d.load() }, { disabled: !g.names.length }),
        k.button('取消', () => { k.s.give = null })
      ])
    ])
  }

  const tokens = (k, projects) => [
    !k.s.give && projects.length > 0 && h('div', { class: 'acts' }, [k.button('创建凭据', () => { k.s.give = { project: projects[0][0], names: [] }; k.s.token = '' })]),
    k.s.give && giving(k, projects),
    k.s.token && h('div', { class: 'box' }, [h('p', '仅显示一次，请保存到项目仓库的 Secrets'), h('code', k.s.token), h('div', { class: 'acts' }, [navigator.clipboard && k.act('复制', async () => { await navigator.clipboard.writeText(k.s.token); k.say('已复制') }), k.button('关闭', () => { k.s.token = '' })])]),
    s.box.tokens.length ? h('ul', s.box.tokens.map(t => k.row(t.id, `${t.project}：${t.names.join('、')}`, `尾号 ${t.tail}，创建于 ${stamp(t.at).slice(0, 10)}，${t.used ? `上次使用：${ago(t.used)}` : '从未使用'}`,
      [k.sure(`tok${t.id}`, '吊销', '吊销后立即无法推送', '吊销', async () => { await d.takeBack(t.id); k.say('凭据已吊销') })]))) : !k.s.give && k.none(projects.length ? '暂无凭据' : '请先添加软件')
  ]

  // 旧版本留几版。总的一直摆着，单个项目的点开才有。会删的先列出来，按了才删
  const keeper = (k, project, close) => {
    const now = d.kept(project), was = project && !now.own ? null : now.versions
    const f = k.s.keep[project] || { versions: was, n: now.versions || 10 }, set = more => { k.s.keep[project] = { ...f, ...more } }
    const pick = (text, versions) => h('button', { type: 'button', disabled: k.s.busy, 'aria-pressed': versions === f.versions || !!versions && !!f.versions, onClick: () => set({ versions }) }, text)
    const count = n => set({ n, versions: n }), fine = !f.versions || Number.isInteger(f.n) && f.n >= 2 && f.n <= 100
    const gone = fine ? d.extra(project, f.versions) : [], dirty = f.versions !== was
    const done = () => { delete k.s.keep[project]; close?.() }
    return h('form', { class: 'box keep', onSubmit: e => { e.preventDefault(); if (fine) k.run(async () => { await d.keep(project, f.versions, gone); done(); k.say(gone.length ? `已保存，删除了 ${gone.length} 个版本` : '已保存') }) } }, [
      h('h3', project ? `${project} 的版本保留` : '版本保留'),
      h('div', { class: 'acts' }, [project && pick('使用全局设置', null), pick('保留全部', 0), pick('仅保留最新版本', f.n || 10)]),
      !!f.versions && h('div', { class: 'acts count' }, [
        h('button', { type: 'button', 'aria-label': '减少一个', disabled: k.s.busy || !(f.n > 2), onClick: () => count(f.n - 1) }, '−'),
        h('input', { type: 'number', inputmode: 'numeric', min: 2, max: 100, required: true, 'aria-label': '保留版本数', value: f.n || '', onInput: e => { const n = Number(e.target.value); set({ n, versions: n || -1 }) } }),
        h('button', { type: 'button', 'aria-label': '增加一个', disabled: k.s.busy || !(f.n < 100), onClick: () => count((f.n || 1) + 1) }, '＋'),
        h('span', '个')]),
      !!f.versions && h('p', h('small', fine ? '按渠道分别计算，包含当前版本。有新版本时自动删除最旧的版本' : '请输入 2 到 100')),
      !project && Object.keys(s.box.keep).length > 1 && h('p', h('small', `${Object.keys(s.box.keep).filter(Boolean).join('、')} 已单独设置，不受此处影响`)),
      dirty && fine && (gone.length ? h('div', [h('p', { class: 'bad' }, `保存后将删除以下 ${gone.length} 个版本，共 ${size(gone.reduce((n, x) => n + x.v.size, 0))}，无法恢复：`), h('ul', { class: 'gone' }, gone.map(({ c, v }) => h('li', { key: v.id }, `${c.project} 的 ${c.name} ${v.version}，${size(v.size)}`)))]) : h('p', '没有需要删除的版本')),
      (dirty || close) && h('div', { class: 'acts' }, [dirty && h('button', { class: 'main', disabled: k.s.busy || !fine }, gone.length ? `保存并删除 ${gone.length} 个版本` : '保存'), k.button('取消', done)])
    ])
  }
  const said = project => { const { versions, own } = d.kept(project); return own ? versions ? `保留 ${versions} 个版本` : '保留全部版本' : '版本保留' }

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
          h('small', channels.length ? channels.map(c => `${c.name} ${d.now(c)?.version || '暂无版本'}${c.open ? '' : '，已停用'}`).join('；') : '暂无渠道'),
          wrong > 0 && h('small', { class: 'bad' }, `${wrong} 个渠道更新失败`)
        ]),
        more.map(({ plugin, value }) => { const text = badge(value, name); return text ? h('span', { class: 'badge', key: plugin }, `${value.title} ${text}`) : null })
      ])
    ])
  }

  const list = (k, more) => {
    const apps = d.apps(more.map(({ value }) => [ask(() => value.apps?.(), [])].flat().filter(x => x && typeof x === 'string')))
    return [
      h('p', [`已用 ${size(s.box.used)}，剩余 ${size(s.box.left)}`, h('br'), h('small', '空间不足时不再接收新版本')]),
      can() && keeper(k, ''),
      can() && !k.s.form && h('div', { class: 'acts' }, [
        k.button('添加软件', () => { k.s.form = { ...EMPTY } }, { class: 'main' }),
        s.box.channels.length > 0 && k.act('检查更新', async () => { await d.fetch(); k.say('正在检查，有新版本会自动更新') })
      ]),
      k.s.form && source(k),
      apps.length ? h('ul', { class: 'apps' }, apps.map(x => app(k, x, more))) : !k.s.form && k.none('暂无软件')
    ]
  }

  const packs = (k, name, channels) => [
    can() && !k.s.form && h('div', { class: 'acts' }, [
      k.button('添加渠道', () => { Object.assign(k.s, { form: { ...EMPTY, project: name }, hand: 0 }) }),
      channels.length > 0 && k.button(said(name), () => { k.s.keeping = !k.s.keeping; delete k.s.keep[name] }, { 'aria-label': `${name}：${said(name)}`, 'aria-expanded': k.s.keeping })
    ]),
    k.s.keeping && can() && channels.length > 0 && keeper(k, name, () => { k.s.keeping = false }),
    k.s.form && source(k),
    channels.length ? h('ul', channels.map(c => row(k, c))) : !k.s.form && k.none('暂无渠道')
  ]

  const one = (k, name, more) => {
    const part = more.find(x => x.plugin === k.s.part)
    return [
      h('h3', { key: name, class: 'app' }, [h('span', { tabindex: -1, ...land(true) }, name), k.button('全部软件', () => go(k, ''))]),
      more.length > 0 && k.tabs(part ? part.plugin : '', [['', '版本'], ...more.map(({ plugin, value }) => [plugin, [value.title, badge(value, name)].filter(Boolean).join(' ')])], to => { k.say(''); go(k, name, to) }),
      part ? h(Part, { key: `${part.plugin} ${name}`, of: part.value.component, app: name }) : packs(k, name, d.projects().find(([p]) => p === name)?.[1] || [])
    ]
  }

  return page('downloads', '软件下载', {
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
export default (host, parts = () => []) => downloadsPlugin({ blocks: [{ id: 'all', path: '/downloads', title: '软件下载', perm: 'downloads:read', component: createPage(host, parts), fits: ['page'] }] })
