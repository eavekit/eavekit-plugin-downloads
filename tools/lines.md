# 线路清单

来源是文件原本在哪，镜像替它转一手。官网是单独的来源，只有官网自己放的东西，没有镜像。默认自动挑最快的。

## 取清单

正式地址 `https://www.muyangplus.top/dl/lines.json`，站长在后台“软件”页的“线路”里维护。

- 检查更新或下载之前取，6 小时内取过就不再取，超时 3 秒，只走 https。带上次的 ETag，没变回 304。
- 取到的存一份在本地。刚取到的最先用；取不到，就在上次存的和程序内置的里挑 `version` 大的。读不懂的当没取到。
- 用不到清单就不用取：用户选了直连、只用官网，或者自己填了下载地址。只选了某个镜像的，取不到就用存着的，不算出错。
- 清单不签名，最多 64 KB。它只说从哪下，不决定装什么：安装包照旧验签名、核对 SHA-256，校验值留在各程序或签名清单里，不从线路清单读，也不从镜像拿。

## 格式

```json
{"schema": 1, "version": 3, "updated": "2026-12-25T00:00:00Z",
 "sources": [
  {"id": "site", "name": "官网", "bases": {"file": "https://www.muyangplus.top/dl/"}, "mirrors": []},
  {"id": "github", "name": "GitHub",
   "bases": {"release": "https://github.com/", "raw": "https://raw.githubusercontent.com/"},
   "mirrors": [{"id": "mirror.example", "name": "例子", "urls": {"release": "https://mirror.example/{url}"}}]}],
 "probe": {"bytes": 262144, "timeout_ms": 5000, "ttl_hours": 24, "min_bytes_per_second": 20480, "slow_seconds": 15, "rest_minutes": 60}}
```

- `schema` 不是 1 就不用这份。`version` 是整数，改一次加一。不认识的键、来源、类型跳过，写坏的镜像只跳过它自己。
- `bases` 是这个来源的几种类型和各自的地址开头。镜像的 `urls` 写了哪种类型就支持哪种，没写就是不支持。停用的不会出现在清单里。
- 拼地址：拿原地址对 `bases`，取对得上里最长的那种，再看镜像这种类型的写法。`{url}` 换成整个原地址（加前缀的），`{path}` 换成原地址去掉开头那段以后剩下的（换域名的）。CUDA 版本这类变量就在 `{path}` 里，不用另外处理。

| 原地址 | 镜像的写法 | 拼出来 |
| --- | --- | --- |
| `https://github.com/a/b/releases/download/v1/x.zip` | `https://mirror.example/{url}` | `https://mirror.example/https://github.com/a/b/releases/download/v1/x.zip` |
| `https://download.pytorch.org/whl/cu124/` | `https://mirror.example/pytorch-wheels/{path}` | `https://mirror.example/pytorch-wheels/cu124/` |

## 代号

来源和类型定了就不改，以后只会增加。镜像用它的域名做代号，例如 `gh-proxy.com`。日志里一条线路写成 `来源/镜像`，例如 `github/gh-proxy.com`；直连只写来源，例如 `github`。`auto`、`direct` 留给设置用，不会拿来做代号。

| 来源 | 类型 | 地址开头 |
| --- | --- | --- |
| `site` | `file` | `https://www.muyangplus.top/dl/` |
| `github` | `release`、`raw` | `https://github.com/`、`https://raw.githubusercontent.com/` |
| `npm` | `package` | `https://registry.npmjs.org/` |
| `pypi` | `index`、`file` | `https://pypi.org/simple/`、`https://files.pythonhosted.org/packages/` |
| `pytorch` | `wheel` | `https://download.pytorch.org/whl/` |
| `huggingface` | `file` | `https://huggingface.co/` |
| `python` | `file` | `https://www.python.org/ftp/python/` |
| `playwright` | `file`、`builds` | `https://cdn.playwright.dev/dbazure/download/playwright/`、`https://cdn.playwright.dev/builds/` |
| `modelscope` | `file` | `https://modelscope.cn/` |
| `android` | `file` | `https://dl.google.com/android/repository/` |

有哪些镜像看清单，不要写进代码。镜像是 2026-12-26 凌晨在国内一台 Windows 上测过定的，只测过一个网络，以后还会改。魔搭和谷歌 adb 没有镜像，也列着，直连就行。

## 设置

分两项，默认都是自动：

| 设置项 | 界面上叫 | 值 |
| --- | --- | --- |
| `download_source` | 下载来源 | `auto`、`site`、`github` 这些来源的代号 |
| `download_mirror` | 镜像 | `auto`、`direct`（直连）、镜像的代号，例如 `gh-proxy.com` |

