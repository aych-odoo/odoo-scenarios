// Injected into every page: fake cursor, click effect and caption bar.
// Everything is pointer-events:none so it never blocks the real UI.
(() => {
    if (window.__osc) return;
    const css = `
        #osc-cursor { position: fixed; z-index: 2147483647; pointer-events: none; width: 22px; height: 22px;
            margin: -3px 0 0 -3px; transition: transform .1s; left: -50px; top: -50px; }
        #osc-cursor.down { transform: scale(.8); }
        .osc-click { position: fixed; z-index: 2147483646; pointer-events: none; width: 44px; height: 44px;
            margin: -22px 0 0 -22px; border-radius: 50%; background: rgba(113,75,103,.35);
            border: 2px solid rgba(113,75,103,.9); animation: osc-click .6s ease-out forwards; }
        @keyframes osc-click { from { transform: scale(.2); opacity: 1; } to { transform: scale(1.4); opacity: 0; } }
        #osc-caption { position: fixed; z-index: 2147483647; pointer-events: none; left: 50%; bottom: 36px;
            transform: translateX(-50%); max-width: 70%; padding: 14px 26px; border-radius: 10px;
            background: rgba(20,20,30,.88); color: #fff; font: 500 24px/1.35 system-ui, sans-serif;
            text-align: center; display: none; }
        #osc-caption small { display: block; font-size: 14px; opacity: .6; margin-bottom: 4px; }`;
    const cursorSvg = `<svg viewBox="0 0 24 24" width="22" height="22"><path d="M3 2l7 19 2.5-7.5L20 11z"
        fill="#fff" stroke="#000" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
    const state = JSON.parse(sessionStorage.getItem("osc") || "{}");
    let cursor, caption;

    function mount() {
        const style = document.createElement("style");
        style.textContent = css;
        document.head.appendChild(style);
        cursor = Object.assign(document.createElement("div"), { id: "osc-cursor", innerHTML: cursorSvg });
        caption = Object.assign(document.createElement("div"), { id: "osc-caption" });
        document.body.append(caption, cursor);
        if (state.caption) api.caption(...state.caption);
        if (state.x !== undefined) move(state.x, state.y);
    }
    function move(x, y) {
        state.x = x;
        state.y = y;
        if (cursor) {
            cursor.style.left = x + "px";
            cursor.style.top = y + "px";
        }
    }
    document.addEventListener("mousemove", (e) => move(e.clientX, e.clientY), true);
    document.addEventListener("mousedown", (e) => {
        cursor?.classList.add("down");
        const ring = Object.assign(document.createElement("div"), { className: "osc-click" });
        ring.style.left = e.clientX + "px";
        ring.style.top = e.clientY + "px";
        document.body.appendChild(ring);
        setTimeout(() => ring.remove(), 700);
    }, true);
    document.addEventListener("mouseup", () => cursor?.classList.remove("down"), true);
    window.addEventListener("pagehide", () => sessionStorage.setItem("osc", JSON.stringify(state)));

    const api = {
        caption(text, i, n) {
            state.caption = [text, i, n];
            if (!caption) return;
            caption.style.display = text ? "block" : "none";
            caption.innerHTML = (n ? `<small>Step ${i} / ${n}</small>` : "");
            caption.appendChild(document.createTextNode(text || ""));
        },
    };
    window.__osc = api;
    if (document.body) mount();
    else document.addEventListener("DOMContentLoaded", mount);
})();
