// Only the native host installs the caption bridge and sets data-native-frame.
(() => {
  const root = document.documentElement;
  // A fixed dock is aligned to the frame, while the scrollbar occupies part
  // of the scrolling pane. Its content box changes even if only the scrollbar
  // appears or disappears (new page, zoom, narrower window).
  const pane = document.querySelector('main.content');
  if (pane && window.ResizeObserver) {
    new ResizeObserver(() => {
      const gutter = Math.max(0, pane.offsetWidth - pane.clientWidth);
      pane.style.setProperty('--scrollbar-width', gutter + 'px');
    }).observe(pane);
  }
  const controls = document.querySelector('.window-buttons');
  const words = {
    zh: {group:'窗口控件', minimize:'最小化', maximize:'最大化', restore:'还原', close:'关闭'},
    en: {group:'Window controls', minimize:'Minimize', maximize:'Maximize', restore:'Restore', close:'Close'}
  };
  function updateLabels() {
    const labels = root.lang.startsWith('zh') ? words.zh : words.en;
    controls.setAttribute('aria-label', labels.group);
    for (const button of controls.querySelectorAll('button')) {
      let action = button.dataset.windowAction;
      if (action === 'maximize' && root.hasAttribute('data-window-maximized')) action = 'restore';
      button.title = labels[action];
      button.setAttribute('aria-label', labels[action]);
    }
  }
  updateLabels();
  new MutationObserver(updateLabels).observe(root, {attributes:true, attributeFilter:['lang','data-window-maximized']});
  controls.addEventListener('click', event => {
    const button = event.target.closest('button[data-window-action]');
    if (button && root.hasAttribute('data-native-frame')) window.povforgeWindowAction?.(button.dataset.windowAction);
  });
  controls.closest('[data-window-titlebar]').setAttribute('data-controls-ready', '');
})();
