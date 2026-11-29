const reducedMotion = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
);

function motionEnabled() {
    return !reducedMotion.matches &&
        document.documentElement.dataset.motion !== "off";
}

/* Reveal sections once, without scroll hijacking. */

if ("IntersectionObserver" in window && motionEnabled()) {

    const elements = document.querySelectorAll(
        ".landing-section .section-heading, " +
        ".feature-card, .signature-provider, " +
        ".gateway-diagram"
    );

    const observer = new IntersectionObserver(
        entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.remove("studio-await");
                    observer.unobserve(entry.target);
                }
            });
        },
        {
            threshold: .08,
            rootMargin: "0px 0px 30px 0px"
        }
    );

    elements.forEach(element => {
        const rect = element.getBoundingClientRect();

        element.classList.add("studio-reveal");

        if (rect.top > window.innerHeight) {
            element.classList.add("studio-await");
        }

        observer.observe(element);
    });

    reducedMotion.addEventListener("change", () => {
        if (!motionEnabled()) {
            elements.forEach(element => {
                element.classList.remove("studio-await");
            });
            observer.disconnect();
        }
    });
}

/* Responsive landing navigation. */

const header = document.querySelector(".landing-header");
const nav = header?.querySelector("nav");

if (header && nav) {
    const links = [...nav.querySelectorAll("a[href]")];

    if (links.length) {
        nav.classList.add("studio-desktop-nav");

        const button = document.createElement("button");

        button.type = "button";
        button.className = "studio-menu-toggle";
        button.setAttribute("aria-label", "Open navigation");
        button.setAttribute("aria-expanded", "false");
        button.setAttribute("aria-controls", "studio-mobile-menu");

        button.innerHTML = `
            <svg width="20" height="20" viewBox="0 0 24 24"
                 fill="none" stroke="currentColor"
                 stroke-width="1.5" aria-hidden="true">
                <path d="M4 6h16M4 12h16M4 18h16"/>
            </svg>
        `;

        const menu = document.createElement("nav");

        menu.id = "studio-mobile-menu";
        menu.className = "studio-mobile-menu";
        menu.setAttribute("aria-label", "Mobile navigation");
        menu.hidden = true;

        links.forEach(link => {
            const item = document.createElement("a");
            item.href = link.href;
            item.textContent = link.textContent.trim();
            menu.appendChild(item);
        });

        const workspaceLink = document.createElement("a");
        workspaceLink.href = "/workspace";
        workspaceLink.textContent = "Open workspace";
        menu.appendChild(workspaceLink);

        nav.insertAdjacentElement("afterend", button);
        document.body.appendChild(menu);

        function closeMenu(restoreFocus = false) {
            menu.hidden = true;
            button.setAttribute("aria-expanded", "false");
            button.setAttribute("aria-label", "Open navigation");

            if (restoreFocus) button.focus();
        }

        button.addEventListener("click", () => {
            if (!menu.hidden) {
                closeMenu();
                return;
            }

            menu.style.top =
                `${header.getBoundingClientRect().bottom + 8}px`;

            menu.hidden = false;
            button.setAttribute("aria-expanded", "true");
            button.setAttribute("aria-label", "Close navigation");
        });

        menu.addEventListener("click", event => {
            if (event.target.closest("a")) closeMenu();
        });

        document.addEventListener("keydown", event => {
            if (event.key === "Escape" && !menu.hidden) {
                closeMenu(true);
            }
        });

        document.addEventListener("pointerdown", event => {
            if (!menu.hidden &&
                !menu.contains(event.target) &&
                !button.contains(event.target)) {
                closeMenu();
            }
        });

        window.matchMedia("(max-width: 800px)")
            .addEventListener("change", () => closeMenu());
    }
}

/* Keep wide engineering tables inside their panels. */

function protectTables() {
    document.querySelectorAll(".app-main table")
        .forEach(table => {
            if (table.parentElement?.classList.contains(
                "studio-table-scroll"
            )) return;

            const wrapper = document.createElement("div");
            wrapper.className = "studio-table-scroll";

            table.before(wrapper);
            wrapper.appendChild(table);
        });
}

protectTables();

const appMain = document.querySelector(".app-main");

if (appMain && "MutationObserver" in window) {
    const observer = new MutationObserver(() => protectTables());

    observer.observe(appMain, {
        childList: true,
        subtree: true
    });
}
