# Hermes Web Strip

![Hermes Web Strip — local HTML extract, optional Jina fallback.](assets/banner.png)

> **Strip the page. Keep the words.**
>
> A keyless `web_extract` backend: fetch the page on this machine, strip HTML
> with the standard library, and optionally retry thin pages through Jina Reader.
>
> FETCH IT HERE · STRIP THE HTML · JINA ONLY WHEN YOU ASK · NEVER DIAL PRIVATE

## The problem

Cloud extract providers need an API key and send every URL to someone else's
server. Existing local extract plugins pull in a readability library, or they
stop at the first blank JavaScript-rendered page.

## The solution

Web Strip registers an extract-only backend named `web_strip`:

- **Direct fetch.** The plugin requests the URL itself with `httpx` (no
  `follow_redirects=True`). Redirects are followed manually, at most five hops,
  and **every hop is re-checked** before it is dialed.
- **Stdlib strip.** HTML is reduced to visible text with Python's
  `html.parser`. No trafilatura, no extra packages. Plain text, Markdown and
  JSON are returned as-is. Bodies are capped at `max_chars` (default 120,000).
- **Optional Jina fallback.** If the direct fetch is thin or failed *and*
  `jina_fallback` is on, Web Strip retries once through
  [`https://r.jina.ai/`](https://r.jina.ai/) (no API key). X/Twitter URLs go
  straight to Jina when `x_jina_shortcut` is on, because anonymous scrapers
  almost always hit a login wall.
- **SSRF gate.** Loopback, private, link-local, CGNAT, reserved and
  cloud-metadata targets are refused. A blocked URL is **never** sent to Jina.
  Hermes also re-gates a provider's reported final URL after extract; this
  plugin refuses to connect in the first place.
- **Extract only.** Search is not supported. Pair Web Strip with any search
  provider (`ddgs`, `searxng`, …).

## Dashboard

![The Web Strip dashboard page: httpx and Jina status, extract counts, configuration, recent extracts and a sample-HTML strip test.](assets/screenshot-dashboard.png)

Open **Web Strip** in the Hermes dashboard (`hermes dashboard`) for a live
view of this process:

- **Status:** whether `httpx` is available, whether the Jina fallback is on,
  and counts of HTTP extracts, Jina extracts and blocked URLs.
- **Configuration:** fallback and shortcut switches, timeout and size cap.
- **Recent extracts:** host, title and character count (in memory only).
- **Controls:** **Refresh status** and **Strip sample HTML** (no network,
  nothing written to disk). The page has no destructive actions. The `/test`
  API can also take a `url` for a live extract; unsafe URLs are refused.

## Install

```bash
hermes plugins install https://github.com/noblebrown-69/hermes-web-strip --enable
```

Then select it for extraction in `config.yaml`:

```yaml
web:
  extract_backend: web_strip
  search_backend: ddgs   # keep an explicit search backend
```

Until Hermes skips extract-only providers during search auto-detection, keep
`web.search_backend` explicit. Otherwise an always-available extract-only
provider can be picked for search.

## Configuration

Settings live under `plugins.entries.web-strip.settings` in your profile's
`config.yaml` (or the Desktop **Settings → Plugins → Web Strip** form):

```yaml
plugins:
  entries:
    web-strip:
      enabled: true
      settings:
        jina_fallback: true
        x_jina_shortcut: true
        timeout_seconds: 25
        max_chars: 120000
```

Set `jina_fallback: false` (and `x_jina_shortcut: false`) for a strictly
local extract that never contacts a third party.

## Disclosure

- **Network, direct path:** requests only the `http`/`https` URLs the agent
  asks to extract, from this machine, after the SSRF gate. Redirects are
  re-checked on every hop. There is no telemetry and no credential storage.
- **Network, Jina fallback (optional, on by default):** when a direct fetch is
  thin, failed, or the URL is an X/Twitter status page, Web Strip requests
  `https://r.jina.ai/<url>` with no API key. The *target* URL is sent to Jina AI
  as part of that request. Unsafe (private / loopback / metadata) URLs are
  never sent. You can disable this with `jina_fallback: false` and
  `x_jina_shortcut: false`. Unofficial; not affiliated with Jina AI.
- **Safety:** loopback, RFC-1918 private, link-local, CGNAT, reserved,
  multicast and cloud-metadata addresses and hostnames are refused even if
  Hermes `security.allow_private_urls` is on. Hermes itself also re-gates a
  provider's reported final URL after extract.
- **Disk:** the plugin writes nothing. Dashboard overview and the sample-HTML
  test are strictly read-only. A live `/test` extract uses the network only.

## Dashboard API

Mounted at `/api/plugins/web-strip/` behind dashboard auth: `GET /overview`,
`POST /test` (sample HTML by default; pass `{"url": "…"}` for a live extract),
`GET /banner`, `GET /health`.

## Develop

```bash
python3 -m unittest discover -s tests -v                     # SSRF, parser, provider and dashboard tests
# dashboard route HTTP tests need FastAPI (the Hermes venv has it)
scripts/scrub-check.sh
hermes plugins validate --install-deps .
```

## License

MIT. See [LICENSE](LICENSE).
