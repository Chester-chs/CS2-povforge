"""The settings page's AI assistants tab in a real browser: off until switched on, then
each kind of client's settings to copy, and the address option. The API is the fake one
of the workspace tests; /api/agent is answered by the page's own stand-in."""
import json
import os
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site  # noqa: F401

INFO = {"enabled": True, "command": "C:/Program Files/PovForge/povforge-cli.exe", "args": ["mcp"],
        "http": {"on": False, "url": "http://127.0.0.1:18765/mcp", "running": False, "error": ""}}


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_the_ai_assistants_tab_gives_each_client_its_settings(workspace_site):  # noqa: F811
    url, state = workspace_site
    state['prefs'].update(agent_access=False, agent_http=False, agent_http_port=18765)
    screenshots = os.environ.get('POVFORGE_UI_SHOTS')
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()

        def shot(name):
            if screenshots:
                Path(screenshots).mkdir(parents=True, exist_ok=True)
                page.screenshot(Path(screenshots) / name)
        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate(f"""window.app = Alpine.$data(document.body); window.sent = []; window.toasts = [];
              window.info = {json.dumps(INFO)};
              app.toast = m => toasts.push(m);
              const real = app.post.bind(app);
              app.post = async (url, body) => {{ sent.push([url, body]);
                if (url === '/api/agent') return {{...info, enabled: app.prefs.agent_access === true,
                  http: {{...info.http, on: app.prefs.agent_http === true, running: app.prefs.agent_http === true,
                         token: app.prefs.agent_http === true ? 'tok-123' : undefined,
                         url: 'http://127.0.0.1:' + app.prefs.agent_http_port + '/mcp'}}}};
                return real(url, body); }};
              app.settingsOpen = true; app.settingsTab = 'agent';""")
            assert page.wait_for("document.querySelector('#agent-access')?.checkVisibility()", 5)
            # Off: only the switch, and nothing to copy.
            assert page.evaluate("document.querySelector('#agent-access').checked") is False
            assert page.evaluate("document.querySelector('.agent-snippet')") is None
            shot('agent-1-off.png')

            page.evaluate("document.querySelector('#agent-access').click()")
            assert page.wait_for("app.prefs.agent_access === true && document.querySelector('.agent-snippet')?.checkVisibility()", 5)
            assert ['/api/prefs', {'agent_access': True}] in page.evaluate("sent")
            snippet = "document.querySelector('.agent-snippet').textContent"
            assert page.evaluate(snippet) == 'claude mcp add povforge -- "C:/Program Files/PovForge/povforge-cli.exe" mcp'
            shot('agent-2-on.png')

            def client(name):
                page.evaluate(f"app.agentClient = '{name}'")
                assert page.wait_for(f"document.querySelector('.agent-connect select').value === '{name}'", 3)
                return page.evaluate(snippet)

            assert client('codex') == ("[mcp_servers.povforge]\ncommand = 'C:/Program Files/PovForge/povforge-cli.exe'\n"
                                       'args = ["mcp"]')
            assert json.loads(client('json')) == {"mcpServers": {"povforge": {"command": INFO["command"], "args": ["mcp"]}}}
            assert json.loads(client('vscode')) == {"servers": {"povforge": {"type": "stdio", "command": INFO["command"],
                                                                              "args": ["mcp"]}}}
            functions = client('functions')
            assert functions.startswith('& "C:/Program Files/PovForge/povforge-cli.exe" agent tools --format openai')
            assert '| & "C:/Program Files/PovForge/povforge-cli.exe" agent call list_demos -' in functions
            assert 'Cherry Studio' in page.evaluate("document.querySelector('.agent-connect select').textContent")

            # The address option: the address, its token, and that it runs.
            page.evaluate("document.querySelector('#agent-http').click()")
            assert page.wait_for("app.prefs.agent_http === true && document.querySelectorAll('.agent-http .agent-snippet').length === 1", 5)
            http = json.loads(page.evaluate("document.querySelector('.agent-http .agent-snippet').textContent"))
            assert http == {"mcpServers": {"povforge": {"url": "http://127.0.0.1:18765/mcp",
                                                        "headers": {"Authorization": "Bearer tok-123"}}}}
            assert page.wait_for("document.querySelector('.agent-state').textContent === '运行中'", 3)
            page.evaluate("(i => { i.value = '80'; i.dispatchEvent(new Event('change')); })(document.querySelector('.agent-port'))")
            assert page.evaluate("toasts.at(-1)") == '端口要在 1024 到 65535 之间。'
            page.evaluate("(i => { i.value = '19000'; i.dispatchEvent(new Event('change')); })(document.querySelector('.agent-port'))")
            assert page.wait_for("document.querySelector('.agent-http .agent-snippet').textContent.includes('19000')", 5)
            page.evaluate("document.querySelector('.agent-config .btn').click()")
            assert page.wait_for("toasts.includes('已复制')", 3)
            page.evaluate("app.setAppearance('dark')")
            assert page.wait_for("document.documentElement.dataset.theme === 'dark' || app.prefs.appearance === 'dark'", 3)
            shot('agent-3-address-dark.png')
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()
