<img src="docs/banner.svg" width="100%" alt="Downloads: packages on your own site, fast to download and safe to switch">

# Downloads

[简体中文](README.md) | English

[![Version](https://img.shields.io/github/v/release/eavekit/eavekit-plugin-downloads?label=Version)](https://github.com/eavekit/eavekit-plugin-downloads/releases/latest)
[![Tests](https://img.shields.io/github/actions/workflow/status/eavekit/eavekit-plugin-downloads/check.yml?event=pull_request&label=Tests)](https://github.com/eavekit/eavekit-plugin-downloads/actions/workflows/check.yml)
[![Framework](https://img.shields.io/badge/dynamic/regex?url=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit-plugin-downloads%2Fmain%2Fpyproject.toml&search=eavekit%3E%3D%28%5B0-9.%5D%2B%29&replace=%E2%89%A5%20$1&label=Framework&color=blue)](https://github.com/eavekit/eavekit/releases)
[![Python](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Feavekit%2Feavekit-plugin-downloads%2Fmain%2Fpyproject.toml&label=Python)](https://www.python.org/downloads/)
[![License](https://img.shields.io/github/license/eavekit/eavekit-plugin-downloads?label=License)](LICENSE)

Distribute your apps from your own website: new versions arrive automatically, or you upload them and roll back by hand.

## What it does

- Your project pushes its packages after a release. They're made public only once the signature and hashes check out, and interrupted uploads can resume.
- See each app's and channel's current public version, space used and download count.
- Click “Make current” on an old version to roll back. After that, the version you skipped won't replace it automatically.
- If you can't push, upload by hand on the page, or have the server fetch from GitHub or a mirror.
- Changing the source or public keys, creating tokens and switching versions all need your identity verified again. Changing the database alone can't change the source.
- Gives your apps a list of routes, with mirrors for GitHub, npm, PyPI and other sources. Add, edit, delete and test them on the page. Changes take effect right away.
- Keeps all old versions by default. Set how many to keep under “Version retention” at the top of the page, or for a single app. Versions that would be deleted are listed first.
- Each app has its own page, where other plugins can add a tab, such as what users have submitted.
- When your website is busy, apps download from GitHub instead.
- Available in Simplified Chinese and English.

It doesn't send downloads through the admin panel. Your web server sends them directly, and also limits the speed and number of people. This plugin doesn't sign your apps and doesn't accept private keys.

## Install and turn on

Requires protocol 0.1 and framework 0.1.32. Supports SQLite, PostgreSQL, MySQL and MariaDB. Creating the plugin takes no arguments. Supports several processes, which all need access to the same `data_dir`.

```bash
pip install vendor/*.whl
```

```python
kit = Kit(Site(), [Downloads()])
```

1. Set your site's `data_dir("downloads")` to a place your web server can read. In it, `dl/` is public, `off/` holds disabled channels and `tmp/` holds unfinished uploads. Don't make the last two public.
2. Point `/dl/` on your web server to `dl/`, and return 429 when there are too many people. Don't cache the manifests (`.json`, `.txt`) or count them towards that limit.
3. Allow more than 3 MB for large requests on your site: the two addresses in `kit.large_bodies`, up to 2 MB for each part.
4. Fill in `downloads_url`. Only then does the page show links.
5. On the “Downloads” page, click “Add app”. Then go to “Push tokens”, click “Create token”, and connect your project as described below.

On a site with Plugin Manager, install it from the admin panel and it's ready to use. To add the page yourself:

```js
import downloads from 'eavekit-downloads-web/page.js'
```

Put `downloads(host)` in the `plugins` of `createKit`.

To stop using it, remove the plugin from the list and restart. Files that are already public stay, and your web server keeps offering them.

### Add a tab to an app's page

Another plugin puts `'downloads.app'` in its `slots`, and your site passes it in: `downloads(host, () => kit.slot('downloads.app'))`. Without that, only versions are shown. Each tab has:

| Property | Description |
|---|---|
| `title` | The text on the tab |
| `component` | A fixed component. The app's name is passed in the `app` property, and is the channel's `project` |
| `can()` | Optional. If it returns false, the tab isn't shown |
| `apps()` | Optional. Returns a list of app names. Apps that have no channel yet are listed too |
| `badge(app)` | Optional. Small text on the tab and in the list, such as the number of unread items |

The three functions are called every time the page renders, so they have to return right away. If one fails, it's treated as not provided. If a component fails to render, only that tab is affected.

### Connect your project

Copy [tools/sign.py](tools/sign.py) and [tools/push.py](tools/push.py) into your project. Both use only Python's standard library and openssl, and run in GitHub Actions and on your own computer. When you release, sign first and then push:

```bash
SIGNING_KEY="$(cat key.pem)" python3 sign.py --channel release --version 1.2.0 dist/
DOWNLOADS_TOKEN=dl_... python3 push.py --to https://admin.example.com/v1 --channel release dist/
```

`version.signed.json` contains `{"schema": 1, "payload": base64 of the manifest, "signature": base64 of the signature}`. The signature uses ECDSA P-256 with SHA-256 and joins r and s, 32 bytes each, as WebCrypto in browsers does. The manifest must contain:

```json
{"channel": "release", "version": "1.2.0", "files": {"android": {"name": "app-1.2.0.apk", "size": 1048576, "sha256": "…"}}}
```

You can add other keys, and they're passed on as they are. If you push a version number that's too high by mistake, roll back first, then click “Stop skipping”. File names have to include the version number, and a file's content can't change under the same name. Version numbers are compared as numbers, and it only ever switches to a newer one.

For small files without a signature, such as configuration and presets, leave the public key empty when you add the channel. Such a channel only takes pushes, only `.json` and `.txt`, and up to 4 MB for each file. Your app should treat them as untrusted:

```bash
python3 push.py --to https://admin.example.com/v1 --channel presets folder/ --files snapshot/presets-0.3.0.json
```

Your app looks for new versions at `download-url/project/channel/version.signed.json` and checks the signature and hashes itself. If it can't connect, or gets a 404 or 429, it downloads from GitHub instead.

### List of routes

`download-url/lines.json` lists each source's original address and its mirrors. Your app reads it when updating and picks the fastest route. A source is where a file originally lives, and mirrors pass it on. Your own website is a source of its own, with no mirrors.

```json
{"schema": 1, "version": 3, "updated": "2026-12-25T00:00:00Z",
 "sources": [{"id": "pypi", "name": "PyPI", "bases": {"index": "https://pypi.org/simple/"},
              "mirrors": [{"id": "mirror.example", "name": "Example", "urls": {"index": "https://mirror.example/pypi/simple/{path}"}}]}],
 "probe": {"bytes": 262144, "timeout_ms": 5000}}
```

- `{url}` is replaced by the full original address, and `{path}` by what's left of it after removing the matching part in `bases`.
- A source can have several types, and a mirror lists only those it supports. Disabled mirrors aren't written to the list.
- `version` goes up by one with each change.
- The built-in sources and mirrors are in `sources.json`. Once you change them on the page, your changes apply.

The list isn't signed. It only says where to download, and your app checks the content itself. Signing it would mean keeping the private key on the server, where anyone able to change the list could get the key too, so it wouldn't add protection.

You can test routes on the page. Testing from the server shows how well the server is connected. “Test from this device” opens a separate sandboxed page that uses your browser's own network and can't reach the admin panel. For websites that don't let browsers read their content, only the time to finish downloading can be shown.

Python projects can copy [tools/lines.py](tools/lines.py) as it is. For other languages, follow the specification in [tools/lines.md](tools/lines.md) (Chinese) and check your code against [tools/lines_cases.json](tools/lines_cases.json). Your app needs a built-in copy of the list. Update it before each release:

```bash
python3 lines.py --from https://www.example.com/dl/lines.json built-in.json
```

## Dependencies

No other plugin is required.

- Required: the site provides `storage`, for the packages, and `step_up`, to verify identity again before changing the source or switching versions.
- Optional: `vault`, to calculate check marks for sources and public keys, so that if the database is tampered with, it stops right away and tells the owner. We recommend installing the Safeguards plugin. Also `people`, to tell those who can manage downloads when a source is changed or a token is created.
- For other plugins: the `downloads.publish` capability lets plugins such as Drive submit chosen files. `offer(db, channel_id, signed)` takes the contents of `version.signed.json` and returns `{id, version, files}`, and `put(db, id, sha256, start, data)` returns the size received. They can only submit. The owner has to switch versions.
- For other plugins: problems are reported in `monitor.checks`. Wrong signatures, content that doesn't match, a changed source, missing files, space running out and an access log that can't be read are reported right away. Failed fetches are reported after a day. A mirror that used to work is reported after three days in a row without a connection or with content that doesn't match.
- Outside connections: only channels set to fetch connect to `github.com`, `raw.githubusercontent.com` and the mirrors in `downloads_mirrors`. If they can't be reached, the current version stays. What mirrors deliver has to pass the signature check too, so they can't tamper with it. For each mirror enabled in the list of routes, a small piece of a public file is downloaded every 6 hours as a test. Disable a mirror if you don't want that.
- Files for use outside this repository: `tools/sign.py`, `tools/push.py`, `tools/lines.py`, `tools/lines_cases.json`.

## Settings

| Key | Name | Default | Description |
|---|---|---|---|
| `downloads_url` | Download URL | Empty | For example `https://www.example.com/dl`. Used for the links on the page and for counting downloads |
| `downloads_space` | Total storage limit | 2048 | In MB, 100 to 102400. New versions are refused once the limit is reached. Old versions aren't deleted. You're alerted when it's almost full. New versions are also refused when less than 1 GB is free on the disk |
| `downloads_mirrors` | Fetch mirrors | Empty | Used when the server fetches, and unrelated to the list of routes. Enter mirrors that go in front of a GitHub address, separated by commas. Mirrors are tried first and a direct connection last. Changing this needs your identity verified again |
| `downloads_log` | Access log | Empty | In nginx `combined` format. Extra columns at the end of the line are fine. Downloads aren't counted if it's empty |

How many old versions to keep isn't a setting. Change it under “Version retention” at the top of the “Downloads” page, or for a single app on its own page. Until you do, all are kept.

## Permissions

| Key | What it allows | Suggested for |
|---|---|---|
| `downloads:read` | View current versions and download counts | Administrators |
| `downloads:manage` | Manage apps, versions and channels, and create tokens | The owner |

## API

| Route | Who can call it | What it does |
|---|---|---|
| `GET /downloads` | `downloads:read` | Returns each channel's current public version, the versions kept, download counts and existing tokens |
| `POST /downloads/channels` | `downloads:manage`, with identity verified again | Adds a channel. If it exists, changes its source and public keys |
| `POST /downloads/channels/{id}/switch` | `downloads:manage` | Makes a channel public or turns it off, as given by `open` |
| `POST /downloads/channels/{id}/forget` | `downloads:manage` | Stops skipping the version noted at a rollback. After that, it switches whenever there's a version newer than the current one |
| `POST /downloads/channels/{id}/remove` | `downloads:manage`, with identity verified again | Deletes the channel and its packages |
| `POST /downloads/channels/{id}/offer` | `downloads:manage`, with identity verified again | Uploads a version by hand. Submit the manifest first, and it returns the files to upload |
| `POST /downloads/parts` | `downloads:manage` | Uploads one part by hand, as base64 |
| `POST /downloads/versions/{id}/use` | `downloads:manage`, with identity verified again | Makes a version current. Also used for rolling back |
| `POST /downloads/fetch` | `downloads:manage` | Checks for updates now |
| `POST /downloads/lines` | `downloads:manage`, with identity verified again | Updates the list of routes. Needs the `version` from before the change |
| `POST /downloads/lines/test` | `downloads:manage` | Tests a route from the server. Connects only to outside https addresses, not to the internal network |
| `GET /downloads/lines/here` | `downloads:manage` | Returns the test page, which tests all routes over the browser's own network |
| `POST /downloads/keep` | `downloads:manage`, with identity verified again if versions will be deleted | Sets how many old versions to keep, and deletes the extra ones right away. An empty `project` sets the number for all apps. `versions` is how many to keep for each channel, where 0 keeps all and empty uses the number for all apps. `gone` lists the IDs of the versions the owner was shown as going to be deleted. If more would actually be deleted, it returns 409 and changes nothing |
| `POST /downloads/versions/{id}/remove` | `downloads:manage`, with identity verified again | Deletes a version that was kept. The current public version can't be deleted |
| `POST /downloads/tokens` | `downloads:manage`, with identity verified again | Creates a push token. The full token is returned only once |
| `POST /downloads/tokens/{id}/remove` | `downloads:manage` | Revokes a token |
| `POST /downloads/push` | Push token | Pushes a version. Submit the manifest first, and it returns the files to upload. If the version already exists or is older than the current one, `id` is 0 |
| `POST /downloads/push/part` | Push token | Uploads one part. The request body is the file's content, up to 2 MB |
| `POST /downloads/push/have` | Push token | Returns how much of a file has been received, for resuming |
| `POST /downloads/push/{id}/done` | Push token | The upload is finished. Checks it, then makes it public |

The token goes in the `Authorization: Bearer` header. Each token works only for the channels you chose in one project, and can only push. It can't view, roll back or change the source.

On channels with signatures, a leaked token still can't be used to publish a forged package. Channels without signatures don't have this protection and just can't hold packages, so revoke a leaked token right away.

## Tables

| Table | What it stores | Personal data |
|---|---|---|
| `downloads_channel` | Each channel's source, public keys, check mark and current public version | No |
| `downloads_version` | The manifest and list of files for each version kept | No |
| `downloads_keep` | How many old versions to keep, for all apps and for those set separately | No |
| `downloads_token` | Each push token's hash, last four characters and channels | No |
| `downloads_count` | Bytes sent for each file each day, and how many requests were refused because the site was busy. Kept for two years | No, it doesn't record who downloaded |
| `downloads_line` | The list of routes as changed, and each mirror's last test result | No |
| `downloads_mark` | Position in the access log | No |

The download count is the bytes sent divided by the file's size. Downloads in parts and interrupted ones count in proportion, so the number means “the equivalent of this many full downloads”.

## Disable and remove

The tables and files are kept after you disable the plugin, your web server keeps offering public versions, and everything carries on when you install it again. Backups contain only the tables and not the packages, so after moving to a new server, each channel has to be pushed once more.

If you no longer need it, delete each channel on the page first, then drop the seven tables above and delete `data_dir("downloads")`.

## Upgrade notes

For what changed in each version, how to upgrade and whether you can roll back, see [CHANGELOG.md](CHANGELOG.md) (Chinese).

## Development

```bash
pip install vendor/*.whl
pip install --find-links vendor -e '.[dev]'
pytest && (cd web && node --test)
```

Testing on PostgreSQL, MySQL or MariaDB wipes the target database, so point it only at an empty one kept for testing:

```bash
EAVEKIT_TEST_DB=postgresql+psycopg://user:password@127.0.0.1/empty pytest
```

[Testing](https://github.com/eavekit/eavekit/blob/main/docs/en/test-a-plugin.md) · [Releasing](https://github.com/eavekit/eavekit/blob/main/docs/release.md) (Chinese)

## License

[Apache-2.0](LICENSE)
