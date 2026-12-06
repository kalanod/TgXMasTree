import { animateArrival, burstAtOrnament, fadeOrnament } from "./ornament-effects.js";
import { sizeOrnaments } from "./ornament-layout.js";
import { setRoomScene } from "./room-effects.js";

(() => {
    const container = document.querySelector(".ornaments");
    const effectsLayer = document.querySelector(".ornament-effects");
    const template = document.getElementById("live-ornament");
    const card = document.querySelector(".card");
    const occupancy = document.querySelector(".tree-occupancy");
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const entries = new Map();
    const playing = new Set();
    let revision = -1;
    let limit = 0;
    let retryDelay = 500;
    let cardRefresh;

    function stop(ornament) {
        playing.delete(ornament);
        ornament.video.pause();
        ornament.video.classList.remove("is-playing");
    }

    function fillPlayback() {
        if (motion.matches || document.hidden) {
            for (const ornament of playing) stop(ornament);
            return;
        }
        const loopInPlace = Array.from(entries.values()).filter(ornament => !ornament.failed).length <= limit;
        for (const ornament of entries.values()) ornament.video.loop = loopInPlace;
        for (const ornament of Array.from(playing).slice(limit)) stop(ornament);
        for (const ornament of entries.values()) {
            if (playing.size >= limit) break;
            if (ornament.failed || playing.has(ornament)) continue;
            const { video, videoUrl } = ornament;
            playing.add(ornament);
            if (!video.hasAttribute("src")) video.src = videoUrl;
            video.play().catch(error => {
                if (error.name !== "AbortError") finish(ornament, true);
            });
        }
    }

    function finish(ornament, failed = false) {
        if (!playing.has(ornament)) return;
        stop(ornament);
        ornament.failed = failed;
        entries.delete(ornament.slot);
        entries.set(ornament.slot, ornament);
        fillPlayback();
    }

    function createOrnament(item) {
        const node = template.content.firstElementChild.cloneNode(true);
        node.dataset.slotId = item.slot_id;
        node.style.setProperty("--slot-x", `${100 * item.x / Number(container.dataset.width)}%`);
        node.style.setProperty("--slot-y", `${100 * item.y / Number(container.dataset.height)}%`);
        node.style.setProperty("--diameter", `${100 * item.diameter / Number(container.dataset.width)}%`);
        node.style.setProperty("--phase", `${item.slot_id * -.57}s`);
        node.style.zIndex = item.slot_id;
        node.querySelector(".ornament__number").textContent = item.slot_id;
        node.querySelector("img").src = item.poster_url;
        const video = node.querySelector("video");
        const ornament = {
            node, video, slot: item.slot_id, videoUrl: item.video_url, posterUrl: item.poster_url, failed: false,
        };
        video.addEventListener("playing", () => {
            if (playing.has(ornament)) video.classList.add("is-playing");
        });
        video.addEventListener("ended", () => finish(ornament));
        video.addEventListener("error", () => finish(ornament, true));
        return ornament;
    }

    function release(ornament) {
        ornament.video.removeAttribute("src");
        ornament.video.load();
        ornament.node.remove();
    }

    function updateOrnaments(items, animate) {
        const incoming = new Map(items.map(item => [item.slot_id, item]));
        const replacements = new Set();
        let remainingEffects = animate && !motion.matches && !document.hidden ? 3 : 0;
        for (const [slot, ornament] of entries) {
            const item = incoming.get(slot);
            if (item?.video_url === ornament.videoUrl) continue;
            if (item?.poster_url === ornament.posterUrl) {
                stop(ornament);
                ornament.video.removeAttribute("src");
                ornament.video.load();
                ornament.videoUrl = item.video_url;
                ornament.failed = false;
                continue;
            }
            const replacing = Boolean(item);
            const wasPlaying = ornament.video.classList.contains("is-playing");
            stop(ornament);
            entries.delete(slot);
            if (remainingEffects > 0) {
                remainingEffects -= 1;
                const kind = replacing ? "replace" : "remove";
                if (replacing) replacements.add(slot);
                burstAtOrnament(effectsLayer, ornament.node, kind);
                ornament.video.classList.toggle("is-playing", wasPlaying);
                fadeOrnament(effectsLayer, ornament.node, kind, () => release(ornament));
            } else {
                release(ornament);
            }
        }
        sizeOrnaments(container, items);
        for (const item of items) {
            if (entries.has(item.slot_id)) continue;
            const ornament = createOrnament(item);
            entries.set(item.slot_id, ornament);
            container.append(ornament.node);
            if (replacements.has(item.slot_id)) {
                animateArrival(ornament.node, "replace");
            } else if (remainingEffects > 0) {
                remainingEffects -= 1;
                burstAtOrnament(effectsLayer, ornament.node, "add");
                animateArrival(ornament.node, "add");
            }
        }
    }

    function applySnapshot(snapshot, animate) {
        if (snapshot.revision < revision) return;
        if ((snapshot.bot_username || "") !== card.dataset.bot) {
            cardRefresh ??= setTimeout(() => location.reload(), 3500);
        } else if (cardRefresh !== undefined) {
            clearTimeout(cardRefresh);
            cardRefresh = undefined;
        }
        limit = snapshot.max_parallel_videos;
        container.toggleAttribute("data-moderating", snapshot.show_ornament_numbers === true);
        setRoomScene(snapshot.room, snapshot.snow_wind);
        if (snapshot.revision > revision) {
            const capacity = snapshot.capacity ?? Number(container.dataset.capacity);
            container.dataset.capacity = capacity;
            updateOrnaments(snapshot.ornaments, animate);
            if (occupancy) {
                const count = snapshot.ornaments.length;
                occupancy.textContent = count === capacity
                    ? `Все ${capacity} места заняты.`
                    : `Занято ${count} из ${capacity} мест.`;
                occupancy.hidden = false;
            }
            revision = snapshot.revision;
        }
        fillPlayback();
    }

    function connect() {
        const url = new URL("/ws/tree", location.href);
        url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
        const socket = new WebSocket(url);
        let receivedSnapshot = false;
        socket.addEventListener("message", event => {
            retryDelay = 500;
            applySnapshot(JSON.parse(event.data), receivedSnapshot);
            receivedSnapshot = true;
        });
        socket.addEventListener("close", () => {
            container.removeAttribute("data-moderating");
            setTimeout(connect, retryDelay);
            retryDelay = Math.min(retryDelay * 2, 10000);
        });
    }

    motion.addEventListener("change", fillPlayback);
    document.addEventListener("visibilitychange", fillPlayback);
    connect();
})();
