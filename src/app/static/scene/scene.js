import { sizeOrnaments } from "./ornament-layout.js";

const svgNS = "http://www.w3.org/2000/svg";
const colors = ["#ffa044", "#ef5752", "#76c6ff", "#83dc8e", "#f7ba63"];

function svgElement(tag, attributes) {
    const element = document.createElementNS(svgNS, tag);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    return element;
}

function makeHaloGradients() {
    const definitions = svgElement("defs", {});
    colors.forEach((color, index) => {
        const gradient = svgElement("radialGradient", {
            id: `bulb-halo-${index}`, cx: "50%", cy: "50%", r: "50%", fx: "44%", fy: "46%",
        });
        for (const [offset, opacity] of [[0, .54], [.22, .39], [.48, .18], [.72, .055], [1, 0]]) {
            gradient.append(svgElement("stop", { offset, "stop-color": color, "stop-opacity": opacity }));
        }
        definitions.append(gradient);
    });
    return definitions;
}

function makeBulbHalo(transform, colorIndex, variation) {
    const halo = svgElement("g", { transform });
    // Overlapping ellipses with different centers give the light an uneven falloff.
    const layers = [
        { x: -3, y: 15, rx: 46 + variation % 13, ry: 32 + variation % 9, angle: -22, period: 6.2 },
        { x: 9 - variation % 19, y: 20 + variation % 8, rx: 34, ry: 23, angle: 18, period: 4.7 },
        { x: 1, y: 13, rx: 25, ry: 22, angle: 0, period: 3.6 },
    ];
    layers.forEach(({ x, y, rx, ry, angle, period }, layer) => {
        const glow = svgElement("ellipse", {
            class: "bulb-halo",
            cx: x, cy: y, rx, ry,
            transform: `rotate(${angle} ${x} ${y})`,
            fill: `url(#bulb-halo-${colorIndex})`,
        });
        glow.style.setProperty("--halo-period", `${period + (variation % 9) * .19}s`);
        glow.style.setProperty("--halo-delay", `${-((variation * 13 + layer * 29) % 103) * .09}s`);
        halo.append(glow);
    });
    return halo;
}

const garland = document.querySelector(".garland");
const halos = document.createDocumentFragment();
const bulbs = document.createDocumentFragment();
garland.querySelectorAll("path[data-bulbs]").forEach((wire, row) => {
    const count = Number(wire.dataset.bulbs);
    const length = wire.getTotalLength();
    for (let index = 0; index < count; index += 1) {
        const { x, y } = wire.getPointAtLength(length * (index + 0.5) / count);
        const variation = index * 17 + row * 41;
        const angle = (variation % 31) - 15;
        const transform = `translate(${x} ${y}) rotate(${angle})`;
        const colorIndex = (index * 3 + row * 2) % colors.length;
        const bulb = svgElement("g", { transform });
        halos.append(makeBulbHalo(transform, colorIndex, variation));
        bulb.style.color = colors[colorIndex];
        bulb.style.setProperty("--bulb-period", `${4.8 + (variation % 7) * .28}s`);
        bulb.style.setProperty("--bulb-delay", `${-(variation % 67) * .12}s`);
        bulb.append(
            svgElement("rect", { x: -4, y: -3, width: 8, height: 9, rx: 2, fill: "#84714d" }),
            svgElement("path", {
                class: "bulb-glass",
                fill: "currentColor",
                d: "M-3.5 4 C-11 13 -4 23 0 25 C5 22 10 12 3.5 4 Z",
            }),
            svgElement("path", {
                d: "M-2 7 Q-5 12 -3 16",
                stroke: "#fff5db",
                "stroke-opacity": ".66",
                "stroke-linecap": "round",
                fill: "none",
            }),
        );
        bulbs.append(bulb);
    }
});
garland.append(makeHaloGradients(), halos, bulbs);

const previewOrnaments = document.querySelectorAll(".ornament[data-preview-diameter]");
if (previewOrnaments.length) {
    sizeOrnaments(document.querySelector(".ornaments"), Array.from(previewOrnaments, ({ dataset }) => ({
        x: Number(dataset.previewX), y: Number(dataset.previewY), diameter: Number(dataset.previewDiameter),
    })));
}

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const previewVideos = document.querySelectorAll("video[data-src]");

function refreshPlayback() {
    for (const video of previewVideos) {
        if (reducedMotion.matches || document.hidden) {
            video.pause();
            video.classList.remove("is-playing");
        } else {
            if (!video.hasAttribute("src")) video.src = video.dataset.src;
            video.play().catch(() => video.classList.remove("is-playing"));
        }
    }
}

for (const video of previewVideos) {
    video.addEventListener("playing", () => video.classList.add("is-playing"));
}
reducedMotion.addEventListener("change", refreshPlayback);
document.addEventListener("visibilitychange", refreshPlayback);
refreshPlayback();

