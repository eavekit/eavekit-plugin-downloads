<img src="docs/banner.svg" width="100%" alt="软件下载：安装包放在自己的网站上，下得快，换得稳">

# 软件下载

在自己的网站上分发软件安装包，支持自动获取新版本、手动上传和回退。项目发版时推送，签名验证通过后才公开。

## 做什么

- 项目发版后把安装包推过来，签名和校验值都对才公开，断了接着传
- 每个项目、每个渠道看得到对外的是哪一版、占多少、下了多少次
- 要退回，在旧版本上点“设为当前版本”就行，退回以后不会又被旧的顶上来
- 推不了的时候，在页面上手动上传；也能让服务器自己从 GitHub 或镜像拉
- 换来源、换公钥、发凭据、换版都要先验明正身，光改得了数据库也换不了来源
- 给软件一份线路清单：GitHub、npm、PyPI 这些来源各有哪些镜像，在页面上增删改、测快慢，改了马上生效
- 旧版本默认全部保留。想只留几个，在页面最上面的“版本保留”改，单个软件也能单独定，会删哪几版先列出来
- 每个软件一页。别的插件也能在那一页放一栏，例如用户交来的东西
- 网站忙的时候，软件自己改从 GitHub 下，不用管

不做的：下载不经过后台，由网页服务直接发，限速和人数也归它管。不替软件签名，不收私钥。

## 安装和开关

```bash
pip install vendor/*.whl
```

```python
kit = Kit(Site(), [Downloads()])
```

1. 站点的 `data_dir("downloads")` 指到网页服务读得到的地方。里面的 `dl/` 对外，`off/` 是关着的渠道，`tmp/` 是没传完的，后两个不要对外。
2. 网页服务把 `/dl/` 指到 `dl/`，超过人数回 429。清单（`.json`、`.txt`）不要缓存，也不要算进人数。
3. 站点给大请求留 3 MB 以上：`kit.large_bodies` 里的两个地址一段最多 2 MB。
4. 填上 `downloads_url`，页面上才有链接。
5. 在“软件”页点“添加软件”，再到“推送凭据”点“创建凭据”，照下面接上项目。

需要协议 0.1，数据库用 SQLite、PostgreSQL、MySQL、MariaDB 都行，不用参数。开几个进程都行，要看得到同一个 `data_dir`。

不要它：从清单里去掉，重启。已经公开的文件还在，网页服务照样发。

页面用现成的：`import downloads from 'eavekit-downloads-web/page.js'`，把 `downloads(host)` 放进 `createKit` 的 `plugins`。

别的插件想在一个软件的页里放一栏，往自己的 `slots` 里写 `'downloads.app'`，站点把它们传进来：`downloads(host, () => kit.slot('downloads.app'))`。不传就只有版本。一栏是：

| 写什么 | 说明 |
|---|---|
| `title` | 标签上的字 |
| `component` | 一个固定的组件，软件名用属性 `app` 传，就是渠道的 `project` |
| `can()` | 可以不写。是假的就不放这一栏 |
| `apps()` | 可以不写。返回一串软件名，还没有渠道的软件也会列出来 |
| `badge(app)` | 可以不写。标签和列表上的小字，例如没看的有几条 |

三个函数每次画页面都会问，要马上返回。哪个出错都只当没写，组件画不出来时只坏那一栏。

### 项目怎么接

把 [tools/sign.py](tools/sign.py) 和 [tools/push.py](tools/push.py) 抄进项目。它们只用 Python 自带的库和 openssl，在 GitHub Actions 和自己的电脑上都能跑。发版时先签名，再推：

```bash
SIGNING_KEY="$(cat key.pem)" python3 sign.py --channel release --version 1.2.0 dist/
DOWNLOADS_TOKEN=dl_... python3 push.py --to https://admin.example.com/v1 --channel release dist/
```

`version.signed.json` 是 `{"schema": 1, "payload": 清单原文的 base64, "signature": 签名的 base64}`。签名用 ECDSA P-256 和 SHA-256，是 r、s 各 32 字节接在一起，和浏览器的 WebCrypto 一样。清单里要有：

