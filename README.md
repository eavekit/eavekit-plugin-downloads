<img src="docs/banner.svg" width="100%" alt="软件下载：安装包放在自己的网站上，下得快，换得稳">

# 软件下载

简体中文 | [English](README.en.md)

[![版本](https://img.shields.io/github/v/release/eavekit/eavekit-plugin-downloads?label=%E7%89%88%E6%9C%AC)](https://github.com/eavekit/eavekit-plugin-downloads/releases/latest)
[![测试](https://img.shields.io/github/actions/workflow/status/eavekit/eavekit-plugin-downloads/check.yml?event=pull_request&label=%E6%B5%8B%E8%AF%95)](https://github.com/eavekit/eavekit-plugin-downloads/actions/workflows/check.yml)
[![框架](https://img.shields.io/badge/dynamic/regex?url=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit-plugin-downloads%2Fmain%2Fpyproject.toml&search=eavekit%3E%3D%28%5B0-9.%5D%2B%29&replace=%E2%89%A5%20$1&label=%E6%A1%86%E6%9E%B6&color=blue)](https://github.com/eavekit/eavekit/releases)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit-plugin-downloads%2Fmain%2Fpyproject.toml&label=Python)](https://www.python.org/downloads/)
[![许可证](https://img.shields.io/github/license/eavekit/eavekit-plugin-downloads?label=%E8%AE%B8%E5%8F%AF%E8%AF%81)](LICENSE)

在自己的网站上分发软件安装包，支持自动获取新版本、手动上传和回退。

## 做什么

- 项目发版后推送安装包，签名和校验值都验证通过后才公开，中断后可以续传。
- 查看每个项目、每个渠道当前公开的版本、占用空间和下载次数。
- 在旧版本上点击“设为当前版本”即可回退，回退后不会再被跳过的版本自动替换。
- 无法推送时，可以在页面中手动上传，也可以由服务器从 GitHub 或镜像拉取。
- 更换来源、更换公钥、创建凭据和切换版本都需要重新验证身份；仅修改数据库无法更换来源。
- 为软件提供线路清单，列出 GitHub、npm、PyPI 等来源的镜像。在页面中添加、编辑、删除和测速，修改后立即生效。
- 默认保留全部旧版本。可以在页面顶部的“版本保留”中设置保留数量，也可以为单个软件单独设置，删除前列出将删除的版本。
- 每个软件一个页面，其他插件可以在其中添加一栏，例如用户提交的内容。
- 网站繁忙时，软件自动改从 GitHub 下载。
- 界面支持简体中文和英文。

不支持：由后台传输下载内容。下载由网页服务直接发送，限速和人数也由网页服务控制。本插件不为软件签名，也不接收私钥。

## 安装和开关

需要协议 0.1、框架 0.1.32，支持 SQLite、PostgreSQL、MySQL 和 MariaDB，创建插件时无需参数。支持多个进程，各进程需要访问同一个 `data_dir`。

```bash
pip install vendor/*.whl
```

```python
kit = Kit(Site(), [Downloads()])
```

1. 将站点的 `data_dir("downloads")` 设为网页服务可以读取的位置。其中 `dl/` 对外公开，`off/` 为已关闭的渠道，`tmp/` 为未传完的文件，后两个不要公开。
2. 将网页服务的 `/dl/` 指向 `dl/`，超过人数时返回 429。清单（`.json`、`.txt`）不要缓存，也不要计入人数。
3. 站点为大请求保留 3 MB 以上：`kit.large_bodies` 中的两个地址，每段最多 2 MB。
4. 填写 `downloads_url`，页面上才会显示链接。
5. 在“软件下载”页点击“添加软件”，再到“推送凭据”点击“创建凭据”，然后按下文接入项目。

安装了插件管理的站点，在后台安装后即可使用。自行接入页面时：

```js
import downloads from 'eavekit-downloads-web/page.js'
```

将 `downloads(host)` 放进 `createKit` 的 `plugins`。

停用：从清单中移除插件，然后重启。已公开的文件保留，网页服务继续提供下载。

### 在软件页面中添加一栏

其他插件在自己的 `slots` 中写 `'downloads.app'`，由站点传入：`downloads(host, () => kit.slot('downloads.app'))`。不传入时只显示版本。每一栏包括：

| 属性 | 说明 |
|---|---|
| `title` | 标签上的文字 |
| `component` | 固定的组件，软件名通过属性 `app` 传入，即渠道的 `project` |
| `can()` | 可选。返回假时不显示这一栏 |
| `apps()` | 可选。返回软件名列表，尚无渠道的软件也会列出 |
| `badge(app)` | 可选。标签和列表上的小字，例如未读数量 |

三个函数在每次渲染页面时都会调用，需要立即返回。函数出错时视为未提供，组件渲染失败时只影响该栏。

### 接入项目

将 [tools/sign.py](tools/sign.py) 和 [tools/push.py](tools/push.py) 复制到项目中。两个脚本只使用 Python 内置的库和 openssl，可在 GitHub Actions 和本地电脑上运行。发版时先签名，再推送：

```bash
SIGNING_KEY="$(cat key.pem)" python3 sign.py --channel release --version 1.2.0 dist/
DOWNLOADS_TOKEN=dl_... python3 push.py --to https://admin.example.com/v1 --channel release dist/
```

`version.signed.json` 的内容为 `{"schema": 1, "payload": 清单原文的 base64, "signature": 签名的 base64}`。签名使用 ECDSA P-256 和 SHA-256，由各 32 字节的 r、s 拼接而成，与浏览器的 WebCrypto 一致。清单中需要包含：

```json
{"channel": "release", "version": "1.2.0", "files": {"android": {"name": "app-1.2.0.apk", "size": 1048576, "sha256": "…"}}}
```

可以添加其他键，会原样提供。误推了过大的版本号时，先回退，再点击“取消跳过”。文件名中需要包含版本号，同名文件不能更换内容。版本号按数字比较，只会切换到更新的版本。

没有签名的小文件，例如配置和预设，添加渠道时不填写公钥。这类渠道只接收推送，只接受 `.json` 和 `.txt`，单个文件最大 4 MB，软件应将其视为不可信的内容：

```bash
python3 push.py --to https://admin.example.com/v1 --channel presets folder/ --files snapshot/presets-0.3.0.json
```

软件通过 `下载目录/项目/渠道/version.signed.json` 检查新版本，自行验证签名和校验值。无法连接、返回 404 或 429 时改从 GitHub 下载。

### 线路清单

`下载目录/lines.json` 列出每个来源的原地址和镜像，软件更新时读取并选择最快的线路。来源是文件的原始位置，镜像负责转发。自己的网站是单独的来源，没有镜像。

```json
{"schema": 1, "version": 3, "updated": "2026-12-25T00:00:00Z",
 "sources": [{"id": "pypi", "name": "PyPI", "bases": {"index": "https://pypi.org/simple/"},
              "mirrors": [{"id": "mirror.example", "name": "例子", "urls": {"index": "https://mirror.example/pypi/simple/{path}"}}]}],
 "probe": {"bytes": 262144, "timeout_ms": 5000}}
```

- `{url}` 替换为完整的原地址，`{path}` 替换为原地址去掉 `bases` 中对应部分后的内容。
- 一个来源可以有多种类型，镜像只填写支持的类型。已停用的镜像不写入清单。
- `version` 每次修改后加一。
- 内置的来源和镜像在 `sources.json` 中，在页面中修改后以修改的内容为准。

清单不签名：它只说明下载位置，内容由软件自行核对。如果要签名，就需要将私钥放在服务器上，能修改清单的人也能取得私钥，不会增加保护。

页面支持测速。从服务器测试时，结果反映服务器的网络。“从本设备测试”在单独的沙盒页面中打开，使用浏览器自己的网络，无法访问后台。不允许浏览器读取内容的网站，只能显示下载完成的用时。

Python 项目可以直接复制 [tools/lines.py](tools/lines.py)。其他语言按 [tools/lines.md](tools/lines.md) 中的规格编写，并用 [tools/lines_cases.json](tools/lines_cases.json) 核对。软件中需要内置一份清单，发版前更新为最新：

```bash
python3 lines.py --from https://www.example.com/dl/lines.json 内置的那份.json
```

## 依赖

没有必须安装的插件。

- 必需：站点提供 `storage`，用于存放安装包；提供 `step_up`，更换来源和切换版本前重新验证身份。
- 可选：`vault`，为来源和公钥计算校验标记，数据库被修改时立即停止并通知站长，建议安装安全防护插件；`people`，来源被修改或创建凭据时通知有管理权限的人。
- 提供给其他插件：能力 `downloads.publish`，供网盘等插件提交选定的文件。`offer(db, 渠道编号, version.signed.json 的内容)` 返回 `{id, version, files}`，`put(db, id, sha256, 起始位置, 内容)` 返回已接收的大小。只能提交，切换版本需要站长操作。
- 提供给其他插件：在 `monitor.checks` 中报告问题。签名错误、内容不一致、来源被修改、文件缺失、空间将满和无法读取访问日志时立即报告；拉取失败持续一天后报告；此前可用的镜像连续三天无法连接，或连续三天内容不一致时报告。
- 外部连接：只有选择拉取的渠道会连接 `github.com`、`raw.githubusercontent.com` 和 `downloads_mirrors` 中的镜像，无法连接时保持当前版本。镜像提供的内容同样需要验证签名，无法篡改。线路清单中启用的镜像每 6 小时下载一小段公开文件进行测试，不需要连接时可以停用。
- 供仓库外部直接使用的文件：`tools/sign.py`、`tools/push.py`、`tools/lines.py`、`tools/lines_cases.json`。

## 设置

| 键 | 名称 | 默认 | 说明 |
|---|---|---|---|
| `downloads_url` | 下载地址 | 空 | 例如 `https://www.example.com/dl`，用于生成页面上的链接，也用于统计下载次数 |
| `downloads_space` | 总容量上限 | 2048 | 单位 MB，100 到 102400。达到上限后不再接收新版本，不会删除旧版本，将满时告警。磁盘剩余不足 1 GB 时也不接收 |
| `downloads_mirrors` | 拉取镜像 | 空 | 服务器拉取时使用，与线路清单无关。填写加在 GitHub 地址前面的镜像，多个用逗号分隔。先使用镜像，最后直接连接。修改时需要重新验证身份 |
| `downloads_log` | 访问日志 | 空 | nginx 的 `combined` 格式，行尾可以有额外的栏。留空则不统计下载次数 |

旧版本的保留数量不在设置中，在“软件下载”页顶部的“版本保留”中修改，单个软件在其页面中设置。未设置时全部保留。

## 权限

| 键 | 能做什么 | 建议给谁 |
|---|---|---|
| `downloads:read` | 查看当前版本和下载次数 | 管理员 |
| `downloads:manage` | 管理软件、版本和渠道，创建凭据 | 站长 |

## 接口

| 接口 | 谁能调 | 做什么 |
|---|---|---|
| `GET /downloads` | `downloads:read` | 返回每个渠道当前公开的版本、保留的版本、下载次数和已有的凭据 |
| `POST /downloads/channels` | `downloads:manage`，需要重新验证 | 添加渠道，已存在时更换来源和公钥 |
| `POST /downloads/channels/{id}/switch` | `downloads:manage` | 公开或关闭渠道，由 `open` 指定 |
| `POST /downloads/channels/{id}/forget` | `downloads:manage` | 取消跳过回退时记录的版本，之后有比当前更新的版本即切换 |
| `POST /downloads/channels/{id}/remove` | `downloads:manage`，需要重新验证 | 删除渠道和安装包 |
| `POST /downloads/channels/{id}/offer` | `downloads:manage`，需要重新验证 | 手动上传版本，先提交清单，返回需要上传的文件 |
| `POST /downloads/parts` | `downloads:manage` | 手动上传一段内容，格式为 base64 |
| `POST /downloads/versions/{id}/use` | `downloads:manage`，需要重新验证 | 设为当前版本，也用于回退 |
| `POST /downloads/fetch` | `downloads:manage` | 立即检查更新 |
| `POST /downloads/lines` | `downloads:manage`，需要重新验证 | 更新线路清单，需要传入修改前的 `version` |
| `POST /downloads/lines/test` | `downloads:manage` | 从服务器测试线路，只连接外部的 https 地址，不连接内网 |
| `GET /downloads/lines/here` | `downloads:manage` | 返回测速页面，使用浏览器自己的网络测试全部线路 |
| `POST /downloads/keep` | `downloads:manage`，需要删除版本时重新验证 | 设置旧版本的保留数量，并立即清理多余的版本。`project` 为空时设置全局数量；`versions` 为每个渠道的保留数量，0 表示全部保留，为空时使用全局数量；`gone` 为已向站长展示的待删除版本编号，实际需要删除的更多时返回 409，不做任何修改 |
| `POST /downloads/versions/{id}/remove` | `downloads:manage`，需要重新验证 | 删除保留的版本，当前公开的版本不能删除 |
| `POST /downloads/tokens` | `downloads:manage`，需要重新验证 | 创建推送凭据，全文只返回一次 |
| `POST /downloads/tokens/{id}/remove` | `downloads:manage` | 吊销凭据 |
| `POST /downloads/push` | 推送凭据 | 推送版本，先提交清单，返回需要上传的文件。版本已存在或比当前旧时，`id` 为 0 |
| `POST /downloads/push/part` | 推送凭据 | 上传一段内容，请求体为文件内容，最多 2 MB |
| `POST /downloads/push/have` | 推送凭据 | 查询文件已接收的大小，用于续传 |
| `POST /downloads/push/{id}/done` | 推送凭据 | 上传完成，核对后公开 |

凭据放在请求头 `Authorization: Bearer` 中。每个凭据只对一个项目中指定的渠道有效，只能推送，不能查看、回退和更换来源。

有签名的渠道，凭据泄露后也无法发布伪造的安装包。没有签名的渠道没有这层保护，只是不能存放安装包，凭据泄露后应立即吊销。

## 数据表

| 表 | 存什么 | 有没有个人信息 |
|---|---|---|
| `downloads_channel` | 每个渠道的来源、公钥、校验标记和当前公开的版本 | 没有 |
| `downloads_version` | 保留的每个版本的清单和文件列表 | 没有 |
| `downloads_keep` | 旧版本的保留数量，包括全局设置和单独设置的项目 | 没有 |
| `downloads_token` | 推送凭据的哈希、末四位和适用的渠道 | 没有 |
| `downloads_count` | 每个文件每天发送的字节数和因繁忙被拒绝的次数，保留两年 | 没有，不记录下载者 |
| `downloads_line` | 修改过的线路清单和每个镜像上次的测试结果 | 没有 |
| `downloads_mark` | 访问日志的读取位置 | 没有 |

下载次数为发送的字节数除以文件大小，分段下载和中途中断的都按比例计算，表示“相当于完整下载的次数”。

## 停用和移除

停用后数据表和文件保留，网页服务继续提供已公开的版本，重新安装后继续使用。备份只包含数据表，不包含安装包，更换服务器后每个渠道需要重新推送一次。

不再使用时，先在页面中删除每个渠道，再删除上面七张表和 `data_dir("downloads")`。

## 升级记录

### 0.4.2

各版本的更新内容、升级方法和能否回退，见 [CHANGELOG.md](CHANGELOG.md)。

## 开发

```bash
pip install vendor/*.whl
pip install --find-links vendor -e '.[dev]'
pytest && (cd web && node --test)
```

使用 PostgreSQL、MySQL 或 MariaDB 测试时，会清空目标数据库，只能指向专用的空库：

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://用户:密码@127.0.0.1/空库 pytest
```

[测试方法](https://github.com/eavekit/eavekit/blob/main/docs/test-a-plugin.md) · [发版方法](https://github.com/eavekit/eavekit/blob/main/docs/release.md)

## 许可证

[Apache-2.0](LICENSE)
