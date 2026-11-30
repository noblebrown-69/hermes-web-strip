# Changelog

## 0.1.1 — never shadow Hermes modules

- **No more `sys.path` edits.** The dashboard API put the plugin folder first
  on `sys.path` to import `hermes_web_strip`, and the root `__init__.py` did
  the same as a bare module. In a long-lived dashboard process that made the
  plugin's `dashboard/` and `scripts/` folders and its library answer imports
  of those names. The dashboard now loads the library by path under a
  private, per-install module name, and the plugin entry uses package-relative
  imports only.
- **Regression test.** `tests/test_no_shadowing.py` loads the plugin the way
  the gateway and the dashboard do, in a fresh interpreter, and checks that
  `sys.path` is untouched and that `cli` and other core names still resolve to
  Hermes. Static guards fail the build on any importable top-level module or
  `sys.path` edit in shipped code.

## 0.1.0 — first release

- Keyless `web_extract` backend (`web_strip`): direct httpx fetch plus
  standard-library HTML stripping. Search is not supported; pair with any
  search provider.
- Optional Jina Reader fallback (`https://r.jina.ai/`, no API key) when a
  page is thin or failed; optional X/Twitter shortcut that goes straight to
  Jina. Both can be switched off in `config_schema`.
- SSRF gate: loopback, private, link-local, CGNAT, reserved and cloud-metadata
  targets are refused. Redirects are followed manually and every hop is
  re-checked before it is dialed. Unsafe URLs are never sent to Jina.
- Dashboard page (`/web-strip`): artwork, httpx / Jina / extract metrics,
  configuration, Refresh, and a sample-HTML strip test (no network, nothing
  written to disk). The `/test` API also accepts a URL for a live extract.
- Illustrated README: banner and dashboard screenshot, with a Jina disclosure.
