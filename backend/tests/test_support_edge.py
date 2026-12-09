"""Opt-in Edge regression against the built UI and isolated PostgreSQL API."""

import base64
import json
import os
import subprocess
from pathlib import Path
from time import monotonic, sleep
from urllib.request import urlopen

import pytest
from websockets.sync.client import connect

EDGE = os.getenv("TEST_SUPPORT_EDGE")
BASE = "http://127.0.0.1:25173"
pytestmark = pytest.mark.skipif(not EDGE, reason="Requires isolated Edge and real support API")


def until(predicate):
    end = monotonic() + 15
    while monotonic() < end:
        if result := predicate():
            return result
        sleep(0.1)
    pytest.fail("Edge did not reach the expected state")


def endpoint(profile):
    try:
        port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
            targets = json.load(response)
        return next(t["webSocketDebuggerUrl"] for t in targets if t["type"] == "page")
    except (OSError, StopIteration, IndexError):
        return None


class Browser:
    def __init__(self, socket):
        self.socket = socket
        self.sequence = 0

    def cdp(self, method, **params):
        self.sequence += 1
        self.socket.send(json.dumps(dict(id=self.sequence, method=method, params=params)))
        while True:
            result = json.loads(self.socket.recv(timeout=10))
            if result.get("id") == self.sequence:
                assert "error" not in result, result
                return result["result"]

    def js(self, code):
        result = self.cdp(
            "Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True
        )
        assert "exceptionDetails" not in result, result
        return result["result"].get("value")

    def sign_in(self, role):
        self.js(
            f"""(() => {{
              let input = document.querySelector('input[type=password]');
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')
                .set.call(input, 't27-review-synthetic');
              input.dispatchEvent(new Event('input', {{bubbles:true}}));
              const select = document.querySelector('select');
              Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value')
                .set.call(select, {json.dumps(role)});
              select.dispatchEvent(new Event('change', {{bubbles:true}}));
            }})()"""
        )
        self.js("document.querySelector('form button[type=submit]').click()")
        until(lambda: self.js("!!document.querySelector('a[href=\"/help\"]')"))
        self.js("document.querySelector('a[href=\"/help\"]').click()")
        until(lambda: self.js("!!document.querySelector('#support-subject')"))

    def viewport(self, width, height):
        self.cdp(
            "Emulation.setDeviceMetricsOverride",
            width=width,
            height=height,
            deviceScaleFactor=0.85,
            mobile=False,
        )

    def screenshot(self, name):
        self.js("document.fonts.ready.then(() => true)")
        result = self.cdp("Page.captureScreenshot", format="png")
        Path(os.environ["TEST_SUPPORT_SCREENSHOTS"], name).write_bytes(
            base64.b64decode(result["data"])
        )


