// 软件下载的前端：只有逻辑，页面由站点写。界面上的几块由站点传进来
import { definePlugin } from 'eavekit-web'
import { words } from './text.js'

export const downloadsPlugin = ({ blocks = [] } = {}) => definePlugin({ name: 'downloads', protocol: '0.1', blocks })

const PIECE = 1 << 20 // 一段 1 MB，断了最多重传这么多
const base64 = bytes => { let s = ''; for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode(...bytes.subarray(i, i + 8192)); return btoa(s) }

export const size = n => n < 1024 ? `${n} B` : n < 1 << 20 ? `${Math.round(n / 1024)} KB` : `${(n < 1 << 30 ? n / (1 << 20) : n / (1 << 30)).toFixed(1).replace('.0', '')} ${n < 1 << 30 ? 'MB' : 'GB'}`

// 用 Vue 的站点把 reactive 传进来，s 变了页面就跟着变。host.api 见协议第 10 节
export const createDownloads = (host, { reactive = x => x } = {}) => {
  const { api } = host, t = words(host)
  const s = reactive({ box: null, sent: null, here: '/downloads/lines/here' })
  const post = async (path, body) => { s.box = await api.post('/downloads' + path, body) }
  /** 按项目分开：[[项目, 渠道们]] */
  const projects = () => { const out = new Map(); for (const c of s.box?.channels || []) out.set(c.project, [...out.get(c.project) || [], c]); return [...out] }
  return {
    s,
    /** 线路清单整份存。改的人先 lines() 拿一份能随便改的，version 是开始改的时候看到的那一版，别处先改过就回 409 */
    lines: () => JSON.parse(JSON.stringify(s.box.lines.sources)),
    saveLines: (sources, version = s.box.lines.version) => post('/lines', { version, sources }),
    /** 从服务器试一条。mirror 空着是直连，key 写了就记下来 */
    test: (kind, mirror = '', key = '') => api.post('/downloads/lines/test', { ...kind, mirror, key }),
    /** 旧版本留几版。project 空着是总的，versions 是 0 全部留着、null 照总的。gone 是给站长看过、会删的那几版，实际要删的比它多，后端回 409 */
    keep: (project, versions, gone = []) => post('/keep', { project, versions, gone: gone.map(x => x.v.id) }),
    /** 一个项目现在留几版，单独定过没有 */
    kept: project => ({ versions: s.box.keep[project] ?? s.box.keep[''], own: project !== '' && project in s.box.keep }),
    /** 改成留 versions 版会删掉哪些：除了对外的，每个渠道只留最新的 versions - 1 版。改总的，单独定过的项目不动 */
    extra: (project, versions) => {
      const most = versions ?? s.box.keep['']
      return !most ? [] : s.box.channels.filter(c => project ? c.project === project : !(c.project in s.box.keep))
        .flatMap(c => c.versions.filter(v => v.ready && v.id !== c.current).slice(most - 1).map(v => ({ c, v })))
    },
    drop: id => post(`/versions/${id}/remove`),
    load: async () => { s.box = await api.get('/downloads') },
    projects,
    /** 有哪些软件：[[名字, 渠道们]]。more 是别的插件里的几串名字，和这里同名的算一个，这里没有的排在后面 */
    apps: (more = []) => { const mine = projects(), known = mine.map(([p]) => p); return [...mine, ...[...new Set(more.flat())].filter(p => !known.includes(p)).map(p => [p, []])] },
    now: c => c.versions.find(v => v.id === c.current),
    link: (c, name = '') => s.box.url && c.open ? `${s.box.url}/${c.project}/${c.name}/${name.split('/').map(encodeURIComponent).join('/')}` : '',
    save: source => post('/channels', source),
    fetch: () => api.post('/downloads/fetch'),
    open: (c, open) => post(`/channels/${c.id}/switch`, { open }),
    forget: c => post(`/channels/${c.id}/forget`),
    remove: c => post(`/channels/${c.id}/remove`),
    use: id => post(`/versions/${id}/use`),
    give: async (project, names) => (await api.post('/downloads/tokens', { project, names })).token,
    takeBack: id => post(`/tokens/${id}/remove`),
    /** 手动换一版。files 是选中的文件，里面要有 version.signed.json。断了再来一次，会接着传 */
    async upload(c, files) {
      const all = new Map([...files].map(f => [f.name, f])), signed = all.get('version.signed.json')
      if (!signed) throw new Error(t('pick.signed'))
      const got = await api.post(`/downloads/channels/${c.id}/offer`, { signed: await signed.text() })
      const lost = got.files.filter(f => f.have < f.size && all.get(f.name)?.size !== f.size)
      if (lost.length) throw new Error(t('pick.lost', { names: lost.map(f => f.name) }))
      const total = got.files.reduce((n, f) => n + f.size, 0)
      s.sent = { done: got.files.reduce((n, f) => n + f.have, 0), total }
      try {
        for (const f of got.files) {
          for (let at = f.have; at < f.size;) {
            const part = new Uint8Array(await all.get(f.name).slice(at, at + PIECE).arrayBuffer())
            const { have } = await api.post('/downloads/parts', { id: got.id, sha256: f.sha256, at, data: base64(part) })
            s.sent.done += have - at
            at = have
          }
        }
        await post(`/versions/${got.id}/use`)
        return got.version
      } finally { s.sent = null }
    }
  }
}
