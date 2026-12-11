"""Exercise the shipped controls in Edge. Only the workspace API and GPU availability are simulated."""
from contextlib import contextmanager

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site

pytestmark = pytest.mark.skipif(cdp.find_browser() is None, reason="Edge/Chrome required")


def _media(page, **overrides):
    # A Windows runner may already request reduced motion. Each CDP call
    # replaces all overrides, so keep the other preferences explicit too.
    features = {"prefers-reduced-motion": "no-preference", "prefers-reduced-transparency": "no-preference",
                "forced-colors": "none", **overrides}
    page.call("Emulation.setEmulatedMedia", features=[dict(name=k, value=v) for k, v in features.items()])


def _diagnostics(page):
    return page.evaluate("""({
        errors: window.uiErrors, probed: !!window.probed, theme: document.documentElement.dataset.liquid,
        limits: ['prefers-reduced-motion: reduce','prefers-reduced-transparency: reduce','forced-colors: active']
            .filter(query => matchMedia('(' + query + ')').matches),
        scripts: performance.getEntriesByType('resource').filter(e => e.name.includes('liquid')).map(e => e.name)
    })""")


@contextmanager
def _workspace(url, graphics=None):
    with cdp.Browser(size=(1280, 900)) as browser:
        page = browser.page()
        try:
            page.call("Page.enable")
            if graphics:
                _media(page)
            page.call("Page.addScriptToEvaluateOnNewDocument", source="""
                window.uiErrors = [];
                addEventListener('error', e => uiErrors.push(e.message));
                addEventListener('unhandledrejection', e => uiErrors.push(String(e.reason)));
            """)
            if graphics == "unavailable":
                page.call("Page.addScriptToEvaluateOnNewDocument", source="""
                    const original = HTMLCanvasElement.prototype.getContext;
                    HTMLCanvasElement.prototype.getContext = function(kind, ...args) {
                        if (kind === 'webgl2') { window.probed = true; return null; }
                        return original.call(this, kind, ...args);
                    };
                """)
            elif graphics:
                # A headless runner may use SwiftShader. Exercise both branches with the real
                # WebGL2 context, replacing only its UNMASKED_RENDERER_WEBGL string.
                if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
                    pytest.skip("This browser cannot create a WebGL2 context")
                renderer = "Microsoft Basic Render Driver" if graphics == "software" else "Test GPU"
                page.call("Page.addScriptToEvaluateOnNewDocument", source=f"""
                    const proto = WebGL2RenderingContext.prototype, original = proto.getParameter;
                    proto.getParameter = function(key) {{
                        if (key === 0x9246) {{
                            window.probed = true;
                            return '{renderer}';
                        }}
                        return original.call(this, key);
                    }};
                    const create = proto.createProgram;
                    proto.createProgram = function() {{
                        window.lensContext = this;
                        return create.call(this);
                    }};
                """)
            page.call("Page.navigate", url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5 && "
                                 "document.querySelector('.add-demo-files')?.checkVisibility() && "
                                 "!document.querySelector('.add-demo-files').disabled", 25), page.evaluate(
                "[window.uiErrors, document.readyState, document.body?.innerText.slice(0,200)]")
            page.evaluate("""
                window.app = Alpine.$data(document.body);
                window.addFiles = document.querySelector('.add-demo-files');
                window.ready = host => host?.hasAttribute('data-liquid-ready') &&
                    !!host.querySelector('canvas.liquid-lens');
            """)
            yield page
            assert page.evaluate("uiErrors") == []
        finally:
            page.close()


def _key(page, key, code, number):
    for event in ("keyDown", "keyUp"):
        page.call("Input.dispatchKeyEvent", type=event, key=key, code=code,
                  windowsVirtualKeyCode=number, nativeVirtualKeyCode=number)


