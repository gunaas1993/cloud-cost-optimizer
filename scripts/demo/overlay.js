// The demo video's overlay: a cursor, click ripples, captions, title cards, and a code viewer.
// record_demo.py injects it into every page and calls window.__cco from Python.
(() => {
  if (window.__cco) return;
  const css = `
  #cco-layer{position:fixed;inset:0;width:100vw;height:100vh;max-width:none;max-height:none;margin:0;
    padding:0;border:0;background:transparent;overflow:visible;pointer-events:none;color:inherit}
  #cco-cursor{position:fixed;left:0;top:0;width:30px;height:30px;z-index:2147483647;
    pointer-events:none;transform:translate(720px,420px);
    transition:transform .75s cubic-bezier(.45,0,.2,1);filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))}
  .cco-ripple{position:fixed;width:44px;height:44px;margin:-22px 0 0 -22px;border-radius:50%;
    border:3px solid #0ea5e9;z-index:2147483646;pointer-events:none;animation:cco-ripple .6s ease-out forwards}
  @keyframes cco-ripple{from{transform:scale(.3);opacity:1}to{transform:scale(1.6);opacity:0}}
  #cco-caption{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);max-width:1180px;
    background:rgba(15,42,74,.95);color:#fff;font:600 21px/1.35 Inter,system-ui,-apple-system,sans-serif;
    padding:14px 24px;border-radius:14px;box-shadow:0 12px 32px rgba(15,23,42,.35);
    z-index:2147483645;pointer-events:none;opacity:0;transition:opacity .3s}
  #cco-caption .step{display:inline-block;background:#38bdf8;color:#0f2a4a;font-weight:800;
    border-radius:999px;padding:0 11px;margin-right:12px;font-size:17px;vertical-align:2px}
  #cco-caption .sub{display:block;font-weight:400;font-size:17px;color:#cbd5e1;margin-top:5px}
  #cco-badge{position:fixed;left:14px;bottom:14px;z-index:2147483644;pointer-events:none;
    font:600 12px/1 system-ui,sans-serif;color:#0f2a4a;background:rgba(224,242,254,.95);
    border:1px solid #7dd3fc;border-radius:999px;padding:6px 10px}
  #cco-card{position:fixed;inset:0;z-index:2147483643;display:flex;flex-direction:column;
    align-items:center;justify-content:center;gap:14px;text-align:center;color:#fff;
    background:radial-gradient(circle at 30% 20%,#1e4e8c,#0f2a4a 70%);
    font-family:Inter,system-ui,-apple-system,sans-serif;opacity:0;transition:opacity .6s;pointer-events:none}
  #cco-card h1{font-size:54px;margin:0;font-weight:800;letter-spacing:-.5px}
  #cco-card h2{font-size:26px;margin:0;font-weight:500;color:#bae6fd}
  #cco-card p{font-size:20px;margin:0;color:#e2e8f0}
  #cco-card .chips{display:flex;gap:10px;margin-top:16px;flex-wrap:wrap;justify-content:center}
  #cco-card .chip{border:1px solid #7dd3fc;border-radius:999px;padding:6px 14px;font-size:17px;color:#e0f2fe}
  #cco-code{position:fixed;left:110px;right:110px;top:56px;bottom:132px;z-index:2147483640;
    display:flex;flex-direction:column;background:#0b1220;border-radius:14px;overflow:hidden;
    box-shadow:0 24px 60px rgba(15,23,42,.55);opacity:0;transition:opacity .35s}
  #cco-code header{padding:12px 18px;background:#16213a;color:#93c5fd;font:600 15px ui-monospace,Menlo,monospace}
  #cco-code pre{margin:0;padding:14px 0;overflow:hidden;flex:1;color:#e2e8f0;
    font:13.5px/1.55 ui-monospace,SFMono-Regular,Menlo,monospace}
  #cco-code .ln{display:block;padding:0 20px;white-space:pre}
  #cco-code .c{color:#7c8aa5}
  #cco-code .hl{background:rgba(56,189,248,.22);box-shadow:inset 4px 0 #38bdf8}
  `;
  const svg = `<svg viewBox="0 0 24 24" width="30" height="30"><path d="M4 2l15 11.2-6.6.9 3.9 7.4-3 1.5-3.8-7.5L4 20z"
    fill="#fff" stroke="#0f172a" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
  // Everything lives in a manual popover, so it renders in the top layer. A modal <dialog> (the
  // finding drawer) also renders there, above any z-index, so raise() shows the layer again on top.
  const layer = () => {
    let node = document.getElementById('cco-layer');
    if (!node) {
      node = document.createElement('div');
      node.id = 'cco-layer';
      node.setAttribute('popover', 'manual');
      document.documentElement.appendChild(node);
    }
    return node;
  };
  // Re-show only when a new dialog opened: hiding the layer resets the cursor and caption transitions.
  let raisedAbove = null;
  const raise = () => {
    const node = layer();
    const dialog = document.querySelector('dialog[open]');
    if (!node.matches(':popover-open')) node.showPopover();
    else if (dialog && dialog !== raisedAbove) { node.hidePopover(); node.showPopover(); }
    raisedAbove = dialog;
  };
  const el = (id, tag = 'div') => {
    let node = document.getElementById(id);
    if (!node) {
      node = document.createElement(tag);
      node.id = id;
      (tag === 'style' ? document.documentElement : layer()).appendChild(node);
    }
    return node;
  };
  const ensure = () => {
    if (!document.getElementById('cco-style')) {
      const style = el('cco-style', 'style');
      style.textContent = css;
    }
    const cursor = el('cco-cursor');
    if (!cursor.innerHTML) cursor.innerHTML = svg;
    raise();
  };
  const esc = (s) => s.replace(/[&<>]/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;'}[c]));
  let cursorAt = [720, 420];
  window.__cco = {
    raise() { ensure(); },
    move(x, y) { ensure(); cursorAt = [x, y]; el('cco-cursor').style.transform = `translate(${x - 6}px,${y - 3}px)`; },
    ripple() {
      ensure();
      const r = document.createElement('div');
      r.className = 'cco-ripple';
      r.style.left = cursorAt[0] + 'px'; r.style.top = cursorAt[1] + 'px';
      layer().appendChild(r);
      setTimeout(() => r.remove(), 700);
    },
    caption(step, title, sub) {
      ensure();
      const node = el('cco-caption');
      node.style.opacity = 0;
      setTimeout(() => {
        node.innerHTML = (step ? `<span class="step">${esc(step)}</span>` : '') + esc(title) +
          (sub ? `<span class="sub">${esc(sub)}</span>` : '');
        node.style.opacity = 1;
      }, 260);
    },
    hideCaption() { ensure(); el('cco-caption').style.opacity = 0; },
    badge(text) { ensure(); el('cco-badge').textContent = text; },
    card(title, subtitle, lines, chips) {
      ensure();
      const node = el('cco-card');
      node.innerHTML = `<h1>${esc(title)}</h1><h2>${esc(subtitle)}</h2>` +
        lines.map((l) => `<p>${esc(l)}</p>`).join('') +
        (chips.length ? `<div class="chips">${chips.map((c) => `<span class="chip">${esc(c)}</span>`).join('')}</div>` : '');
      el('cco-cursor').style.opacity = 0;
      requestAnimationFrame(() => { node.style.opacity = 1; });
    },
    hideCard() { ensure(); el('cco-card').style.opacity = 0; el('cco-cursor').style.opacity = 1; },
    showCode(title, text) {
      ensure();
      const node = el('cco-code');
      const lines = text.split('\n').map((line) =>
        `<span class="ln${/^\s*#/.test(line) ? ' c' : ''}">${esc(line) || ' '}</span>`).join('');
      node.innerHTML = `<header>${esc(title)}</header><pre>${lines}</pre>`;
      requestAnimationFrame(() => { node.style.opacity = 1; });
    },
    focusCode(pattern) {
      const pre = document.querySelector('#cco-code pre');
      const lines = [...pre.querySelectorAll('.ln')];
      const re = new RegExp(pattern);
      const hit = lines.find((l) => re.test(l.textContent));
      if (!hit) return false;
      lines.forEach((l) => l.classList.toggle('hl', re.test(l.textContent)));
      pre.scrollTo({top: hit.offsetTop - pre.clientHeight / 3, behavior: 'smooth'});
      return true;
    },
    hideCode() { const node = document.getElementById('cco-code'); if (node) node.style.opacity = 0;
      setTimeout(() => node && node.remove(), 400); },
    scrollTo(y) { window.scrollTo({top: y, behavior: 'smooth'}); },
  };
})();
