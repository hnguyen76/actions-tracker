const test = require("node:test");
const assert = require("node:assert/strict");

const { keep } = require("../../src/actions_tracker/templates/static/reading-place.js");

// A tiny page: one list of 100-px cards under a 300-px header. Cards are laid out from their order.
function page(names, { scrollY = 500 } = {}) {
  const make = (tag, attrs = {}) => ({
    tagName: tag.toUpperCase(), className: attrs.class || "", id: attrs.id || "", children: [], parentElement: null,
    text: attrs.text || "", attrs: attrs.data || {},
    get textContent() { return this.text + this.children.map((c) => c.textContent).join(""); },
    getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; },
    get isConnected() { let n = this; while (n.parentElement) n = n.parentElement; return n === doc.documentElement; },
    getElementsByTagName(tag) {
      const out = [];
      const walk = (n) => n.children.forEach((c) => { if (c.tagName === tag) out.push(c); walk(c); });
      walk(this); return out;
    },
    getBoundingClientRect() {
      const list = doc.getElementById("list");
      const card = this.parentElement === list ? this : this.parentElement;
      const index = list.children.indexOf(card);
      const top = 300 + index * 100 + (card === this ? 0 : 40) - win.scrollY;
      return { top, bottom: top + (card === this ? 100 : 20), height: card === this ? 100 : 20, width: 300 };
    },
  });
  const append = (parent, child) => { child.parentElement = parent; parent.children.push(child); return child; };
  const doc = {
    documentElement: make("html"), body: null,
    getElementById(id) { return this.documentElement.getElementsByTagName("DIV").find((n) => n.id === id) || null; },
    querySelectorAll(selector) {
      const attr = selector.slice(1, -1);
      const all = [];
      const walk = (n) => n.children.forEach((c) => { all.push(c); walk(c); });
      walk(this.documentElement);
      return all.filter((n) => n.getAttribute(attr) !== null);
    },
    elementsFromPoint(_x, y) {
      const list = this.getElementById("list");
      const hit = list.children.find((card) => { const r = card.getBoundingClientRect(); return y >= r.top && y < r.bottom; });
      return hit ? [hit.children[0], hit, list] : [list];
    },
  };
  doc.documentElement.style = { overflowAnchor: "" };
  doc.body = append(doc.documentElement, make("body"));
  const list = append(doc.body, make("div", { id: "list" }));
  const card = (name) => {
    const node = make("details", { class: "fixture-game" });
    append(node, make("span", { text: name }));
    return node;
  };
  const win = {
    scrollX: 0, scrollY, innerWidth: 400, innerHeight: 1000, scrolls: [],
    scrollTo({ top }) { this.scrollY = top; this.scrolls.push(top); },
    getComputedStyle: () => ({ position: "static" }),
    requestAnimationFrame: (fn) => fn(), setTimeout: (fn) => fn(),
  };
  const fill = (items) => {
    list.children.forEach((c) => { c.parentElement = null; });
    list.children = [];
    items.forEach((name) => append(list, card(name)));
  };
  fill(names);
  return { doc, win, fill };
}

test("a redraw that adds games above keeps the game being read where it was", () => {
  const { doc, win, fill } = page(["A", "B", "C", "D", "E", "F", "G", "H"]);
  // The reading line (30 % of 1000 px) sits on card index 5 ("F") at scrollY 500.
  keep(() => fill(["NEW1", "NEW2", "A", "B", "C", "D", "E", "F", "G", "H"]), doc, win);
  assert.equal(win.scrollY, 700);              // two new 100-px cards above: scroll down by 200
  assert.equal(doc.documentElement.style.overflowAnchor, "");
});

test("a redraw that removes games above scrolls up by the same amount", () => {
  const { doc, win, fill } = page(["A", "B", "C", "D", "E", "F", "G", "H"]);
  keep(() => fill(["C", "D", "E", "F", "G", "H"]), doc, win);
  assert.equal(win.scrollY, 300);
});

test("nothing moves at the top of the page or when nothing changed above", () => {
  const top = page(["A", "B", "C"], { scrollY: 0 });
  keep(() => top.fill(["NEW", "A", "B", "C"]), top.doc, top.win);
  assert.deepEqual(top.win.scrolls, []);
  const same = page(["A", "B", "C", "D", "E", "F", "G", "H"]);
  keep(() => same.fill(["A", "B", "C", "D", "E", "F", "G", "H"]), same.doc, same.win);
  assert.deepEqual(same.win.scrolls, []);
});

test("the update's result is returned and errors still restore anchoring", () => {
  const { doc, win } = page(["A", "B", "C", "D", "E", "F", "G", "H"]);
  assert.equal(keep(() => 42, doc, win), 42);
  assert.throws(() => keep(() => { throw new Error("boom"); }, doc, win), /boom/);
  assert.equal(doc.documentElement.style.overflowAnchor, "");
});
