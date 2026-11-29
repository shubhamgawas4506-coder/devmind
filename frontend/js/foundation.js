const status = document.getElementById("system-status");
const indicator = document.getElementById("indicator");

async function checkHealth() {
    try {
        const response = await fetch("/api/v1/system/health", {
            cache: "no-store",
            signal: AbortSignal.timeout(5000)
        });

        if (!response.ok) {
            throw new Error("Backend unavailable");
        }

        const data = await response.json();

        if (data.status !== "healthy") {
            throw new Error("Backend unhealthy");
        }

        status.textContent = `Backend online | v${data.version}`;
        indicator.className = "indicator online";
    } catch {
        status.textContent = "Backend connection unavailable";
        indicator.className = "indicator offline";
    }
}

checkHealth();