@pytest.fixture
def support_browser(tmp_path):
    profile = tmp_path / "edge"
    with subprocess.Popen(
        [
            EDGE,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--remote-debugging-port=0",
            f"--user-data-dir={profile}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            with connect(until(lambda: endpoint(profile)), max_size=10_000_000) as socket:
                browser = Browser(socket)
                browser.viewport(1429, 893)
                browser.cdp("Page.navigate", url=f"{BASE}/sign-in")
                until(lambda: browser.js("!!document.querySelector('input[type=password]')"))
                yield browser
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.mark.parametrize(("from_role", "to_role"), [("user", "superadmin"), ("superadmin", "user")])
def test_role_switch_discards_committed_response(support_browser, from_role, to_role):
    browser = support_browser
    browser.sign_in(from_role)
    assert browser.js("document.querySelectorAll('button[aria-controls^=help-guide-]').length") == 5
    if from_role == "user" and os.getenv("TEST_SUPPORT_SCREENSHOTS"):
        browser.screenshot("t27-help-desktop.png")
        browser.viewport(705, 1350)
        assert browser.js(
            "document.querySelector('form').getBoundingClientRect().top > "
            "document.querySelectorAll('button[aria-controls^=help-guide-]')[4]"
            ".getBoundingClientRect().bottom"
        )
        browser.screenshot("t27-help-narrow.png")
        browser.viewport(1429, 893)
    browser.js(
        """(() => {
         const real = window.fetch;
         window.submissions = [];
         window.fetch = async (url, init) => {
          if (!String(url).endsWith('/support-tickets')) return real(url, init);
          submissions.push({key: new Headers(init.headers).get('Idempotency-Key'),
                            signal: init.signal});
          const response = await real(url, init);
          window.responseStatus = response.status;
          window.responseId = (await response.clone().json()).ticket_id;
          await new Promise(resolve => { window.releaseSupport = resolve; });
          window.supportReleased = true;
          return response;
         };
         window.populateSupport = () => {
           for (const [id, label] of [['subject','Synthetic review title'],
                                    ['description','Synthetic review detail']]) {
          const input = document.querySelector('#support-' + id);
          Object.getOwnPropertyDescriptor(Object.getPrototypeOf(input), 'value')
            .set.call(input, label);
          input.dispatchEvent(new Event('input', {bubbles:true}));
           }
         };
         populateSupport();
         document.querySelector('form button[type=submit]').click();
        })()"""
    )
    until(lambda: browser.js("typeof releaseSupport === 'function'"))
    assert browser.js("responseStatus") == 202
    assert browser.js("!!responseId && !!submissions[0].key")
    browser.js("document.querySelector('[aria-label=\"Account menu\"]').click()")
    browser.js(
        "[...document.querySelectorAll('button')].find(b=>b.textContent==='Sign out').click()"
    )
    until(lambda: browser.js("!!document.querySelector('input[type=password]')"))
    browser.sign_in(to_role)
    assert browser.js("submissions[0].signal.aborted")
    browser.js("releaseSupport()")
    until(lambda: browser.js("window.supportReleased"))
    browser.js("new Promise(resolve=>requestAnimationFrame(()=>resolve(true)))")
    assert browser.js("submissions.length") == 1
    assert browser.js(
        """document.querySelector('#support-subject').value === '' &&
           document.querySelector('#support-description').value === '' &&
           document.querySelector('form select').value === 'Adverse events' &&
           !document.querySelector('main [role=alert]') &&
           !document.body.innerText.includes(responseId) &&
           !document.body.innerText.includes('Support request recorded') &&
           !document.body.innerText.includes('Retry previous request') &&
           !location.href.includes(submissions[0].key) &&
           !JSON.stringify(localStorage).includes(submissions[0].key) &&
           !JSON.stringify(sessionStorage).includes(submissions[0].key)"""
    )
    browser.js("""
        (() => {
          const fetchWithGate = window.fetch;
          window.fetch = async (url, init) => {
            if (!String(url).endsWith('/support-tickets')) {
              return fetchWithGate(url, init);
            }
            const headers = new Headers(init.headers);
            window.newRoleKey = headers.get('Idempotency-Key');
            window.newRoleHeader = headers.get('X-Support-Role');
            throw new TypeError('Synthetic probe, blocked before network');
          };
          populateSupport();
          document.querySelector('form button[type=submit]').click();
        })()
    """)
    until(lambda: browser.js("!!window.newRoleKey"))
    assert browser.js("newRoleKey !== submissions[0].key")
    assert browser.js("newRoleHeader") == to_role
    print(f"{from_role} -> {to_role}: one committed receipt, fresh key on next click")


@pytest.mark.parametrize("resolution", ["receipt", "new-request"])
def test_uncertain_retry_preserves_original_until_resolved(support_browser, resolution):
    browser = support_browser
    browser.sign_in("user")
    browser.js("""
      window.editSupport = (subject) => {
        for (const [id,label] of [['subject',subject],['description','Synthetic review detail']]) {
          const field = document.querySelector('#support-' + id);
          Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value')
            .set.call(field, label);
          field.dispatchEvent(new Event('input',{bubbles:true}));
        }
      };
      const real = window.fetch;
      window.attempts = [];
      window.nextSupportResult = 'drop-committed-response';
      window.fetch = async (url, init) => {
        if (!String(url).endsWith('/support-tickets')) return real(url, init);
        attempts.push({
          key: new Headers(init.headers).get('Idempotency-Key'),
          body: JSON.parse(init.body),
        });
        if (nextSupportResult === 'drop-committed-response') {
          const response = await real(url, init);
          window.originalStatus = response.status;
          window.originalId = (await response.json()).ticket_id;
          throw new TypeError('Synthetic lost HTTP response');
        }
        if (nextSupportResult === 'real') return real(url, init);
        if (nextSupportResult === 'network') throw new TypeError('Synthetic network error');
        const result = nextSupportResult;
        if (result === 'limited') {
          await new Promise(resolve => { window.releaseLimit = resolve; });
        }
        const status = result === 'limited' ? 429 : 503;
        const code = result === 'disabled' ? 'support_disabled' : 'support_unavailable';
        return new Response(JSON.stringify({detail:{code}}), {
          status, headers:{'Content-Type':'application/json'},
        });
      };
      editSupport('Synthetic original request');
      document.querySelector('form').requestSubmit();
    """)
    warning = "document.body.innerText.includes('previous request may already be recorded')"
    retry = (
        "[...document.querySelectorAll('button')].find(b=>b.textContent==='Retry previous request')"
    )
    ready = "document.querySelector('form')?.getAttribute('aria-busy') === 'false'"
    until(lambda: browser.js(warning))
    assert browser.js("window.originalStatus") == 202
    for result in ("limited", "disabled", "unavailable", "network"):
        browser.js(f"nextSupportResult='{result}'; {retry}.click()")
        if result == "limited":
            until(lambda: browser.js("typeof releaseLimit === 'function'"))
            assert browser.js(warning)
            assert browser.js(f"{retry}.disabled")
            browser.js("releaseLimit()")
        until(lambda: browser.js(ready))
        assert browser.js(warning)
        assert browser.js("attempts.at(-1).key === attempts[0].key")
        assert browser.js("attempts.at(-1).body.subject === attempts[0].body.subject")
        browser.js(
            "editSupport('Synthetic edited request'); "
            "document.querySelector('form').requestSubmit()"
        )
    assert browser.js("attempts.length") == 5
    assert (
        browser.js("document.querySelector('#support-subject').value") == "Synthetic edited request"
    )
    if resolution == "receipt":
        browser.js(f"nextSupportResult='real'; {retry}.click()")
    else:
        browser.js("""
          nextSupportResult='real';
          [...document.querySelectorAll('button')]
            .find(b=>b.textContent==='Send as new request').click();
        """)
    until(lambda: browser.js("document.body.innerText.includes('Support request recorded')"))
    assert not browser.js(warning)
    assert browser.js("attempts.length") == 6
    if resolution == "receipt":
        assert browser.js("attempts.at(-1).key === attempts[0].key")
        assert browser.js("document.body.innerText.includes(originalId)")
    else:
        assert browser.js("attempts.at(-1).key !== attempts[0].key")
        assert browser.js("attempts.at(-1).body.subject") == "Synthetic edited request"
        assert not browser.js("document.body.innerText.includes(originalId)")
