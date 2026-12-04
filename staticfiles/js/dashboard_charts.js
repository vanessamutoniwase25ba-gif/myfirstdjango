const BANK_COLORS = {
    blue: "#034EA2",
    navy: "#011B39",
    blueMid: "#2E6FBE",
    blueLight: "#6FA3DC",
    blueTint: "#B7D0EE",
    surface: "#F4F5F8",
    ok: "#0F6A44",
    warn: "#D9820B",
    risk: "#C22737",
};

if (typeof Chart !== "undefined") {
    Chart.defaults.font.family = '"Inter", "Segoe UI", system-ui, sans-serif';
    Chart.defaults.color = "#011B39";
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.boxWidth = 9;
}

function getPayload() {
    const el = document.getElementById("chart-payload");
    if (!el) return {};
    try {
        return JSON.parse(el.textContent);
    } catch (err) {
        console.error("Failed to parse chart payload", err);
        return {};
    }
}

function createChart(canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return null;
    return new Chart(canvas, config);
}
