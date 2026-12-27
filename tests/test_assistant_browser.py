"""The chat inside PovForge in a real browser: the sidebar entry, the setup it asks for first,
the settings rows (provider by company, a key sent once and shown only by its last four
characters, models, test), a question whose tool calls and answer arrive while the page
polls, and a recording start that waits for the user's click. /api/assistant is answered
by a stand-in in the page; the engine behind it has its own tests (test_assistant.py)."""
import os
from pathlib import Path

import pytest

from povforge import cdp
from test_workspace_browser import workspace_site  # noqa: F401

KEY = "sk-browser-0123456789ABCD"
STAND_IN = r"""
window.app = Alpine.$data(document.body); window.sent = []; window.toasts = [];
app.toast = m => toasts.push(m);
const copy = x => JSON.parse(JSON.stringify(x));
window.fake = { version: 0, steps: [], info: { settings_revision: 7, provider: 'deepseek', model: 'deepseek-flash', url: 'https://api.deepseek.com',
  providers: [
    {id: 'deepseek', name: 'DeepSeek（深度求索）', url: 'https://api.deepseek.com', models: ['deepseek-flash', 'deepseek-v4-pro'],
     keys: 'https://platform.deepseek.com/api_keys', key: true, kind: 'openai', note: '', saved: ''},
    {id: 'claude', name: 'Anthropic Claude', url: 'https://api.anthropic.com', models: ['claude-opus-5-5'],
     keys: 'https://platform.claude.com/', key: true, kind: 'anthropic', note: '', saved: ''},
    {id: 'ollama', name: 'Ollama', url: 'http://127.0.0.1:11434/v1', models: [], keys: 'https://ollama.com/download',
     key: false, kind: 'openai', note: '', saved: ''}],
  chat: {id: '', busy: false, items: [], version: 0}}};
const bump = () => { fake.info.chat.version = ++fake.version; };
const real = app.post.bind(app);
app.post = async (url, body) => {
  sent.push([url, body]);
  const info = fake.info, chat = info.chat;
  if (url === '/api/assistant') return copy(info);
  if (url === '/api/assistant/key') {
    if (body.url !== info.url || body.settings_revision !== info.settings_revision)
      throw Error('Key is missing its address or revision');
    info.settings_revision++;
    info.providers.find(p => p.id === body.provider).saved = '••••' + body.key.slice(-4);
    return copy(info);
  }
  if (url === '/api/assistant/settings') {
    if (['provider','url','model','settings_revision'].some(k => body.expected?.[k] !== info[k]))
      throw Error('Settings must target the provider, address and model shown in this window');
    info.settings_revision++;
    if (body.provider) {
      info.provider = body.provider;
      info.url = info.providers.find(p => p.id === body.provider).url;
    }
    if ('model' in body) info.model = body.model;
    if ('url' in body) info.url = body.url;
    info.loopback = new URL(info.url).hostname === '127.0.0.1';
    return copy(info);
  }
  if (url === '/api/assistant/test') return {ok: true};
  if (url === '/api/assistant/models') return {models: ['deepseek-flash', 'deepseek-v4-pro', 'deepseek-coder']};
  if (url === '/api/assistant/send') {
    Object.assign(chat, {id: 'c1', busy: true});
    chat.items.push({id: 1, kind: 'user', text: body.text}); bump();
    fake.steps = [
      c => c.items.push({id: 2, kind: 'tool', name: 'list_demos', zh: '查找 demo', en: 'Looking for demos', detail: '“mirage”', state: 'running', error: ''}),
      c => { c.items[1].state = 'done'; c.items.push({id: 3, kind: 'assistant', text: '找到 2 场 Mirage。', thinking: false, done: true}); },
      c => c.items.push({id: 4, kind: 'tool', name: 'start_queue', zh: '开始录制', en: 'Start recording', detail: '', state: 'waiting', error: '',
                         ask: {zh: '开始录制队列里等待的 1 个任务？录制时会自动打开 CS2，期间不能玩游戏。', en: 'Start recording?'}}),
    ];
    return copy(chat);
  }
  if (url === '/api/assistant/chat') { const step = fake.steps.shift(); if (step) { step(chat); bump(); } return copy(chat); }
  if (url === '/api/assistant/confirm') {
    const item = chat.items.find(i => i.id === body.item);
    item.state = body.allow ? 'done' : 'declined';
    chat.items.push({id: 5, kind: 'assistant', text: '好的，已经开始录制。', thinking: false, done: true});
    chat.busy = false; bump(); return copy(chat);
  }
  if (url === '/api/assistant/reset') { info.chat = {id: '', busy: false, items: [], version: ++fake.version}; return copy(info.chat); }
  return real(url, body);
};
"""


