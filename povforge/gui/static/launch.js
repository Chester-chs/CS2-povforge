// The first window paints the brand while the library and setup checks run.
// Restoring the existing tray window never navigates or re-runs this script.
(() => {
  const layer = document.querySelector('.launch');
  const motion = matchMedia('(prefers-reduced-motion: reduce)');
  const navigation = performance.getEntriesByType('navigation')[0];
  if (motion.matches || (navigation && navigation.type !== 'navigate')) {
    layer.remove();
    return;
  }

  const events = new AbortController();
  const options = {signal: events.signal};
  const timeout = setTimeout(dismiss, 2600); // Also recover if CSS never loads.
  function dismiss() {
    clearTimeout(timeout);
    events.abort();
    layer.remove();
  }
  layer.addEventListener('animationend', event => {
    if (event.animationName === 'launch-out') dismiss();
  }, options);
  layer.addEventListener('click', dismiss, options);
  window.addEventListener('keydown', event => {
    if (event.key === 'Escape' || event.key === 'Tab') dismiss();
  }, options);
  motion.addEventListener('change', dismiss, options);
  layer.hidden = false;
})();
