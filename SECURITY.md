# Security

## Reporting a problem

Please open a [private security advisory](https://github.com/SaiSkipper/tastemap/security/advisories/new)
instead of a public issue.

## What TasteMap does to stay safe

- **Only known hosts.** Links must be `https://` and exactly `open.spotify.com` or a YouTube host;
  look-alikes such as `evilyoutube.com` or `youtube.com.evil.net` are refused before any request.
- **Spotify** is read from a fixed `https://open.spotify.com/embed/...` address built from a checked
  ID, with a timeout and a 10 MB size cap.
- **Song titles are data, never markup.** Everything that comes from the internet is printed as
  plain text, so a title can't hide a fake link in your terminal.
- **CSV exports are formula-safe.** Cells starting with `=`, `+`, `-` or `@` are prefixed with `'`
  so Excel and Google Sheets don't run them.
- **No accounts, no keys, nothing stored.** TasteMap keeps no data between runs.
- **Dependencies** are checked with `pip-audit` and kept current by Dependabot.
