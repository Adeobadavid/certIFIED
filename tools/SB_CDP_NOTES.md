# Stealthy Playwright Mode (SeleniumBase CDP) — setup & gotchas

Launch a stealthy browser with SeleniumBase, attach Playwright over CDP
instead of `p.chromium.launch()`. SeleniumBase's browser passes the
bot-detection waves; Playwright provides the selector/wait API;
`solve_captcha()` clears captchas when they appear.

## 1. Installation

```bat
python -m venv .venv
.venv\Scripts\activate
pip install seleniumbase playwright
```

(CertIFIED already runs against the system Python with both installed:
seleniumbase 4.60.x, playwright 1.65.x.)

## 2. Synchronous script

See `tools/sb_cdp_sync_example.py`:

- `sb_cdp.Chrome(headless=...)` launches the stealthy browser.
- `sb.get_endpoint_url()` returns the CDP endpoint.
- `p.chromium.connect_over_cdp(endpoint_url)` attaches Playwright.
- Reuse `browser.contexts[0].pages[0]` — the page SeleniumBase opened.
- `sb.solve_captcha()` when a captcha shows.
- Cleanup: `pw_browser.close()` then `sb.quit()`.

## 3. Asynchronous script (CertIFIED's shape)

See `tools/sb_cdp_async_example.py`:

- `cdp_driver.start_async()` → driver with `get_endpoint_url()`.
- `await p.chromium.connect_over_cdp(endpoint_url)`.
- `await driver.solve_captcha()`.
- Cleanup in a `finally` block: `await pw.stop()` then `await driver.stop()`.

## 4. Gotchas

- **Timeouts:** Playwright takes **milliseconds** (`timeout=60000`);
  SeleniumBase sleeps/timeouts take **seconds** (`time.sleep(3)`).
  Mixing them up is the classic silent hang.
- **Authenticated proxy:** open the URL through SeleniumBase *first*
  (`sb.open(url)`), then attach Playwright — the proxy credentials are
  resolved at SeleniumBase launch.
- **One browser, one owner:** never call `sb.quit()` while Playwright
  still holds CDP connections; close the Playwright browser first.
- **Headless:** some detection waves still challenge headless; headed
  (or Xvfb on Linux) is the reliable mode — which is why CertIFIED
  ships `headless: false` in config.
- **Reconnect:** after `pw.stop()`, the endpoint dies; create a new
  `connect_over_cdp` session for the next browser.