def _accessible(page, selector):
    root = page.call("DOM.getDocument")["root"]
    node = page.call("DOM.querySelector", nodeId=root["nodeId"], selector=selector)
    ax = page.call("Accessibility.getPartialAXTree", nodeId=node["nodeId"], fetchRelatives=False)["nodes"][0]
    assert not ax["ignored"], (selector, ax.get("ignoredReasons"))
    checked = next((p["value"]["value"] for p in ax["properties"] if p["name"] == "checked"), None)
    return ax["role"]["value"], ax["name"]["value"], checked


@pytest.mark.parametrize("graphics", ["unavailable", "software", "accelerated"])
def test_controls_keep_native_focus_state_and_labels(workspace_site, graphics):
    url, state = workspace_site
    with _workspace(url, graphics) as page:
        enhanced = graphics == "accelerated"

        def check_lens(host):
            if enhanced:
                assert page.wait_for(f"ready({host})", 8)
                assert page.evaluate(f"""(() => {{
                    const lens = {host}.querySelector('canvas.liquid-lens');
                    return lens.getAttribute('aria-hidden') === 'true' && lens.tabIndex === -1 &&
                           getComputedStyle(lens).pointerEvents === 'none';
                }})()""")
            else:
                assert not page.evaluate("document.querySelector('[data-liquid-ready],canvas.liquid-lens') !== null")

        assert page.wait_for("window.probed", 8), _diagnostics(page)
        check_lens("addFiles")
        assert _accessible(page, ".add-demo-files") == ("button", page.evaluate("app.t('addDemoFiles')"), None)
        page.evaluate("""window.clicks = 0; addFiles.addEventListener('click', () => clicks++);
                         document.querySelector('.match-batch-toggle').focus()""")
        _key(page, "Tab", "Tab", 9)
        assert page.evaluate("document.activeElement === addFiles && addFiles.matches(':focus-visible') && "
                             "getComputedStyle(addFiles).outlineStyle !== 'none'")
        _key(page, " ", "Space", 32)
        assert page.wait_for("clicks === 1 && !app.libraryRefreshing", 5)

        page.evaluate("app.openSettings('general')", await_promise=True)
        assert page.wait_for("document.querySelector('.settings-page .segmented')?.checkVisibility()", 5)
        page.evaluate("window.language = document.querySelector('.settings-page .segmented'); language.scrollIntoView()")
        check_lens("language")
        assert _accessible(page, ".settings-page .segmented")[0:2] == ("radiogroup", page.evaluate("app.t('language')"))
        page.evaluate("language.querySelector('[aria-checked=true]').focus()")
        _key(page, "ArrowRight", "ArrowRight", 39)
        assert page.wait_for("app.lang === 'en' && document.activeElement.textContent === 'English'", 5)
        assert _accessible(page, ".settings-page .segmented [aria-checked=true]") == ("radio", "English", "true")

        page.evaluate("app.openSettings('saving')", await_promise=True)
        assert page.wait_for("document.querySelector('#by-player')?.checkVisibility()", 5)
        page.evaluate("window.byPlayer = document.querySelector('#by-player'); byPlayer.focus()")
        check_lens("byPlayer.closest('.liquid-track')")
        role, name, checked = _accessible(page, "#by-player")
        assert role == "checkbox" and page.evaluate("app.t('byPlayer')") in name and checked == "true"
        _key(page, " ", "Space", 32)
        assert page.wait_for("!byPlayer.checked && !app.prefsSaving", 5)
        assert state["prefs"]["by_player"] is False
        # The label's example folder changes when the per-player option is disabled.
        role, name, checked = _accessible(page, "#by-player")
        assert role == "checkbox" and page.evaluate("app.t('byPlayer')") in name and checked == "false"


