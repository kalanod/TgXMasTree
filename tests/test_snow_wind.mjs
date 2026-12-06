import assert from "node:assert/strict";
import test from "node:test";
import { createWindField, SNOW_WIND } from "../src/app/static/scene/snow-wind.js";

function sample(field, time, x, y) {
    const vector = [];
    field.advance(time);
    field.sample(x, y, vector);
    return vector;
}

test("a gust reverses the upper rows first and reaches the lower rows later", () => {
    const field = createWindField(300, 401, { ...SNOW_WIND, CHAOS: 0 });
    assert.deepEqual(sample(field, 0, 140, 25), [8, 0]);
    assert.ok(sample(field, 5.8, 140, 25)[0] < -15);
    assert.ok(sample(field, 5.8, 140, 370)[0] > 4);
    assert.ok(sample(field, 11.5, 140, 25)[0] > 4);
    assert.ok(sample(field, 11.5, 140, 370)[0] < -15);
});

test("wind is continuous at both grid and update boundaries", () => {
    const field = createWindField(300, 401);
    const cell = 3 * 300 / 7;
    const tick = 8.5;
    const left = sample(field, tick - .0001, cell - .001, 150);
    const right = sample(field, tick + .0001, cell + .001, 150);
    assert.ok(Math.hypot(right[0] - left[0], right[1] - left[1]) < .02);
});

test("strength and turbulence can be disabled independently", () => {
    const steady = createWindField(300, 401, { ...SNOW_WIND, GUST_STRENGTH: 0, CHAOS: 0 });
    assert.deepEqual(sample(steady, 8.6, 140, 200), [SNOW_WIND.WIND_STRENGTH, 0]);
    const eddies = createWindField(300, 401, { ...SNOW_WIND, GUST_STRENGTH: 0, WIND_STRENGTH: 0 });
    assert.notDeepEqual(sample(eddies, 0, 140, 200), [0, 0]);
});
