(() => {
    "use strict";

    const meter = document.createElement("div");
    meter.style.padding = "8px 16px";
    meter.style.fontSize = "13px";

    const row = document.createElement("div");
    row.style.display = "flex";
    row.style.alignItems = "center";
    row.style.gap = "6px";
    const label = document.createElement("span");

    const svgNamespace = "http://www.w3.org/2000/svg";
    const badge = document.createElementNS(svgNamespace, "svg");
    badge.setAttribute("viewBox", "0 0 24 24");
    badge.setAttribute("width", "20");
    badge.setAttribute("height", "20");
    badge.setAttribute("role", "img");
    badge.setAttribute("aria-label", "Storage overage billing");
    const title = document.createElementNS(svgNamespace, "title");
    title.textContent = "Storage overage billing";
    const coin = document.createElementNS(svgNamespace, "circle");
    coin.setAttribute("cx", "12");
    coin.setAttribute("cy", "12");
    coin.setAttribute("r", "11");
    coin.setAttribute("fill", "#a84400");
    const dollar = document.createElementNS(svgNamespace, "path");
    dollar.setAttribute("d", "M12 4v16m4-12c-1-2-8-3-8 1 0 4 8 2 8 6 0 4-7 4-9 1");
    dollar.setAttribute("fill", "none");
    dollar.setAttribute("stroke", "white");
    dollar.setAttribute("stroke-width", "1.8");
    dollar.setAttribute("stroke-linecap", "round");
    badge.append(title, coin, dollar);
    row.append(label, badge);

    const track = document.createElement("div");
    track.style.backgroundColor = "var(--color-background-dark, #ddd)";
    track.style.borderRadius = "4px";
    track.style.overflow = "hidden";
    track.style.marginTop = "5px";
    const fill = document.createElement("div");
    fill.style.height = "5px";
    track.append(fill);
    meter.append(row, track);

    let ready = false;
    function mount() {
        if (!ready) return;
        const sidebar = document.querySelector("#app-navigation-vue, #app-navigation, .app-navigation");
        let native = document.querySelector("#quota, .quota-entry");
        if (!native) {
            const containers = sidebar ? [sidebar] : document.querySelectorAll("nav");
            const usage = /\b\d[\d.,]*\s*(?:[KMGT]i?B|B|bytes?)\s+used\b/i;
            for (const container of containers) {
                const nodes = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
                let node;
                while ((node = nodes.nextNode())) {
                    if (!meter.contains(node) && usage.test(node.textContent)) {
                        native = node.parentElement;
                        break;
                    }
                }
                if (native) break;
            }
        }
        if (native) {
            native = native.closest("li, .app-navigation-entry") || native;
            native.style.display = "none";
            if (native.nextElementSibling !== meter) native.after(meter);
        } else if (sidebar) {
            const footer = sidebar.querySelector(".app-navigation__footer, .app-navigation-footer, footer") || sidebar;
            if (meter.parentNode !== footer) footer.append(meter);
        }
    }

    let loading = false;
    async function refresh() {
        if (loading) return;
        loading = true;
        try {
            const response = await fetch("/api/cloud-quota", {cache: "no-store"});
            if (!response.ok) return;
            const {used_bytes, quota_bytes, over_quota} = await response.json();
            const used = (used_bytes / (1024 * 1024)).toLocaleString(undefined, {
                maximumFractionDigits: 1
            });
            const text = used + " MB of 32 MB used";
            if (label.textContent !== text) label.textContent = text;
            fill.style.width = Math.min(100, used_bytes / quota_bytes * 100) + "%";
            fill.style.backgroundColor = over_quota ? "#d93025" : "var(--color-primary-element, #0082c9)";
            badge.style.display = over_quota ? "block" : "none";
            ready = true;
            mount();
        } catch {
            // Keep the last observation while the connection recovers.
        } finally {
            loading = false;
        }
    }

    new MutationObserver(mount).observe(document.documentElement, {
        childList: true, characterData: true, subtree: true
    });
    refresh();
    setInterval(refresh, 2500);
    document.addEventListener("visibilitychange", refresh);
})();