@pytest.mark.skipif(cdp.find_browser() is None, reason='Edge/Chrome required')
def test_the_chat_asks_for_setup_then_answers_and_waits_for_the_users_click(workspace_site):  # noqa: F811
    url, state = workspace_site
    screenshots = os.environ.get('POVFORGE_UI_SHOTS')
    with cdp.Browser(size=(1264, 900)) as browser:
        page = browser.page()

        def shot(name):
            if screenshots:
                Path(screenshots).mkdir(parents=True, exist_ok=True)
                page.screenshot(Path(screenshots) / name)

        def visible(selector):
            return page.evaluate(f"!!document.querySelector({selector!r})?.checkVisibility()")

        try:
            page.call('Page.enable')
            page.call('Page.addScriptToEvaluateOnNewDocument',
                      source="window.uiErrors=[];window.addEventListener('error',e=>uiErrors.push(e.message))")
            page.call('Page.navigate', url=url)
            assert page.wait_for("document.querySelectorAll('.demo-card').length === 5", 15)
            page.evaluate(STAND_IN)

            # The sidebar entry opens the chat, which first asks for a provider and key.
            page.evaluate("document.querySelector('.assistant-tab').click()")
            assert page.wait_for("document.querySelector('.assistant-needs-setup')?.checkVisibility()", 5)
            assert page.evaluate("document.querySelector('.assistant-tab').getAttribute('aria-selected')") == 'true'
            assert page.evaluate("document.querySelector('.chat-input').disabled") is True
            assert page.evaluate("document.querySelector('.assistant-who').textContent") == 'DeepSeek（深度求索） · deepseek-flash'
            shot('assistant-1-needs-setup.png')

            page.evaluate("document.querySelector('.assistant-needs-setup .btn').click()")
            assert page.wait_for("app.settingsTab === 'agent' && document.querySelector('#assistant-provider')?.checkVisibility()", 5)
            assert page.evaluate("[...document.querySelectorAll('#assistant-provider option')].map(o => o.value)") == \
                ['deepseek', 'claude', 'ollama']
            assert visible('#agent-access')              # the MCP part is still there, below
            # The key goes to the app once; the page keeps only its last four characters.
            page.evaluate(f"(i => {{ i.value = '{KEY}'; i.dispatchEvent(new Event('input')); }})(document.querySelector('#assistant-key'))")
            page.evaluate("document.querySelector('.assistant-key-row .btn').click()")
            assert page.wait_for("app.assistantProvider?.saved === '••••ABCD'", 5)
            assert page.evaluate("document.querySelector('#assistant-key').value") == ''
            assert page.evaluate("app.assistantKeyDraft") == ''
            assert '已保存（••••ABCD）' in page.evaluate("document.querySelector('.assistant-key-row small').textContent")
            assert page.evaluate("sent.filter(s => s[0] === '/api/assistant/key').length") == 1
            assert KEY not in page.evaluate("document.documentElement.outerHTML + JSON.stringify(app.assistantInfo)")
            assert page.evaluate("toasts.at(-1)") == 'API Key 已加密保存。'
            page.evaluate("[...document.querySelectorAll('.assistant-settings .btn')].find(b => b.textContent === '获取模型列表').click()")
            assert page.wait_for("app.assistantModelChoices.includes('deepseek-coder')", 5)
            page.evaluate("[...document.querySelectorAll('.assistant-settings .btn')].find(b => b.textContent === '测试').click()")
            assert page.wait_for("document.querySelector('.assistant-test').dataset.state === 'ok'", 5)
            assert page.evaluate("document.querySelector('.assistant-test').textContent") == '连接正常，可以开始提问。'
            # No draft or fetched model from the previous provider should survive a change.
            page.evaluate("app.assistantKeyDraft = 'unsaved-fixture'")
            page.evaluate("(s => { s.value = 'ollama'; s.dispatchEvent(new Event('change')); })(document.querySelector('#assistant-provider'))")
            assert page.wait_for("app.assistantInfo.provider === 'ollama' && !document.querySelector('.assistant-key-row').checkVisibility()", 5)
            assert page.evaluate("app.assistantKeyDraft === '' && !app.assistantModelChoices.includes('deepseek-coder')")
            assert '本机接口' in page.evaluate("app.assistantPrivacy")
            page.evaluate("""window.mockPost = app.post;
                window.oldInfo = JSON.parse(JSON.stringify(app.assistantInfo));
                window.pendingInfo = new Promise(resolve => { window.resolveOld = () => resolve(window.oldInfo) });
                app.post = (url, body) => url === '/api/assistant' ? window.pendingInfo : window.mockPost(url,body);
                window.olderSettings = app.loadAssistant();
            """)
            page.evaluate("app.setAssistant({url:'https://mock.invalid/v1'})", await_promise=True)
            page.evaluate("app.post = mockPost")
            page.evaluate("window.resolveOld(); window.olderSettings", await_promise=True)
            assert page.wait_for("app.assistantPrivacy.includes('远程接口 https://mock.invalid/v1')", 3)
            assert '本机接口' not in page.evaluate("document.querySelector('.assistant-settings .note-row').textContent")
            page.evaluate("(s => { s.value = 'deepseek'; s.dispatchEvent(new Event('change')); })(document.querySelector('#assistant-provider'))")
            assert page.wait_for("app.assistantInfo.provider === 'deepseek'", 5)
            page.evaluate("app.assistantKeyDraft = 'unsaved-draft'; fake.info.url = 'https://changed.invalid/v1'; app.loadAssistant()", await_promise=True)
            assert page.evaluate("app.assistantKeyDraft === '' && app.assistantInfo.url === 'https://changed.invalid/v1'")
            page.evaluate("fake.info.url = 'https://api.deepseek.com'; app.loadAssistant()", await_promise=True)
            shot('assistant-2-settings.png')

            # Back to the chat: Shift+Enter is a new line, Enter sends.
            page.evaluate("document.querySelector('.assistant-tab').click()")
            assert page.wait_for("!document.querySelector('.chat-input').disabled && document.querySelector('.chat-empty').checkVisibility()", 5)
            assert page.evaluate("document.querySelectorAll('.chat-empty .chip').length") == 3
            page.evaluate("""(i => { i.value = '我有哪些 mirage 的 demo？'; i.dispatchEvent(new Event('input'));
                              i.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', shiftKey: true, bubbles: true})); })
                             (document.querySelector('.chat-input'))""")
            assert page.evaluate("sent.some(s => s[0] === '/api/assistant/send')") is False
            page.evaluate("document.querySelector('.chat-input').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
            assert page.evaluate("['models','test','send'].every(k=>sent.some(([u,b])=>u==='/api/assistant/'+k && b.provider==='deepseek' && b.url==='https://api.deepseek.com'))")
            assert page.evaluate("sent.find(([u])=>u==='/api/assistant/send')[1].settings_revision === fake.info.settings_revision")
            assert page.evaluate("sent.find(([u])=>u==='/api/assistant/send')[1].model === fake.info.model")
            assert page.wait_for("document.querySelector('.chat-item-user .bubble')?.textContent === '我有哪些 mirage 的 demo？'", 5)
            assert page.evaluate("app.assistantText") == ''
            if not page.wait_for("document.querySelector('.chat-confirm')?.checkVisibility()", 8):
                raise AssertionError(page.evaluate("JSON.stringify({chat: app.assistantChat, polling: app.assistantPolling, left: fake.steps.length, sent: sent.map(s => s[0]), errors: uiErrors})"))
            assert page.evaluate("document.querySelector('.chat-item-assistant .bubble').textContent") == '找到 2 场 Mirage。'
            assert page.evaluate("[...document.querySelectorAll('.chat-tool b')].map(b => b.textContent)") == ['查找 demo', '开始录制']
            assert page.evaluate("document.querySelector('.chat-item[data-state=\"done\"] small').textContent") == '“mirage”'
            assert 'CS2' in page.evaluate("document.querySelector('.chat-confirm p').textContent")
            assert visible('.chat-stop') and not visible('.chat-send')
            assert page.evaluate("document.querySelector('.assistant-tab .busy-dot').checkVisibility()") is True
            shot('assistant-3-confirm.png')

            page.evaluate("document.querySelector('.chat-confirm .btn.primary').click()")
            assert page.wait_for("!app.assistantChat.busy && document.querySelectorAll('.chat-item-assistant').length === 2", 5)
            assert ['/api/assistant/confirm', {'item': 4, 'allow': True}] in page.evaluate("sent")
            assert page.evaluate("[...document.querySelectorAll('.chat-item-assistant .bubble')].at(-1).textContent") == '好的，已经开始录制。'
            # The buttons swap on the next redraw: a slow runner can look before it happens.
            assert page.wait_for("document.querySelector('.chat-send')?.checkVisibility()"
                                 " && !document.querySelector('.chat-confirm')?.checkVisibility()", 5)
            assert '会发给 DeepSeek（深度求索）' in page.evaluate("document.querySelector('.chat-privacy').textContent")
            page.evaluate("app.setAppearance('dark')")
            assert page.wait_for("document.documentElement.dataset.theme === 'dark' || app.prefs.appearance === 'dark'", 3)
            shot('assistant-4-answered-dark.png')

            page.evaluate("document.querySelector('.assistant-new').click()")
            assert page.wait_for("document.querySelectorAll('.chat-item').length === 0 && document.querySelector('.chat-empty').checkVisibility()", 5)
            assert page.evaluate('uiErrors') == []
        finally:
            page.close()
