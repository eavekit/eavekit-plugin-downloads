// 软件下载的前端：只有逻辑，页面由站点写。菜单由站点传进来
export const downloadsPlugin = ({ menus = [] } = {}) => ({ name: 'downloads', protocol: '0.1', requires: [], menus })

const PIECE = 1 << 20 // 一段 1 MB，断了最多重传这么多
const base64 = bytes => { let s = ''; for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode(...bytes.subarray(i, i + 8192)); return btoa(s) }

export const size = n => n < 1024 ? `${n} B` : n < 1 << 20 ? `${Math.round(n / 1024)} KB` : n < 1 << 30 ? `${(n / (1 << 20)).toFixed(1)} MB` : `${(n / (1 << 30)).toFixed(1)} GB`

// 用 Vue 的站点把 reactive 传进来，s 变了页面就跟着变。host.api 见协议第 10 节
export const createDownloads = ({ api }, { reactive = x => x } = {}) => {
  const s = reactive({ box: null, sent: null })
  const post = async (path, body) => { s.box = await api.post('/downloads' + path, body) }
  return {
    s,
    load: async () => { s.box = await api.get('/downloads') },
    /** 按项目分开：[[项目, 渠道们]] */
    projects: () => { const out = new Map(); for (const c of s.box?.channels || []) out.set(c.project, [...out.get(c.project) || [], c]); return [...out] },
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
      if (!signed) throw new Error('要一起选上 version.signed.json')
      const got = await api.post(`/downloads/channels/${c.id}/offer`, { signed: await signed.text() })
      const lost = got.files.filter(f => f.have < f.size && all.get(f.name)?.size !== f.size)
      if (lost.length) throw new Error(`还要选上 ${lost.map(f => f.name).join('、')}，大小要和清单里一样`)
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
