// 现成的软件下载页，在后台安装时由插件管理加载。站点也可以不用它，照 index.js 自己写
import { h, reactive } from 'vue'
import { definePlugin } from 'eavekit-web'
import { createDownloads, downloadsPlugin, size } from './index.js'
import { ago, page, stamp } from './parts.js'

const BY = { push: '推来的', pull: '拉来的', hand: '手动传的' }
const FOLLOW = { none: '只收推送', latest: '推送，另外拉最新的正式版', branch: '推送，另外拉一个分支' }
const EMPTY = { project: '', name: '', follow: 'none', repo: '', place: '', keys: '' }

export const createPage = host => {
  const d = createDownloads(host, { reactive }), { s } = d, can = () => host.can('downloads:manage')
  let picked = []

  const source = k => {
    const f = k.s.form, put = key => ({ value: f[key], onInput: e => { f[key] = e.target.value } }), old = f.old
    return h('form', { class: 'box', onSubmit: e => {
      e.preventDefault()
      const { old: _, keys, ...rest } = f
      k.run(async () => { await d.save({ ...rest, keys: keys.split(/\n\s*\n/).map(x => x.trim()).filter(Boolean) }); k.s.form = null; k.say(old ? '换好了' : '加上了') })
    } }, [
      h('h3', old ? `${f.project} 的 ${f.name}` : '加一个渠道'),
      !old && h('div', { class: 'two' }, [k.field('项目，小写字母、数字和横线', { ...put('project'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'dawn-tick' }), k.field('渠道', { ...put('name'), required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'release' })]),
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

  const versions = (k, c) => h('details', [h('summary', `留着 ${c.versions.length} 版`), h('ul', c.versions.map(v => h('li', { key: v.id }, [
    h('div', { class: 'what' }, [
      h('b', v.version), h('small', [v.id === c.current ? '对外的是这一版' : v.ready ? '' : '没传完', `${stamp(v.at)} ${BY[v.by]}`, size(v.size)].filter(Boolean).join('，')),
      h('div', { class: 'files' }, v.files.flatMap(f => [v.ready && d.link(c, f.name) ? h('a', { href: d.link(c, f.name) }, f.name) : h('span', f.name), h('span', size(f.size)), h('span', s.box.counting ? `${f.times} 次` : '')]))
    ]),
    can() && v.ready && c.open && v.id !== c.current && h('div', { class: 'acts' }, k.sure(`use${v.id}`, '换成这一版', `对外换成 ${v.version}`, '换', async () => { await d.use(v.id); k.say(`${c.name} 换成 ${v.version} 了`) }))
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
      k.field('项目', { value: g.project, onChange: e => { Object.assign(g, { project: e.target.value, names: [] }) } }, 'select', projects.map(([p]) => h('option', { value: p }, p))),
      h('div', channels.map(c => h('label', { class: 'tick', key: c.id }, [h('input', { type: 'checkbox', checked: g.names.includes(c.name), onChange: e => { g.names = e.target.checked ? [...g.names, c.name] : g.names.filter(n => n !== c.name) } }), h('span', c.name)]))),
      h('div', { class: 'acts' }, [
        k.main('发', async () => { k.s.token = await d.give(g.project, g.names); k.s.give = null; await d.load() }, { disabled: !g.names.length }),
        k.button('取消', () => { k.s.give = null })
      ])
    ])
  }

  const tokens = (k, projects) => [
    h('h3', ['推送凭据', !k.s.give && k.button('发一把', () => { k.s.give = { project: projects[0][0], names: [] }; k.s.token = '' })]),
    k.s.give && giving(k, projects),
    k.s.token && h('div', { class: 'box' }, [h('p', '只显示这一次，存进项目仓库的 Secrets'), h('code', k.s.token), h('div', { class: 'acts' }, [navigator.clipboard && k.act('复制', async () => { await navigator.clipboard.writeText(k.s.token); k.say('复制好了') }), k.button('收起', () => { k.s.token = '' })])]),
    s.box.tokens.length ? h('ul', s.box.tokens.map(t => k.row(t.id, `${t.project}：${t.names.join('、')}`, `末尾 ${t.tail}，${stamp(t.at).slice(0, 10)} 发的，${t.used ? `${ago(t.used)}用过` : '还没用过'}`,
      [k.sure(`tok${t.id}`, '作废', '作废后马上不能推', '作废', async () => { await d.takeBack(t.id); k.say('作废了') })]))) : !k.s.give && k.none('还没有发过')
  ]

  return page('downloads', '软件下载', {
    state: { form: null, hand: 0, picked: 0, give: null, token: '' }, load: () => d.load(), fresh: true, every: 20000,
    view: k => {
      const projects = d.projects()
      return [
        h('p', `占了 ${size(s.box.used)}，最多 ${size(s.box.limit)}`),
        can() && !k.s.form && h('div', { class: 'acts' }, [
          k.button('加一个渠道', () => { Object.assign(k.s, { form: { ...EMPTY }, hand: 0 }) }),
          projects.length > 0 && k.act('看有没有新版', async () => { await d.fetch(); k.say('去看了，有新的会自己换上') })
        ]),
        k.s.form && source(k),
        projects.length ? projects.map(([name, channels]) => h('section', { key: name }, [h('h3', name), h('ul', channels.map(c => row(k, c)))])) : !k.s.form && k.none('还没有软件'),
        can() && projects.length > 0 && tokens(k, projects)
      ]
    }
  })
}

export default host => definePlugin(downloadsPlugin({ menus: [{ path: '/downloads', title: '软件下载', component: createPage(host) }] }))
