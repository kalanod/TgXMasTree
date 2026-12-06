// The ball center is .21 diameters of hanger plus half a diameter below the pivot.
const centerOffset = .71;
// This radius encloses the disc as its center swings by up to 4 degrees in either direction.
const swingRadius = .5 + 2 * centerOffset * Math.sin(Math.PI * 2 / 180);
const ornamentGap = 10;

export function ornamentScale(items, capacity, width, height) {
    if (items.length === 0) return 1;
    let scale = 1 + .65 * Math.max(0, capacity - items.length) / Math.max(1, capacity - 1);
    for (const [index, item] of items.entries()) {
        const radius = swingRadius * item.diameter;
        const center = item.y + centerOffset * item.diameter;
        scale = Math.min(
            scale,
            (Math.min(item.x, width - item.x) - ornamentGap) / radius,
            (height - item.y - ornamentGap) / ((centerOffset + swingRadius) * item.diameter),
        );
        for (let otherIndex = 0; otherIndex < index; otherIndex += 1) {
            const other = items[otherIndex];
            const otherCenter = other.y + centerOffset * other.diameter;
            const distance = Math.hypot(item.x - other.x, center - otherCenter);
            const centerSkew = centerOffset * Math.abs(item.diameter - other.diameter);
            // Scaling can also move the centers closer when the ornaments have different base sizes.
            scale = Math.min(scale, (distance - ornamentGap + centerSkew)
                / (radius + swingRadius * other.diameter + centerSkew));
        }
    }
    return scale;
}

export function sizeOrnaments(container, items) {
    const { capacity, width, height } = container.dataset;
    const scale = ornamentScale(items, Number(capacity), Number(width), Number(height));
    const previousScale = Number(container.style.getPropertyValue("--ornament-scale") || 1);
    // Free space before mounting a new ball; remaining balls can grow smoothly after removal.
    container.classList.toggle("ornaments--shrinking", scale < previousScale);
    container.style.setProperty("--ornament-scale", scale);
}
