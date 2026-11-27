# Changelog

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