| 来源 | 镜像 | 用哪些线路 |
| --- | --- | --- |
| 自动 | 不显示，存着旧值也不看 | 所有来源的直连和镜像里挑最快的 |
| 官网 | 不显示，它没有镜像，存着旧值也不看 | 只用官网 |
| GitHub | 自动 | 只在 GitHub 的直连和镜像里挑最快的 |
| GitHub | 直连或某个镜像 | 只用这一条 |

- 用到几个来源、下的又不是同一个文件的程序（PyPI、PyTorch、Hugging Face 各管各的），没有“来源”这一项，每个来源一项镜像，例如 `download_mirror_pypi`、`download_mirror_huggingface`。只有一个来源的程序也只要镜像这一项。
- 镜像的选项从清单里来，只列支持这种类型的。各程序的设置有自己的命名写法就跟着自己的来，值要一样。
- 选定了一条就只用它。连不上、或者清单里没有它了，就报错并提示改回自动，不悄悄换。
- 用户自己填过的下载地址最优先，填了就不看这两项。

## 自动怎么挑

1. 用 HTTP 的 Range 真的下目标文件开头 `bytes`（256 KB），最多同时测 4 条线路，每条线路测 `timeout_ms`（5 秒）。跟着系统代理走，不用 ping 和 curl，Windows、Linux、WSL、安卓一样做。文件比 256 KB 小就不测，照清单先后。
2. 真下载时开几条连接，测的时候每条线路也开几条，256 KB 平分：官网每条连接固定 128 KB/s，只开一条会把它测慢。要开几条的，不认 Range 的线路当作不通。
3. 5 秒到了没下完，按已经下到的算速度，不当作不通。连不上、一个字节都没有、中途断开，才是不通。总大小和可信的清单里写的不一样，也当作不通。索引页事先不知道大小，只开一条，读到完或者够 256 KB 为止。
4. 比每秒字节数，差不到两成算一样快，照清单先后。没测通的排在最后，直连和镜像都留着，照清单先后。
5. 结果记 `ttl_hours`（24 小时）。换了网络，或者下载失败，就重测。
6. 下载出错，或者慢于 `min_bytes_per_second`（20 KB/s）连着 `slow_seconds`（15 秒），换下一条从断的地方接着下，这条歇 `rest_minutes`（60 分钟）。只剩这一条没试过时，再慢也接着下，不因为慢停掉。换过线路的，下完一定要核对整个文件。
7. 404 换下一条，镜像可能比官方晚。429 也换下一条。
8. 每条线路都试过一次还不行，就告诉用户，不要一直转。因为慢换掉的不算不行，别的都不通时回到其中最快的那条下完。

npm 自己下包的程序：下载地址按镜像的写法自己拼，不用镜像返回的 `dist.tarball`，华为云返回的不是完整网址，还会多一个空的 `versions`。清单里的几家镜像都原样转发 `dist.signatures`，可以用 npm 官方公钥验，再核对 `integrity`。

npm、PyPI 这类由包管理器下载的，只要给它挑好的索引地址。测的时候测真正要读的那一页，例如 `pip/`、`cu124/torch/`，不要测上一层。包的哈希用锁文件或官方源里的，镜像给的不算。

PyTorch 的镜像有两种摆法。`cu124/torch/` 打得开的，用 `--index-url` 指到 `cu124/`。打不开、`cu124/` 却打得开的（阿里云），用 `--find-links` 指到 `cu124/`，其余依赖照旧从 PyPI 装。阿里云放包的速度最快，不要因为前一页 404 就跳过它。

Playwright 新版的 Chromium 在 `builds/cft/` 下面，火狐、WebKit 和 ffmpeg 还在老地址。测速用这次真要下的那个文件的原地址。用镜像装时，`PLAYWRIGHT_DOWNLOAD_HOST` 填 `https://registry.npmmirror.com/-/binary/playwright`，两种都包括。

hf-mirror 有的文件不认 Range，断了要从头下，也不能分几条连接。

## 内置一份

每个程序内置一个 `lines.json`，和官网发的是同一份、同一个格式，不要手改。发版流程第一步换成最新的，取不到就用仓库里的，不拦发版：

```bash
python3 lines.py --from https://www.muyangplus.top/dl/lines.json 内置的位置/lines.json
```

## 接法

1. 从插件仓库 `eavekit/eavekit-plugin-downloads` 的 `tools/` 取 `lines.py`、`lines_cases.json`、`lines.json`，和取 `push.py` 一样。`lines.json` 和官网发的是同一份。
2. Python 项目把 `lines.py` 抄进去直接用，3.8 以上，只用自带的库。别的语言照它写，拿 `lines_cases.json` 里的例子对一遍。
3. 用法：`best` 挑清单，`ways` 列出线路，`choose` 照设置留下能走的，`fastest` 排先后，下载要开几条连接就传 `many`。取清单、存本地、下载中途换线路由程序自己写。