def test_liquid_accent_repaint_and_accessibility_fallback(workspace_site):
    url, state = workspace_site
    state["prefs"]["accent"] = "blue"
    with _workspace(url, "accelerated") as page:
        assert page.wait_for("ready(addFiles)", 8), _diagnostics(page)
        page.evaluate("""
            window.redMinusBlue = () => {
                const lens = addFiles.querySelector('canvas.liquid-lens');
                if (!lens?.width) return 0;
                const [r,,b] = lens.getContext('2d').getImageData(lens.width/2, lens.height/2, 1, 1).data;
                return r - b;
            };
        """)
        assert page.wait_for("redMinusBlue() < -20", 5)
        page.evaluate("app.setAccent('red')")
        assert page.wait_for("redMinusBlue() > 20", 5)
        page.evaluate("app.setAppearance('auto')")
        _media(page, **{"prefers-color-scheme": "dark"})
        assert page.wait_for("document.documentElement.dataset.theme === 'auto' && "
                             "document.documentElement.dataset.liquid === 'dark' && ready(addFiles)", 5)
        for name, value in (("prefers-reduced-motion", "reduce"), ("prefers-reduced-transparency", "reduce"),
                            ("forced-colors", "active")):
            _media(page, **{name: value})
            assert page.wait_for("!document.querySelector('[data-liquid-ready],canvas.liquid-lens')", 5), name
            assert page.evaluate("addFiles.checkVisibility() && !addFiles.disabled")
            _media(page)
            assert page.wait_for("ready(addFiles)", 8), name
        # Lose the shared engine context, not the short-lived GPU probe.
        page.evaluate("window.lensContext.getExtension('WEBGL_lose_context').loseContext()")
        assert page.wait_for("!document.querySelector('[data-liquid-ready],canvas.liquid-lens')", 5)
        page.evaluate("addFiles.focus()")
        assert page.evaluate("document.activeElement === addFiles && !addFiles.disabled")


def test_demo_upgrade_notice_has_room_and_keeps_its_states(workspace_site):
    url, state = workspace_site
    state["inspection_overrides"] = {"C:/Demos/match-0.dem": {"upgrade": "needed", "demo_version": "1.40.3.0"}}
    with _workspace(url) as page:
        page.evaluate("document.querySelector('.demo-card').click()")
        assert page.wait_for("document.querySelector('.demo-upgrade[role=status] button')?.checkVisibility()", 6)
        page.evaluate("window.notice = document.querySelector('.demo-upgrade')")
        assert page.evaluate("""(() => {
            const s = getComputedStyle(notice);
            return [s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft, s.rowGap];
        })()""") == ["14px", "16px", "16px", "16px", "8px"]
        page.evaluate("app.upgradingDemo = app.lastPath")
        assert page.wait_for("notice.querySelector('button').disabled && notice.querySelector('.spinner').checkVisibility()", 4)
        page.evaluate("app.upgradingDemo = ''; app.setLang('en'); app.demo.upgrade = 'unsupported'")
        assert page.wait_for("notice.checkVisibility() && !notice.querySelector('button').checkVisibility() && "
                             "!notice.querySelector('a').checkVisibility() && notice.scrollWidth <= notice.clientWidth", 4)


def test_appearance_drag_only_updates_preview_until_commit(workspace_site):
    url, _ = workspace_site
    with _workspace(url) as page:
        page.evaluate("app.openSettings('appearance')", await_promise=True)
        assert page.wait_for("document.querySelector('#glass-transparency')?.checkVisibility()", 5)
        # A change to the root style invalidates all WebGL views. Dragging should not do it.
        page.evaluate("""
            window.slider = document.querySelector('#glass-transparency');
            window.preview = document.querySelector('.glass-preview-pane');
            window.density = el => getComputedStyle(el).getPropertyValue('--glass-density').trim();
            for (let value = 5; value <= 80; value += 5) {
                slider.value = value;
                slider.dispatchEvent(new Event('input', {bubbles:true}));
            }
        """)
        assert page.evaluate("[density(preview), density(document.documentElement)]") == ["20%", "100%"]
        page.evaluate("slider.dispatchEvent(new Event('change', {bubbles:true}))")
        assert page.wait_for("density(document.documentElement) === '20%' && !app.prefsSaving", 5)
