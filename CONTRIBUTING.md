# Contributing to TecoApi for Home Assistant

Contributions, bug reports, and improvements for both the Home Assistant integration (`custom_components/tecoapi/`) and the companion Mosaic ST library (`plc_library/`) are welcome!

## Local Development

The test suite runs standalone with Python 3.12+ (no Home Assistant Core installation required; install `aiohttp` to also run the live loopback HTTP wire & E2E tests):

```bash
pip install ruff aiohttp
ruff check custom_components tests
python -m unittest discover -s tests -v
```

## Guidelines

- Keep all Mosaic `.ST` files in `plc_library/` **100% pure ASCII** with **CRLF** line endings so they import cleanly into both Windows-1250 and UTF-8 Mosaic projects.
- Follow Tecomat **TXV 005 37** protocol limits (`GetObject` ≤ 128 vars on CP-1xxx/TC700 or 256/512 vars on CP-2xxx depending on FW, ≤ 256-char query string; `PutObject` JSON key ≤ 64 chars & no scientific notation; `TecoApi.pub` ≤ 128 KB).
- Do not commit personal `TecoApi.pub`, `PSW.TXT`, PLC IPs, or hardware-specific wiring — keep everything in this repository universal.
- Keep `strings.json`, `translations/en.json`, and `translations/cs.json` in sync and Hassfest-valid.
- Add or update unit tests in `tests/` for every bug fix or new feature.