```json
{"channel": "release", "version": "1.2.0", "files": {"android": {"name": "app-1.2.0.apk", "size": 1048576, "sha256": "…"}}}
```

别的键随便加，原样发出去。误推了一个很大的版本号，先退回，再点“取消跳过”。文件名里要带版本号，同一个名字不能换内容。版本号按数字比大小，只往新的换。

没有签名的小文件，例如配置和预设，加渠道时不填公钥，只收推送，只收 `.json` 和 `.txt`，一个最多 4 MB，软件要把它当成不可信的内容读：

```bash
python3 push.py --to https://admin.example.com/v1 --channel presets folder/ --files snapshot/presets-0.3.0.json
```

软件从 `下载目录/项目/渠道/version.signed.json` 看有没有新版，自己验签名、核对校验值。连不上、404 或 429 就改从 GitHub 下。

### 线路清单

`下载目录/lines.json` 写着每个来源的原地址和镜像，软件更新时来读，自己挑最快的。来源是文件原本在哪，镜像替它转一手。自己的网站是单独的来源，没有镜像。

```json
{"schema": 1, "version": 3, "updated": "2026-12-25T00:00:00Z",
 "sources": [{"id": "pypi", "name": "PyPI", "bases": {"index": "https://pypi.org/simple/"},
              "mirrors": [{"id": "mirror.example", "name": "例子", "urls": {"index": "https://mirror.example/pypi/simple/{path}"}}]}],
 "probe": {"bytes": 262144, "timeout_ms": 5000}}
```

`{url}` 换成整个原地址，`{path}` 换成原地址去掉 `bases` 里那段以后剩下的。一个来源可以有几种类型，镜像支持哪种就写哪种。停用的不写出来。`version` 每改一次加一。自带的来源和镜像在 `sources.json`，在页面上改过以后就以改过的为准。

清单不签名：它只说从哪下，内容由软件自己核对。签它就得把私钥放在服务器上，能改清单的人也就拿得到私钥，多不出保护。

页面上能测快慢。从服务器测的，代表服务器的网络；“从本设备测试”另开一页，关在沙盒里，用浏览器自己的网络测，碰不到后台。不让浏览器读内容的网站，只看得到下完用了多久。

Python 的项目把 [tools/lines.py](tools/lines.py) 抄进去就能用，规格写在 [tools/lines.md](tools/lines.md)，别的语言照它写，拿 [tools/lines_cases.json](tools/lines_cases.json) 对一遍。软件里要内置一份，发版前换成最新的：

```bash
python3 lines.py --from https://www.example.com/dl/lines.json 内置的那份.json
```

## 依赖

- 必须有的：`storage`，放安装包；`step_up`，换来源、换版之前重新验证。
- 有就用的：`vault`，给来源和公钥盖印记，数据库被改了马上停下来并告诉站长，建议装上安全防护插件；`people`，来源改了、发了凭据时给能管的人发通知。
- 给别人用的：`downloads.publish`，给网盘这样的插件把挑好的文件交过来。`offer(db, 渠道编号, version.signed.json 的内容)` 返回 `{id, version, files}`，`put(db, id, sha256, 从哪开始, 内容)` 返回收了多少。只能交，换上要站长自己点。
- 往 `monitor.checks` 放了：签名不对、内容对不上、来源被改过、少了文件，马上报；拉不下来，过一天才报；以前能用的镜像连着三天不通，或者连着三天内容不对；安装包快放满了，马上报；访问日志读不到。
- 会连的外部服务：只有选了拉取的渠道，会连 `github.com`、`raw.githubusercontent.com` 和 `downloads_mirrors` 里的镜像，连不上就停在现在这一版。镜像给的东西也要过签名，改不了内容。线路清单里开着的镜像，每 6 小时拿一个公开的文件各下一小段试试，不想连就停用。
- 被仓库外面直接用到的：`tools/sign.py`、`tools/push.py`、`tools/lines.py`、`tools/lines_cases.json`。

## 设置

