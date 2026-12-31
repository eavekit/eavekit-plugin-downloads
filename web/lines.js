// 线路那一栏：每个来源的原地址和镜像。改一处存一次，存完马上对外
import { h } from 'vue'
import { size } from './index.js'
import { ago, hint } from './parts.js'

export const LINES = { source: null, mirror: null, testing: {}, left: 0 }
const move = (list, i, by) => { const [one] = list.splice(i, 1); list.splice(i + by, 0, one) }
const host = url => /^https:\/\/([^/]+)/.exec(url)?.[1] || ''
const whole = url => url && !/\{(url|path)\}$/.test(url) ? `${url.replace(/\/*$/, '/')}{url}` : url

const said = (got, kind) => got === 'on' ? h('small', '测试中') : !got ? h('small', '未测试')
  : got.wrong ? h('small', { class: 'bad' }, `${got.wrong}，${ago(got.at)}测试`)
  : h('small', [h('span', { class: 'good' }, `${size(got.speed)}/s`), `，${got.ms} 毫秒响应${kind?.sha256 ? '' : '，内容可变，未校验'}，${ago(got.at)}测试`])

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
    h('span', name(kind)), h('code', m ? m.urls[kind] : o.kinds[kind].base), o.kinds[kind].sample ? said(L.testing[key(o, m, kind)] || box.checks[key(o, m, kind)], o.kinds[kind]) : h('small', '未设置测试文件，无法测试')])))

  const steps = (list, i, put) => [
    k.button('上移', () => k.run(() => save(next => move(put(next), i, -1), '顺序已更新')), { disabled: !i, 'aria-label': `${list[i].name} 上移` }),
    k.button('下移', () => k.run(() => save(next => move(put(next), i, 1), '顺序已更新')), { disabled: i === list.length - 1, 'aria-label': `${list[i].name} 下移` })]
  const flip = (one, find) => k.act(one.open ? '停用' : '启用', () => save(next => { find(next).open = !one.open }, one.open ? `已停用 ${one.name}` : `已启用 ${one.name}`))

  const mirrorForm = (o, m) => {
    const f = L.mirror, at = list => list.findIndex(x => x.id === f.id), kinds = Object.keys(o.kinds)
    const put = () => ({ id: f.id || host(Object.values(f.urls).find(Boolean) || ''), name: f.name.trim() || host(Object.values(f.urls).find(Boolean) || ''), open: f.open, urls: Object.fromEntries(kinds.map(kind => [kind, whole((f.urls[kind] || '').trim())]).filter(([, url]) => url)) })
    return h('form', { class: 'box', onSubmit: e => { e.preventDefault(); k.run(() => save(next => { const { mirrors } = next.find(x => x.id === o.id); if (m) mirrors[at(mirrors)] = put(); else mirrors.push(put()) }, '已保存并生效', f.version)) } }, [
      h('h3', m ? `编辑 ${m.name}` : `为 ${o.name} 添加镜像`),
      k.field('名称', { value: f.name, maxlength: 40, placeholder: '留空则使用域名', onInput: e => { f.name = e.target.value } }),
      kinds.map(kind => h('div', { key: kind }, [
        k.field(`${name(kind)}的地址${kinds.length > 1 ? '（不支持则留空）' : ''}`, { value: f.urls[kind] || '', placeholder: 'https://镜像的域名/{url}', onInput: e => { f.urls[kind] = e.target.value; delete f.got[kind] } }),
        f.got[kind] && h('p', said(f.got[kind], o.kinds[kind]))])),
      h('p', h('small', '{url} 表示完整的原地址，{path} 表示原地址的路径部分')),
      h('div', { class: 'acts' }, [
        k.act('测试', async () => { for (const [kind, url] of Object.entries(put().urls)) if (o.kinds[kind].sample) { f.got[kind] = 'on'; try { f.got[kind] = await d.test(o.kinds[kind], url) } catch (e) { delete f.got[kind]; throw e } } }),
        h('button', { class: 'main', disabled: k.s.busy }, '保存'), k.button('取消', () => { L.mirror = null }),
        m && k.sure(`mirror ${o.id} ${f.id}`, '删除', `将删除 ${m.name}，无法恢复`, '删除', () => save(next => { const { mirrors } = next.find(x => x.id === o.id); mirrors.splice(at(mirrors), 1) }, '已删除', f.version))])
    ])
  }

  const sourceForm = (o, i) => {
    const f = L.source, set = (one, what) => ({ value: one[what], onInput: e => { one[what] = e.target.value; one.sha256 = ''; delete one.got } })
    const put = () => ({ id: f.id, name: f.name.trim(), open: f.open, mirrors: f.mirrors, kinds: Object.fromEntries(f.kinds.map(({ kind, base, sample, sha256 }) => [kind, { base: base.trim(), sample: sample.trim(), sha256 }])) })
    return h('form', { class: 'box', onSubmit: e => { e.preventDefault(); k.run(() => save(next => { const i = next.findIndex(x => x.id === f.old); if (i < 0) next.push(put()); else next[i] = put() }, '已保存并生效', f.version)) } }, [
      h('h3', o ? `编辑 ${o.name}` : '添加来源'),
      o && h('div', { class: 'acts' }, [...steps(all, i, next => next), flip(o, next => next.find(x => x.id === o.id))]),
      h('div', { class: 'two' }, [k.field('名称', { value: f.name, required: true, maxlength: 40, onInput: e => { f.name = e.target.value } }), !f.old && k.field('标识', { title: '只能使用小写字母、数字和横线', value: f.id, required: true, pattern: '[a-z0-9][a-z0-9\\-]*', placeholder: 'pypi', onInput: e => { f.id = e.target.value } })]),
      !f.old && hint('标识供软件识别，创建后不能更改'),
      f.old !== 'site' && f.kinds.map((one, i) => h('fieldset', { key: i }, [
        k.field('类型标识', { value: one.kind, required: true, disabled: one.old, pattern: '[a-z][a-z0-9\\-]*', placeholder: 'file', onInput: e => { one.kind = e.target.value } }),
        k.field('原地址', { ...set(one, 'base'), required: true, placeholder: 'https://pypi.org/simple/' }), hint('以 / 结尾'),
        k.field('测试文件', set(one, 'sample')), hint('选择内容固定的文件，建议 256 KB 以上'),
        one.got && h('p', said(one.got, one)),
        h('div', { class: 'acts' }, [k.act('测试直连并记录校验值', async () => { one.got = await d.test({ base: one.base.trim(), sample: one.sample.trim(), sha256: '' }); if (!one.got.wrong) one.sha256 = one.got.sha256 }, { disabled: !one.sample }), f.kinds.length > 1 && !one.old && k.button('移除此类型', () => { f.kinds.splice(i, 1) })])])),
      h('div', { class: 'acts' }, [
        f.old !== 'site' && f.kinds.length < 6 && k.button('添加类型', () => { f.kinds.push({ kind: '', base: '', sample: '', sha256: '' }) }),
        h('button', { class: 'main', disabled: k.s.busy }, '保存'), k.button('取消', () => { L.source = null }),
        f.old && f.old !== 'site' && k.sure(`source ${f.old}`, '删除', `将删除 ${f.name} 及其镜像，无法恢复`, '删除', () => save(next => { next.splice(next.findIndex(x => x.id === f.old), 1) }, '已删除', f.version))])
    ])
  }

  return [
    h('p', ['清单版本 ', String(box.version), s.box.url && ['，', h('a', { href: `${s.box.url}/lines.json`, target: '_blank', rel: 'noreferrer' }, '查看线上清单')]]),
    can && h('div', { class: 'acts' }, [
      k.act(L.left ? `测试中，剩余 ${L.left} 条` : '从服务器测试全部', () => run(all.filter(o => o.open).flatMap(o => [null, ...o.mirrors.filter(m => m.open)].flatMap(m => jobs(o, m))))),
      h('a', { class: 'button', href: s.here, target: '_blank', rel: 'noreferrer' }, '从本设备测试'),
      k.button('添加来源', () => { L.mirror = null; L.source = { version: box.version, old: '', id: '', name: '', open: true, mirrors: [], kinds: [{ kind: 'file', base: '', sample: '', sha256: '' }] } })]),
    h('p', h('small', '以下速度由服务器测得，与本设备和用户设备上的结果可能不同。软件会自行测速并选择最快的线路。')),
    L.source && !L.source.old && sourceForm(),
    all.map((o, i) => h('section', { key: o.id, class: o.open ? '' : 'off' }, [
      h('h3', [h('span', [o.name, !o.open && '（已停用）']), can && h('div', { class: 'acts' }, [
        k.button('编辑', () => { L.mirror = null; L.source = { ...JSON.parse(JSON.stringify(o)), version: box.version, old: o.id, kinds: Object.entries(o.kinds).map(([kind, x]) => ({ ...x, kind, old: true })) } }, { 'aria-label': `编辑 ${o.name}` })])]),
      L.source?.old === o.id && sourceForm(o, i),
      o.id === 'site' ? h('p', h('small', '自己的网站，仅提供自己的软件，无镜像')) : h('ul', [
        h('li', { key: '' }, [h('div', { class: 'what' }, [h('b', '直连'), results(o)]), can && h('div', { class: 'acts' }, [k.act('测试', () => run(jobs(o)), { 'aria-label': `测试 ${o.name} 直连` })])]),
        o.mirrors.map((m, j) => h('li', { key: m.id, class: m.open ? '' : 'off' }, [
          h('div', { class: 'what' }, [h('b', m.name), !m.open && h('span', { class: 'version' }, '已停用'), results(o, m)]),
          can && h('div', { class: 'acts' }, [k.act('测试', () => run(jobs(o, m)), { 'aria-label': `测试 ${o.name} 的 ${m.name}` }), ...steps(o.mirrors, j, next => next.find(x => x.id === o.id).mirrors), flip(m, next => next.find(x => x.id === o.id).mirrors.find(x => x.id === m.id)),
            k.button('编辑', () => { L.source = null; L.mirror = { ...JSON.parse(JSON.stringify(m)), version: box.version, of: o.id, got: {} } }, { 'aria-label': `编辑 ${m.name}` })]),
          L.mirror?.of === o.id && L.mirror.id === m.id && mirrorForm(o, m)]))]),
      can && o.id !== 'site' && (L.mirror?.of === o.id && !L.mirror.id ? mirrorForm(o) : h('div', { class: 'acts' }, [k.button('添加镜像', () => { L.source = null; L.mirror = { version: box.version, of: o.id, id: '', name: '', open: true, urls: {}, got: {} } }, { 'aria-label': `为 ${o.name} 添加镜像` })]))
    ]))
  ]
}
