import { createWindField, SNOW_WIND } from "./snow-wind.js";

const svgNS = "http://www.w3.org/2000/svg";
const flakeCount = 128;
const backdrop = document.querySelector(".room-backdrop");

function startSnow(snowfall, settings) {
    const data = snowfall.dataset;
    const [x, y, width, height] = [data.x, data.y, data.width, data.height].map(Number);
    const fragment = document.createDocumentFragment();
    const flakes = [];
    const velocity = [0, 0];
    const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    const listeners = new AbortController();
    const gutter = 15;
    let frame = null;
    let lastFrame;
    let time = 0;
    let activeSettings;
    let wind;

    function setWind({ wind_strength, gust_strength, wind_chaos }) {
        if (activeSettings?.wind_strength === wind_strength && activeSettings.gust_strength === gust_strength
            && activeSettings.wind_chaos === wind_chaos) return;
        activeSettings = { wind_strength, gust_strength, wind_chaos };
        wind = createWindField(width, height, {
            ...SNOW_WIND,
            WIND_STRENGTH: SNOW_WIND.WIND_STRENGTH * wind_strength / 100,
            GUST_STRENGTH: SNOW_WIND.GUST_STRENGTH * gust_strength / 100,
            CHAOS: wind_chaos / 100,
        });
    }

    setWind(settings);
    for (let index = 0; index < flakeCount; index += 1) {
        const flake = document.createElementNS(svgNS, "circle");
        const depth = ((index * 29) % 61) / 61;
        const localX = ((index * 37) % 67) / 67 * width;
        const localY = ((index * 23) % 71) / 71 * height;
        const fallSpeed = 23 + depth * 36;
        flake.classList.add("window-snow__flake");
        flake.setAttribute("transform", `translate(${x + localX} ${y + localY})`);
        flake.setAttribute("r", 1.15 + depth * 1.85);
        flake.setAttribute("fill-opacity", .44 + depth * .46);
        fragment.append(flake);
        flakes.push({
            node: flake, x: localX, y: localY, depth, fallSpeed,
            vx: SNOW_WIND.WIND_STRENGTH * activeSettings.wind_strength / 100, vy: fallSpeed, phase: index * 2.4,
        });
    }
    snowfall.append(fragment);

    function moveSnow(timestamp) {
        const dt = lastFrame === undefined ? 0 : Math.min(.05, (timestamp - lastFrame) / 1000);
        lastFrame = timestamp;
        time += dt;
        wind.advance(time);
        const response = 1 - Math.exp(-dt / SNOW_WIND.SNOW_INERTIA);
        for (const flake of flakes) {
            wind.sample(flake.x, flake.y, velocity);
            const drift = velocity[0] * (.55 + .62 * flake.depth)
                + Math.sin(time * (1.45 + flake.depth) + flake.phase) * (2.6 + 4.1 * flake.depth);
            const descent = Math.max(12, flake.fallSpeed + velocity[1] * (.5 + flake.depth * .5));
            flake.vx += (drift - flake.vx) * response;
            flake.vy += (descent - flake.vy) * response;
            flake.x += flake.vx * dt;
            flake.y += flake.vy * dt;
            if (flake.x < -gutter) flake.x += width + 2 * gutter;
            else if (flake.x > width + gutter) flake.x -= width + 2 * gutter;
            if (flake.y > height + gutter) flake.y -= height + 2 * gutter;
            flake.node.setAttribute("transform", `translate(${x + flake.x} ${y + flake.y})`);
        }
        frame = requestAnimationFrame(moveSnow);
    }

    function syncMotion() {
        if (reducedMotion.matches || document.hidden) {
            if (frame !== null) cancelAnimationFrame(frame);
            frame = null;
            lastFrame = undefined;
        } else if (frame === null) {
            frame = requestAnimationFrame(moveSnow);
        }
    }

    reducedMotion.addEventListener("change", syncMotion, { signal: listeners.signal });
    document.addEventListener("visibilitychange", syncMotion, { signal: listeners.signal });
    syncMotion();
    return {
        setWind,
        stop() {
            listeners.abort();
            if (frame !== null) cancelAnimationFrame(frame);
        },
    };
}

const templates = new Map(Array.from(document.querySelectorAll("template[data-room-scene]"), template => [
    template.dataset.roomScene, template,
]));
let windSettings = {
    wind_strength: Number(backdrop.dataset.windStrength),
    gust_strength: Number(backdrop.dataset.gustStrength),
    wind_chaos: Number(backdrop.dataset.windChaos),
};
let snow = startSnow(backdrop.querySelector(".window-snow"), windSettings);
let pendingRoom;

export async function setRoomScene(room, settings) {
    windSettings = settings;
    snow.setWind(settings);
    if (room === backdrop.dataset.room) {
        pendingRoom = undefined;
        return;
    }
    if (pendingRoom?.id === room) return;
    const art = templates.get(room).content.firstElementChild.cloneNode(true);
    const image = new Image();
    const pending = { id: room };
    pendingRoom = pending;
    image.src = art.querySelector("image").getAttribute("href");
    try {
        await image.decode();
        if (pendingRoom !== pending) return;
        snow.stop();
        backdrop.replaceChildren(art);
        backdrop.dataset.room = room;
        snow = startSnow(art.querySelector(".window-snow"), windSettings);
    } catch (error) {
        console.error("Could not load the room scene", error);
    } finally {
        if (pendingRoom === pending) pendingRoom = undefined;
    }
}
