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

  // Orthographic rays through a fourth-power superellipse. u is 1 at the
  // outside of the bevel, 0 at the join with the flat pane. For u⁴ + z⁴ = 1
  // the magnitude of the slope is (u/z)³. Snell's law bends the vertical ray
  // towards the inward normal, then it travels to the plane behind the glass.
  // Only the cross section needs trigonometry, never the whole rectangle.
  function crossSection(rim, depth, ior) {
    const samples = new Float32Array(257);
    const limit = rim * 1.35;
    for (let i = 1; i < samples.length; i++) {
      const u = i / 256;
      const z = Math.pow(1 - u ** 4, .25);
      const incidence = Math.atan2(u ** 3, z ** 3);
      const refraction = Math.asin(Math.sin(incidence) / ior);
      samples[i] = Math.min(limit, (depth + rim * z) * Math.tan(incidence - refraction));
    }
    return {samples, peak: Math.max(.001, ...samples)};
  }

  function displacementTexture(width, height, radius, rim, depth, ior) {
    // CSS pixels define the optics at every zoom level. A half-size map is
    // enough for this smooth profile and keeps the GPU upload small on wide docks.
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.ceil(width / 2));
    canvas.height = Math.max(1, Math.ceil(height / 2));
    const context = canvas.getContext("2d");
    if (!context) return null;
    const image = context.createImageData(canvas.width, canvas.height);
    const {samples, peak} = crossSection(rim, depth, ior);
    // Opaque neutral map, including the flat centre. Skip its pixels in the
    // distance calculation, in particular on the wide video transport.
    image.data.fill(128);
    for (let i = 3; i < image.data.length; i += 4) image.data[i] = 255;
    for (let y = 0; y < canvas.height; y++) {
      const py = (y + .5) * height / canvas.height - height / 2;
      const dy = Math.abs(py) - (height / 2 - radius);
      for (let x = 0; x < canvas.width; x++) {
        const px = (x + .5) * width / canvas.width - width / 2;
        const dx = Math.abs(px) - (width / 2 - radius);
        if (Math.max(dx, dy) <= -rim) continue;
        const cx = Math.max(0, dx), cy = Math.max(0, dy);
        const corner = Math.hypot(cx, cy);
        const distance = radius - corner - Math.min(Math.max(dx, dy), 0);
        if (distance >= rim) continue;
        const bend = samples[Math.round(256 * (1 - Math.max(0, distance) / rim))] / peak;
        const nx = corner ? cx / corner : Number(dx > dy);
        const ny = corner ? cy / corner : Number(dx <= dy);
        const i = (y * canvas.width + x) * 4;
        image.data[i] = Math.round(128 - 127 * bend * nx * Math.sign(px));
        image.data[i + 1] = Math.round(128 - 127 * bend * ny * Math.sign(py));
      }
    }
    context.putImageData(image, 0, 0);
    return {url: canvas.toDataURL("image/png"), scale: 2 * peak};
  }

  // Each channel reads the same half-resolution texture. The difference in
  // sampling distance vanishes in the flat centre. Only the backdrop is split.
  function optics(filter, scale, dispersion) {
    const outputs = [];
    for (const [i, channel] of ["red", "green", "blue"].entries()) {
      const distance = scale * (1 + (i - 1) * dispersion);
      const sample = svg("feDisplacementMap", {in: "SourceGraphic", in2: "edge",
        xChannelSelector: "R", yChannelSelector: "G", scale: distance, result: channel + "Sample"});
      if (!dispersion) { filter.append(sample); return; }
      const values = Array(20).fill(0);
      values[6 * i] = 1;
      values[18] = 1;
      filter.append(sample, svg("feColorMatrix", {in: channel + "Sample", type: "matrix",
        values: values.join(" "), result: channel}));
      outputs.push(channel);
    }
    // With disjoint channels screen is an exact sum, without tripling alpha.
    filter.append(svg("feBlend", {in: outputs[0], in2: outputs[1], mode: "screen", result: "rg"}),
                  svg("feBlend", {in: "rg", in2: outputs[2], mode: "screen"}));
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
    const depth = Math.max(0, parseFloat(style.getPropertyValue("--glass-depth")) || 11);
    const ior = Math.min(2, Math.max(1, parseFloat(style.getPropertyValue("--glass-ior")) || 1.48));
    const dispersion = Math.min(.10, Math.max(0, parseFloat(style.getPropertyValue("--glass-dispersion")) || 0));
    const size = [width, height, radius, rim, depth, ior, dispersion].join("/");
    if (lens.size === size) return;
    lens.size = size;
    const texture = displacementTexture(width, height, radius, rim, depth, ior);
    if (!texture) {
      host.removeAttribute("data-glass-ready");
      return;
    }
    // Percentages on feImage can resolve against the zero-sized definitions SVG
    // in Chromium. A missing map would translate the whole backdrop uniformly.
    for (const map of lens.live ? [lens.image, lens.live.image] : [lens.image]) {
      map.setAttribute("width", width);
      map.setAttribute("height", height);
      map.setAttribute("href", texture.url);
    }
    if (lens.optics !== texture.scale + "/" + dispersion) {
      lens.filter.replaceChildren(lens.image);
      optics(lens.filter, texture.scale, dispersion);
      if (lens.live) {
        lens.live.filter.replaceChildren(lens.live.image);
        optics(lens.live.filter, texture.scale, 0);
      }
      lens.optics = texture.scale + "/" + dispersion;
    }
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
    definitions.append(filter);
    // While video is moving, take one refracted sample instead of compositing
    // three channel buffers. CSS switches between both graphs on play/pause.
    // Both reference the very same PNG, built once per size.
    let live;
    if (host.matches(".media-transport")) {
      live = {filter: filter.cloneNode(false), image: image.cloneNode(false)};
      live.filter.id = id + "-live";
      definitions.append(live.filter);
      host.style.setProperty("--glass-live-filter", "url(#" + live.filter.id + ")");
    }
    lenses.set(host, {filter, image, live, size: "", timer: 0});
    host.style.setProperty("--glass-filter", "url(#" + id + ")");
    resize.observe(host);
  }
  function unmount(host) {
    const lens = lenses.get(host);
    if (!lens || host.isConnected) return;
    clearTimeout(lens.timer);
    resize.unobserve(host);
    lens.filter.remove();
    lens.live?.filter.remove();
    host.style.removeProperty("--glass-live-filter");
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
