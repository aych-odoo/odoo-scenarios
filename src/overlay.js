// Injected into every page: fake cursor, click effect and caption bar.
// Everything is pointer-events:none so it never blocks the real UI.

const OSC_CSS = `
    #osc-cursor {
        position: fixed;
        z-index: 2147483647;
        pointer-events: none;
        width: 22px;
        height: 22px;
        margin: -3px 0 0 -3px;
        transition: transform 0.1s;
        left: -50px;
        top: -50px;
    }
    #osc-cursor.down {
        transform: scale(0.8);
    }
    .osc-click {
        position: fixed;
        z-index: 2147483646;
        pointer-events: none;
        width: 44px;
        height: 44px;
        margin: -22px 0 0 -22px;
        border-radius: 50%;
        background: rgba(113, 75, 103, 0.35);
        border: 2px solid rgba(113, 75, 103, 0.9);
        animation: osc-click 0.6s ease-out forwards;
    }
    @keyframes osc-click {
        from { transform: scale(0.2); opacity: 1; }
        to { transform: scale(1.4); opacity: 0; }
    }
    #osc-caption {
        position: fixed;
        z-index: 2147483647;
        pointer-events: none;
        left: 50%;
        bottom: 36px;
        transform: translateX(-50%);
        max-width: 70%;
        padding: 14px 26px;
        border-radius: 10px;
        background: rgba(20, 20, 30, 0.88);
        color: #fff;
        font: 500 24px/1.35 system-ui, sans-serif;
        text-align: center;
        display: none;
    }
    #osc-caption small {
        display: block;
        font-size: 14px;
        opacity: 0.6;
        margin-bottom: 4px;
    }
`;

const OSC_CURSOR_SVG = `
    <svg viewBox="0 0 24 24" width="22" height="22">
        <path d="M3 2l7 19 2.5-7.5L20 11z" fill="#fff" stroke="#000" stroke-width="1.5" stroke-linejoin="round"/>
    </svg>
`;

function installOscOverlay() {
    // Top frame only: iframes (portal documents, PDF previews) would show a stale caption over the page.
    if (window.__osc || window.top !== window) {
        return;
    }

    const state = JSON.parse(sessionStorage.getItem("osc") || "{}");
    let cursor;
    let caption;

    function move(x, y) {
        state.x = x;
        state.y = y;
        if (cursor) {
            cursor.style.left = `${x}px`;
            cursor.style.top = `${y}px`;
        }
    }

    function showCaption(text, i, n) {
        state.caption = [text, i, n];
        if (!caption) {
            return;
        }
        caption.style.display = text ? "block" : "none";
        caption.innerHTML = n ? `<small>Step ${i} / ${n}</small>` : "";
        caption.appendChild(document.createTextNode(text || ""));
    }

    function mount() {
        const style = document.createElement("style");
        style.textContent = OSC_CSS;
        document.head.appendChild(style);

        cursor = Object.assign(document.createElement("div"), { id: "osc-cursor", innerHTML: OSC_CURSOR_SVG });
        caption = Object.assign(document.createElement("div"), { id: "osc-caption" });
        document.body.append(caption, cursor);

        if (state.caption) {
            showCaption(...state.caption);
        }
        if (state.x !== undefined) {
            move(state.x, state.y);
        }
    }

    function onMouseDown(event) {
        cursor?.classList.add("down");
        const ring = Object.assign(document.createElement("div"), { className: "osc-click" });
        ring.style.left = `${event.clientX}px`;
        ring.style.top = `${event.clientY}px`;
        document.body.appendChild(ring);
        setTimeout(() => ring.remove(), 700);
    }

    document.addEventListener("mousemove", (event) => move(event.clientX, event.clientY), true);
    document.addEventListener("mousedown", onMouseDown, true);
    document.addEventListener("mouseup", () => cursor?.classList.remove("down"), true);
    window.addEventListener("pagehide", () => sessionStorage.setItem("osc", JSON.stringify(state)));

    window.__osc = { caption: showCaption };

    if (document.body) {
        mount();
    } else {
        document.addEventListener("DOMContentLoaded", mount);
    }
}

installOscOverlay();
