/* A small displacement texture describes the rounded edge, never the content
   underneath it. Scrolling and video frames are sampled by the compositor. */
(() => {
  const chromium = /(?:Chrome|Chromium)\//.test(navigator.userAgent);
  if (!chromium || !window.ResizeObserver || !window.CSS?.supports("backdrop-filter", "url(#lens)")) return;

  const svgNS = "http://www.w3.org/2000/svg";
  const selector = ".glass-surface, .workspace-sheet";
  const lenses = new Map();
  let serial = 0;

  function svg(name, attributes) {
    const element = document.createElementNS(svgNS, name);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    return element;
  }
  const definitions = svg("svg", {class: "glass-filter-definitions", "aria-hidden": "true", focusable: "false"});
  document.body.append(definitions);

  function displacementTexture(width, height, radius, rim) {
    // CSS pixels define the optics at every zoom level. A half-size map is
    // enough for this smooth profile and keeps the GPU upload small on wide docks.
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.ceil(width / 2));
    canvas.height = Math.max(1, Math.ceil(height / 2));
    const context = canvas.getContext("2d");
    if (!context) return null;
    const image = context.createImageData(canvas.width, canvas.height);
    for (let y = 0; y < canvas.height; y++) {
      const py = (y + .5) * height / canvas.height - height / 2;
      const dy = Math.abs(py) - (height / 2 - radius);
      for (let x = 0; x < canvas.width; x++) {
        const px = (x + .5) * width / canvas.width - width / 2;
        const dx = Math.abs(px) - (width / 2 - radius);
        const cx = Math.max(0, dx), cy = Math.max(0, dy);
        const corner = Math.hypot(cx, cy);
        const distance = radius - corner - Math.min(Math.max(dx, dy), 0);
        const t = Math.min(1, Math.max(0, 1 - distance / rim));
        const bend = t * t * (3 - 2 * t);
        const nx = corner ? cx / corner : Number(dx > dy);
        const ny = corner ? cy / corner : Number(dx <= dy);
        const i = (y * canvas.width + x) * 4;
        image.data[i] = Math.round(128 - 127 * bend * nx * Math.sign(px));
        image.data[i + 1] = Math.round(128 - 127 * bend * ny * Math.sign(py));
        image.data[i + 2] = 128;
        image.data[i + 3] = 255;
      }
    }
    context.putImageData(image, 0, 0);
    return canvas.toDataURL("image/png");
  }

  function fit(host) {
    const lens = lenses.get(host);
    if (!lens || !host.isConnected) return;
    const bounds = host.getBoundingClientRect();
    if (bounds.width < 2 || bounds.height < 2) return; // Alpine can mount a hidden view.
    const style = getComputedStyle(host);
    const width = bounds.width;
    // Long lists lens only their two narrow lips. Both use one width-matched
    // map, even as hundreds of rows are added or their order changes.
    const height = parseFloat(style.getPropertyValue("--glass-lip-height")) || bounds.height;
    const radius = Math.min(parseFloat(style.borderTopLeftRadius) || 0, width / 2, height / 2);
    const rim = Math.min(parseFloat(style.getPropertyValue("--glass-rim")) || 8, width / 2, height / 2);
    const depth = parseFloat(style.getPropertyValue("--glass-depth")) || 11;
    const size = [width, height, radius, rim, depth].join("/");
    if (lens.size === size) return;
    lens.size = size;
    const texture = displacementTexture(width, height, radius, rim);
    if (!texture) {
      host.removeAttribute("data-glass-ready");
      return;
    }
    // Percentages on feImage can resolve against the zero-sized definitions SVG
    // in Chromium. A missing map would translate the whole backdrop uniformly.
    lens.image.setAttribute("width", width);
    lens.image.setAttribute("height", height);
    lens.image.setAttribute("href", texture);
    lens.displace.setAttribute("scale", depth * 2);
    host.setAttribute("data-glass-ready", "");
  }
  const resize = new ResizeObserver(entries => {
    for (const {target} of entries) {
      const lens = lenses.get(target);
      if (!lens) continue;
      clearTimeout(lens.timer);
      // Keep the existing texture stretched during a native window drag.
      // A newly visible control gets its first map immediately.
      if (lens.size) lens.timer = setTimeout(() => fit(target), 70);
      else fit(target);
    }
  });
  function mount(host) {
    if (lenses.has(host)) return;
    const id = "pov-lens-" + ++serial;
    const filter = svg("filter", {id, x: "0%", y: "0%", width: "100%", height: "100%",
                                  "color-interpolation-filters": "sRGB"});
    const image = svg("feImage", {x: 0, y: 0, preserveAspectRatio: "none", result: "edge"});
    const displace = svg("feDisplacementMap", {in: "SourceGraphic", in2: "edge", xChannelSelector: "R", yChannelSelector: "G"});
    filter.append(image, displace);
    definitions.append(filter);
    lenses.set(host, {filter, image, displace, size: "", timer: 0});
    host.style.setProperty("--glass-filter", "url(#" + id + ")");
    resize.observe(host);
  }
  function unmount(host) {
    const lens = lenses.get(host);
    if (!lens || host.isConnected) return;
    clearTimeout(lens.timer);
    resize.unobserve(host);
    lens.filter.remove();
    host.removeAttribute("data-glass-ready");
    host.style.removeProperty("--glass-filter");
    lenses.delete(host);
  }
  function visit(node, action) {
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    if (node.matches(selector)) action(node);
    node.querySelectorAll(selector).forEach(action);
  }
  document.querySelectorAll(selector).forEach(mount);
  new MutationObserver(records => {
    for (const record of records) {
      record.addedNodes.forEach(node => visit(node, mount));
      record.removedNodes.forEach(node => visit(node, unmount));
    }
  }).observe(document.body, {childList: true, subtree: true});
})();
