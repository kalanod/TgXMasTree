import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { ornamentScale } from "../src/app/static/scene/ornament-layout.js";

const slots = JSON.parse(readFileSync(new URL("../src/app/scene_layout.json", import.meta.url)));
const scaleFor = (items) => ornamentScale(items, 24, 1024, 1536);

function assertSpacing(items) {
    const scale = scaleFor(items);
    for (const [index, item] of items.entries()) {
        const diameter = item.diameter * scale;
        const y = item.y + .71 * diameter;
        const radius = .5496 * diameter;
        assert.ok(item.x - radius >= 0 && item.x + radius <= 1024);
        assert.ok(y + radius <= 1536);
        for (const other of items.slice(0, index)) {
            const distance = Math.hypot(item.x - other.x, y - other.y - .71 * other.diameter * scale);
            assert.ok(distance >= radius + .5496 * other.diameter * scale + 9.9);
        }
    }
}

test("sparse and full layouts fit even while ornaments swing", () => {
    assert.equal(scaleFor([slots[12]]), 1.65);
    assert.equal(scaleFor(slots), 1);
    assertSpacing(slots);
    for (const [index, slot] of slots.entries()) {
        for (const other of slots.slice(index + 1)) assertSpacing([slot, other]);
    }
});

test("adding ornaments only shrinks them, removing ornaments only grows them", () => {
    const distributed = slots.filter((slot) => slot.id % 3 === 1);
    const adjacent = slots.slice(6, 14);
    for (const items of [distributed, adjacent, slots]) {
        let previous = scaleFor(items.slice(0, 1));
        for (let count = 2; count <= items.length; count += 1) {
            const active = items.slice(0, count);
            const current = scaleFor(active);
            assert.ok(current <= previous);
            assertSpacing(active);
            previous = current;
        }
    }
});
