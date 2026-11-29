const defaults = {
    theme: "dark",
    motion: "on"
};

export function getPreferences() {
    try {
        const saved = JSON.parse(
            localStorage.getItem("devmind.preferences") || "{}"
        );

        return {
            theme: saved.theme === "light" ? "light" : "dark",
            motion: saved.motion === "off" ? "off" : "on"
        };
    } catch {
        return { ...defaults };
    }
}

export function applyPreferences() {
    const preferences = getPreferences();

    document.documentElement.dataset.theme = preferences.theme;
    document.documentElement.dataset.motion = preferences.motion;

    return preferences;
}

export function updatePreferences(changes) {
    const preferences = {
        ...getPreferences(),
        ...changes
    };

    try {
        localStorage.setItem(
            "devmind.preferences",
            JSON.stringify(preferences)
        );
    } catch {
        document.documentElement.dataset.theme = preferences.theme;
        document.documentElement.dataset.motion = preferences.motion;
        return preferences;
    }

    return applyPreferences();
}

export function toggleTheme() {
    return updatePreferences({
        theme: document.documentElement.dataset.theme === "light"
            ? "dark"
            : "light"
    });
}

applyPreferences();
