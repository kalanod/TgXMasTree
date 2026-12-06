const confettiColors = ["#ffd484", "#f49589", "#a9e3b0", "#fff1bd"];
const snowColors = ["#fffaf0", "#d0edff", "#daf7ed"];

function tidyAfter(element, animation, dispose = () => element.remove()) {
    animation.finished.then(dispose, dispose);
}

export function burstAtOrnament(layer, node, kind) {
    const burst = document.createElement("div");
    burst.className = "ornament-burst";
    burst.dataset.ornamentEffect = kind;
    const diameter = node.offsetWidth;
    burst.style.left = `${100 * node.offsetLeft / layer.clientWidth}%`;
    burst.style.top = `${100 * (node.offsetTop + .71 * diameter) / layer.clientHeight}%`;
    layer.append(burst);

    const confetti = kind === "add";
    const colors = confetti ? confettiColors : snowColors;
    const count = confetti ? 18 : 15;
    const radius = Math.max(30, diameter);
    for (let index = 0; index < count; index += 1) {
        const particle = document.createElement("span");
        particle.className = confetti ? "ornament-particle ornament-particle--confetti" : "ornament-particle";
        const angle = 2 * Math.PI * index / count + (Math.random() - .5) * .32;
        const distance = radius * (.57 + Math.random() * .52);
        const spin = (index % 2 ? -1 : 1) * (90 + Math.random() * 170);
        const size = Math.max(2, diameter * (.045 + Math.random() * .044));
        particle.style.setProperty("--particle-size", `${size}px`);
        particle.style.setProperty("--particle-color", colors[index % colors.length]);
        burst.append(particle);

        const arc = kind === "replace" ? .75 : 0;
        const fall = kind === "remove" ? radius * .44 : radius * .22;
        const dx = Math.cos(angle) * distance;
        const dy = Math.sin(angle) * distance;
        const midX = Math.cos(angle - arc) * distance * .62;
        const midY = Math.sin(angle - arc) * distance * .62 - (confetti ? radius * .22 : 0);
        particle.animate([
            { transform: "translate(0, 0) scale(.25)", opacity: 0 },
            { transform: `translate(${midX}px, ${midY}px) rotate(${spin * .45}deg)`, opacity: .97, offset: .37 },
            { transform: `translate(${dx}px, ${dy + fall}px) rotate(${spin}deg) scale(.55)`, opacity: 0 },
        ], { duration: 540 + Math.random() * 230, easing: "ease-out", fill: "both" });
    }

    tidyAfter(burst, burst.animate([{ opacity: 1 }, { opacity: 1 }], 800));
}

export function fadeOrnament(layer, node, kind, dispose) {
    node.style.width = `${100 * node.offsetWidth / layer.clientWidth}%`;
    node.removeAttribute("data-slot-id");
    node.dataset.ornamentEffect = kind;
    layer.append(node);
    const outgoing = kind === "remove" ? "translate(-50%, 10%) scale(.48)" : "translateX(-50%) scale(1.05)";
    tidyAfter(node, node.animate([
        { opacity: 1, transform: "translateX(-50%) scale(1)" },
        { opacity: 0, transform: outgoing },
    ], { duration: kind === "remove" ? 410 : 290, easing: "ease-out", fill: "forwards" }), dispose);
}

export function animateArrival(node, kind) {
    node.dataset.arrival = kind;
    const glass = node.querySelector(".ornament__glass");
    function clear(event) {
        if (event.animationName !== "ornament-appear") return;
        delete node.dataset.arrival;
        glass.removeEventListener("animationend", clear);
        glass.removeEventListener("animationcancel", clear);
    }
    glass.addEventListener("animationend", clear);
    glass.addEventListener("animationcancel", clear);
}