| 键 | 名字 | 默认 | 说明 |
|---|---|---|---|
| `downloads_url` | 下载地址 | 空 | 例如 `https://www.example.com/dl`，用于生成页面上的链接，数下载次数也按它的路径 |
| `downloads_space` | 总容量上限 | 2048 | 单位 MB，100 到 102400，达到上限后不再接收新版本，不会删除旧版本，快满时告警。磁盘剩不到 1 GB 时也不收 |
| `downloads_mirrors` | 拉取镜像 | 空 | 服务器自己拉的时候用，和线路清单不相干。几个用逗号隔开，写在 GitHub 地址前面的那种。先走镜像，最后直接连。改它要重新验证 |
| `downloads_log` | 访问日志 | 空 | nginx 的 `combined` 格式，后面多几栏也行。留空则不统计下载次数 |

旧版本留几个不在设置里，在“软件”页最上面的“版本保留”改，单个软件在它自己那一页定。没定过就全部留着。

## 权限

| 键 | 能做什么 | 建议给谁 |
|---|---|---|
| `downloads:read` | 查看当前版本和下载次数 | 管理员 |
| `downloads:manage` | 管理软件、版本和渠道，创建凭据 | 站长 |

## 接口

| 接口 | 谁能调 | 做什么 |
|---|---|---|
| `GET /downloads` | `downloads:read` | 每个渠道对外的是哪一版、留着哪些、下了多少次，有哪些凭据 |
| `POST /downloads/channels` | `downloads:manage`，要重新验证 | 加一个渠道，已经有的就换来源和公钥 |
| `POST /downloads/channels/{id}/switch` | `downloads:manage` | `open` 是对外开着还是关着 |
| `POST /downloads/channels/{id}/forget` | `downloads:manage` | 退回时跳过的那个版本不算了，以后比现在新的就换 |
| `POST /downloads/channels/{id}/remove` | `downloads:manage`，要重新验证 | 删掉渠道和安装包 |
| `POST /downloads/channels/{id}/offer` | `downloads:manage`，要重新验证 | 手动换一版，先交清单，返回要传哪些 |
| `POST /downloads/parts` | `downloads:manage` | 手动传一段，内容是 base64 |
| `POST /downloads/versions/{id}/use` | `downloads:manage`，要重新验证 | 对外换成这一版，也用来退回 |
| `POST /downloads/fetch` | `downloads:manage` | 马上去看有没有新的 |
| `POST /downloads/lines` | `downloads:manage`，要重新验证 | 换线路清单，要带上改之前看到的 `version` |
| `POST /downloads/lines/test` | `downloads:manage` | 从服务器试一条线路，只连外面的 https，内网的不连 |
| `GET /downloads/lines/here` | `downloads:manage` | 一张网页，用浏览器自己的网络测全部线路 |
| `POST /downloads/keep` | `downloads:manage`，要删东西时要重新验证 | 定旧版本留几版，马上清掉多出来的。`project` 空着是总的；`versions` 是每个渠道留几版，0 全部留着，空着照总的；`gone` 是给站长看过、会删的那几版的编号，实际要删的比它多就回 409，什么都不改 |
| `POST /downloads/versions/{id}/remove` | `downloads:manage`，要重新验证 | 删掉留着的一版，对外的那一版删不了 |
| `POST /downloads/tokens` | `downloads:manage`，要重新验证 | 发一把推送凭据，全文只返回这一次 |
| `POST /downloads/tokens/{id}/remove` | `downloads:manage` | 作废一把凭据 |
| `POST /downloads/push` | 推送凭据 | 推一版，先交清单，返回要传哪些。已经有了、比现在旧的，`id` 是 0 |
| `POST /downloads/push/part` | 推送凭据 | 传一段，请求体就是文件内容，最多 2 MB |
| `POST /downloads/push/have` | 推送凭据 | 问一个文件收了多少，断了从那里接着传 |
| `POST /downloads/push/{id}/done` | 推送凭据 | 都到了，核对后公开 |

