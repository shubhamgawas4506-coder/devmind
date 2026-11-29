const visual = document.querySelector(".signature-visual");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const finePointer = matchMedia("(pointer: fine)");

let frame = 0;

function motionAllowed() {
    return !reducedMotion.matches
        && finePointer.matches
        && document.documentElement.dataset.motion !== "off";
}

function resetTilt() {
    if (!visual) return;

    visual.style.setProperty("--rotate-x", "0deg");
    visual.style.setProperty("--rotate-y", "0deg");
}

if (visual) {
    visual.addEventListener("pointermove", event => {
        if (!motionAllowed()) {
            resetTilt();
            return;
        }

        cancelAnimationFrame(frame);

        frame = requestAnimationFrame(() => {
            const rect = visual.getBoundingClientRect();

            const x = (event.clientX - rect.left) / rect.width - .5;
            const y = (event.clientY - rect.top) / rect.height - .5;

            visual.style.setProperty(
                "--rotate-x", `${-y * 16}deg`
            );

            visual.style.setProperty(
                "--rotate-y", `${x * 16}deg`
            );
        });
    }, { passive: true });

    visual.addEventListener("pointerleave", () => {
        cancelAnimationFrame(frame);
        resetTilt();
    });

    reducedMotion.addEventListener("change", resetTilt);

    if ("IntersectionObserver" in window) {
        const observer = new IntersectionObserver(entries => {
            for (const entry of entries) {
                entry.target.querySelectorAll(
                    ".layer, .layer-shine, .orbit-four"
                ).forEach(element => {
                    element.style.animationPlayState =
                        entry.isIntersecting ? "running" : "paused";
                });
            }
        });

        observer.observe(visual);
    }
}

document.querySelectorAll("[data-brand-image]").forEach(image => {
    function fallback() {
        image.hidden = true;
        const text = image.nextElementSibling;
        if (text) text.hidden = false;
    }

    image.addEventListener("error", fallback);

    if (image.complete && !image.naturalWidth) {
        fallback();
    }
});
