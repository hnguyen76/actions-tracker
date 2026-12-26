(function (root) {
  "use strict";

  // Keep the reader's place while the page redraws itself (new data, live scores, soccer polls).
  // Safari on iPhone has no CSS scroll anchoring, so a redraw that changes the height of anything above the
  // screen moved the text being read. Before the redraw, note the element on the reading line and where it
  // sits; afterwards find it again (by id or data key, then the same child path) and scroll it back.
  const ATTRS = ["data-game-id", "data-event-id", "data-source", "data-key", "data-market", "data-metric"];
  const LINES = [0.3, 0.15, 0.5, 0.05];

  // How a node looks, to find it again when the list it sits in gained or lost items above it.
  const looks = (node) => [node.tagName, node.className && String(node.className),
    (node.textContent || "").replace(/\s+/g, " ").trim().slice(0, 80)].join("|");

  function describe(el, doc) {
    const path = [], chain = [];
    for (let node = el; node && node !== doc.body && node !== doc.documentElement; node = node.parentElement) {
      if (node.id) return { id: node.id, path, chain };
      for (const attr of ATTRS) {
        const value = node.getAttribute(attr);
        if (value === null || value === undefined) continue;
        const same = [...doc.querySelectorAll("[" + attr + "]")]
          .filter((n) => n.getAttribute(attr) === value && n.tagName === node.tagName);
        return { attr, value, tag: node.tagName, nth: Math.max(0, same.indexOf(node)), path, chain };
      }
      const parent = node.parentElement;
      if (!parent) return null;
      path.unshift([...parent.children].indexOf(node));
      chain.unshift(looks(node));
    }
    return null;
  }

  function walk(node, path) {
    for (const index of path) {
      const next = node.children[index];
      if (!next) break;
      node = next;
    }
    return node;
  }

  function find(key, doc) {
    let base;
    if (key.id) base = doc.getElementById(key.id);
    else {
      const same = [...doc.querySelectorAll("[" + key.attr + "]")]
        .filter((n) => n.getAttribute(key.attr) === key.value && n.tagName === key.tag);
      base = same[key.nth] || same[0];
    }
    if (!base) return null;
    const chain = key.chain || [];
    const direct = walk(base, key.path);
    if (!chain.length || looks(direct) === chain[chain.length - 1]) return direct;
    // Items were added or removed above: find the nearest level that still looks the same and is unique
    // (a game card's text names its teams), then follow the rest of the path from there.
    for (let level = chain.length - 1; level >= 0; level--) {
      const tag = chain[level].split("|")[0];
      const matches = [...base.getElementsByTagName(tag)].filter((n) => looks(n) === chain[level]);
      if (matches.length === 1) return walk(matches[0], key.path.slice(level + 1));
    }
    return direct;
  }

  // A sticky header or the bottom bar never moves with the page, so it cannot hold the reader's place.
  function pinned(el, doc, win) {
    for (let node = el; node && node !== doc.documentElement; node = node.parentElement) {
      const position = win.getComputedStyle ? win.getComputedStyle(node).position : "";
      if (position === "fixed" || position === "sticky") return true;
    }
    return false;
  }

  function capture(doc, win) {
    if (!(win.scrollY > 0)) return null;           // at the very top the reader should see what is new
    // The first small element found on a reading line; a big box (a whole tab, a gap between columns) does not
    // say where the reader is, so try the next spot.
    for (const line of LINES) for (const across of [0.5, 0.3, 0.7]) {
      const x = win.innerWidth * across, y = win.innerHeight * line;
      const hits = doc.elementsFromPoint ? doc.elementsFromPoint(x, y) : [doc.elementFromPoint(x, y)];
      const hit = hits.find((n) => n && n !== doc.body && n !== doc.documentElement);
      if (!hit || pinned(hit, doc, win) || hit.getBoundingClientRect().height > win.innerHeight * 0.6) continue;
      const key = describe(hit, doc);
      if (key) return { key, top: hit.getBoundingClientRect().top };
    }
    return null;
  }

  function keep(update, doc = root.document, win = root) {
    const anchor = capture(doc, win);
    const style = doc.documentElement.style, previous = style.overflowAnchor;
    style.overflowAnchor = "none";                  // Chrome's own anchoring would fight the correction
    let settledAt = null;
    const settle = () => {
      if (!anchor) return;
      const node = find(anchor.key, doc);
      if (!node || !node.isConnected) return;
      const box = node.getBoundingClientRect();
      if (!box.height && !box.width) return;        // hidden after the redraw
      const delta = box.top - anchor.top;
      if (Math.abs(delta) > 0.5) win.scrollTo({ left: win.scrollX, top: win.scrollY + delta, behavior: "instant" });
      settledAt = win.scrollY;
    };
    // Text translated or parts filled in just after the redraw can move things again: settle once more,
    // unless the reader has scrolled since.
    const again = () => { if (settledAt === null || Math.abs(win.scrollY - settledAt) < 1) settle(); };
    try {
      return update();
    } finally {
      settle();
      const frame = win.requestAnimationFrame ? win.requestAnimationFrame.bind(win) : (fn) => win.setTimeout(fn, 16);
      frame(() => {
        again();
        style.overflowAnchor = previous;
        win.setTimeout(again, 250);
      });
    }
  }

  const api = Object.freeze({ keep, describe, find, capture });
  if (typeof module === "object" && module.exports) module.exports = api;
  root.ActionsReadingPlace = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
