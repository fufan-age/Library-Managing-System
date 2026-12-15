(() => {
    const root = document.documentElement;
    const system = window.matchMedia("(prefers-color-scheme: dark)");
    const preferenceKey = "darkMode";
    const toggles = [];
    let preference;

    function readPreference() {
        try {
            preference = window.localStorage.getItem(preferenceKey);
        } catch {
            // Preserve the current selection if browser storage is unavailable.
        }
    }

    function applyTheme() {
        const dark = preference === "enabled" || (preference !== "disabled" && system.matches);
        root.dataset.colorTheme = root.dataset.bsTheme = dark ? "dark" : "light";
        for (const toggle of toggles) {
            toggle.setAttribute("aria-pressed", String(dark));
            toggle.title = dark ? "切换到浅色模式" : "切换到深色模式";
        }
        document.dispatchEvent(new Event("dashboard-theme-change"));
    }

    function createToggle() {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "site-theme-toggle";
        button.setAttribute("aria-label", "深色模式");
        const icon = document.createElement("span");
        icon.className = "site-theme-icon";
        icon.setAttribute("aria-hidden", "true");
        button.append(icon);
        button.addEventListener("click", () => {
            preference = root.dataset.colorTheme === "dark" ? "disabled" : "enabled";
            try {
                window.localStorage.setItem(preferenceKey, preference);
            } catch {
                // The controls still work for the current page.
            }
            applyTheme();
        });
        toggles.push(button);
        return button;
    }

    readPreference();
    applyTheme();
    system.addEventListener("change", applyTheme);
    window.addEventListener("storage", (event) => {
        if (event.key === preferenceKey || event.key === null) {
            readPreference();
            applyTheme();
        }
    });
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            readPreference();
            applyTheme();
        }
    });

    document.addEventListener("DOMContentLoaded", () => {
        let header = document.querySelector(".staff-page-navigation, nav.navbar, .seat-header, #header");
        if (!header) {
            header = document.createElement("div");
            header.className = "site-theme-bar";
            document.body.prepend(header);
        }
        header.classList.add("site-theme-header");
        const actions = header.querySelector(".staff-page-navigation__actions, .seat-nav, #user-tools")
            || header.querySelector(":scope > .container, :scope > .container-fluid")
            || header;
        const navActions = actions.querySelector(":scope > .d-flex");
        (navActions || actions).append(createToggle());

        // The modal covers the navigation until the consent prompt is dismissed.
        const privacyDialog = document.querySelector("#privacy-dialog .privacy-dialog");
        if (privacyDialog) {
            const tools = document.createElement("div");
            tools.className = "site-theme-dialog-tools";
            tools.append(createToggle());
            privacyDialog.prepend(tools);
        }
        applyTheme();
    });
})();
