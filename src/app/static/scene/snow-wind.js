// Speeds and distances are in the room SVG's units. Time is in seconds.
export const SNOW_WIND = Object.freeze({
    WIND_STRENGTH: 8,
    GUST_STRENGTH: 43,
    GUST_TRAVEL_SPEED: 62,
    GUST_RADIUS: 88,
    GUST_REST: 4,
    CHAOS: .34,
    SNOW_INERTIA: .38,
});

const columns = 8;
const rows = 12;
const updatesPerSecond = 12;
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const lerp = (a, b, weight) => a + (b - a) * weight;

export function createWindField(width, height, options = SNOW_WIND) {
    let before = new Float32Array(columns * rows * 2);
    let after = new Float32Array(before.length);
    let tick = -2;
    let blend = 0;
    const radius = options.GUST_RADIUS;
    const gustDuration = (height + 2 * radius) / options.GUST_TRAVEL_SPEED;
    const cycleDuration = options.GUST_REST + gustDuration;

    function fill(grid, time) {
        const cycle = Math.floor(time / cycleDuration);
        const travel = (time - cycle * cycleDuration - options.GUST_REST) / gustDuration;
        const sideways = cycle % 2 === 0 ? 1 : -1;
        const push = cycle % 3 === 1 ? .75 : -1;
        const gustX = width * (.5 + sideways * (travel - .5) * .46);
        const gustY = travel * (height + 2 * radius) - radius;
        const edge = clamp(8 * Math.min(travel, 1 - travel), 0, 1);
        const gust = options.GUST_STRENGTH * Math.sin(edge * Math.PI / 2) ** 2;
        const turbulence = 31 * options.CHAOS;
        for (let row = 0; row < rows; row += 1) {
            const y = row * height / (rows - 1);
            const waveY = y / 71 - time * .38;
            for (let column = 0; column < columns; column += 1) {
                const x = column * width / (columns - 1);
                const waveX = x / 58 + time * .23;
                const distance = ((x - gustX) / (radius * 1.15)) ** 2 + ((y - gustY) / radius) ** 2;
                const localGust = gust * Math.exp(-distance);
                const index = (row * columns + column) * 2;
                grid[index] = options.WIND_STRENGTH + push * localGust
                    + turbulence * Math.sin(waveX) * Math.cos(waveY);
                grid[index + 1] = .19 * localGust - .82 * turbulence * Math.cos(waveX) * Math.sin(waveY);
            }
        }
    }

    function advance(time) {
        const position = time * updatesPerSecond;
        const nextTick = Math.floor(position);
        if (nextTick !== tick) {
            if (nextTick === tick + 1) [before, after] = [after, before];
            else fill(before, nextTick / updatesPerSecond);
            fill(after, (nextTick + 1) / updatesPerSecond);
            tick = nextTick;
        }
        blend = position - tick;
    }

    function sample(x, y, vector) {
        const column = clamp(x / width, 0, 1) * (columns - 1);
        const row = clamp(y / height, 0, 1) * (rows - 1);
        const left = Math.min(Math.floor(column), columns - 2);
        const top = Math.min(Math.floor(row), rows - 2);
        const index = (top * columns + left) * 2;
        for (let axis = 0; axis < 2; axis += 1) {
            const topLeft = index + axis;
            const bottomLeft = topLeft + 2 * columns;
            const start = lerp(
                lerp(before[topLeft], before[topLeft + 2], column - left),
                lerp(before[bottomLeft], before[bottomLeft + 2], column - left), row - top,
            );
            const end = lerp(
                lerp(after[topLeft], after[topLeft + 2], column - left),
                lerp(after[bottomLeft], after[bottomLeft + 2], column - left), row - top,
            );
            vector[axis] = lerp(start, end, blend);
        }
    }

    return { advance, sample };
}