凭据放在请求头 `Authorization: Bearer` 里。一把只管一个项目里写明的那几个渠道，只能推，不能看、不能退回、不能换来源。有签名的渠道，凭据漏了也发不出假的安装包。没有签名的渠道没有这层保护，只是放不了安装包，漏了马上作废。

## 数据表

| 表 | 存什么 | 有没有个人信息 |
|---|---|---|
| `downloads_channel` | 每个渠道的来源、公钥和印记，对外的是哪一版 | 没有 |
| `downloads_version` | 留着的每一版的清单和文件名单 | 没有 |
| `downloads_keep` | 旧版本留几版，总的和单独定过的项目 | 没有 |
| `downloads_token` | 推送凭据的哈希和末四位，管哪些渠道 | 没有 |
| `downloads_count` | 每天每个文件发了多少字节、几次因为太忙没让下，留两年 | 没有，不记是谁下的 |
| `downloads_line` | 改过的线路清单，和每个镜像上次试的结果 | 没有 |
| `downloads_mark` | 访问日志读到哪了 | 没有 |

下载次数是发出去的字节除以文件大小。分几段下、下到一半断了都算得对，所以是“相当于下完了几次”。

## 停用和移除

去掉插件后，表和文件都在，网页服务照样发已经公开的那一版。重新装上接着用。备份只有表，安装包不在里面：换服务器以后，每个渠道再推一次。

不再要了，先在页面上删掉每个渠道，再删这七张表和 `data_dir("downloads")`。

## 升级记录

### 0.4.1

页面、设置和报错的文字统一成常用说法，例如“看有没有新版”改成“检查更新”，“手动换”改成“手动上传”，“作废”改成“吊销”。

接口和表都没变，没有升级步骤，能直接退回 0.4.0。

### 0.4.0

- “软件下载”页改叫“软件”，每个软件一页，线路、推送凭据和它并列。地址还是 `/downloads`
- 别的插件能在一个软件的页里放一栏，站点用第二个参数传，不传就没有

后端、接口和表都没变，没有升级步骤，能直接退回 0.3.1。

### 0.3.1

MySQL、MariaDB 也能用了，以前建不了表。别的没有变。

要框架 0.1.25。没有升级步骤，能直接退回 0.3.0。

### 0.3.0

- 旧版本留几版直接在“下载”页最上面改，每个项目可以单独定。会删哪几版先列出来，按了才删，也能单独删掉一版
- 去掉了 `downloads_clean`、`downloads_keep` 两个设置和 `POST /downloads/tidy`，换成 `POST /downloads/keep`，多一张表 `downloads_keep`，升级时自动建。写在站点配置文件里的要先删掉
- 升级后从“全部留着”开始。以前打开过自动清理的，在页面上重新定一次

要退回 0.2.0，直接换回去就行，会照 0.2.0 那时的设置清理。

### 0.2.0

- 加了线路清单，多一张表 `downloads_line`，升级时自动建
- 旧版本改成默认全部留着，以前是只留 2 版。想照旧，打开 `downloads_clean`，把 `downloads_keep` 改成 2
- 前端换成 `blocks`，`downloadsPlugin({ menus })` 改成 `downloadsPlugin({ blocks })`，页面和地址不变。带上市场里的两张截图
- 页面上的时间按站点设的时区写（`host.zone`），站点没说就按设备的

要框架 0.1.23。要退回 0.1.0，框架一起退到 0.1.22，升级前没自动清理过的旧版，退回后会按 2 版清掉。

### 0.1.0

第一版，没有升级步骤。

## 动手改

```bash
pip install vendor/*.whl
pip install --find-links vendor -e '.[dev]'
pytest && (cd web && node --test)
```

换成 PostgreSQL、MySQL 或 MariaDB 再测一遍。会清空那个库，只能指向专门测试用的空库：

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://用户:密码@127.0.0.1/空库 pytest
```

[怎么测](https://github.com/eavekit/eavekit/blob/main/docs/test-a-plugin.md) · [怎么发版](https://github.com/eavekit/eavekit/blob/main/docs/release.md)

许可证：[Apache-2.0](LICENSE)。
