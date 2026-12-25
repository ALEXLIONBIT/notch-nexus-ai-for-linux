// Il volto a LED di ui/qml/DotFace.qml, con lo stile scelto in Personalizza (l'interfaccia lo manda come «look»).
export const COLS = 34, ROWS = 15;

export const DEFAULT_LOOK = {
    led: '#9be7ff', accent: '#9be7ff', eyeStyle: 'tondi', mouthStyle: 'sorriso', dotShape: 'tondi',
    customEye: '', customMouth: '', palette: [],
};

/** I puntini accesi: [x, y, intensità, colore]; colore 0/1 principale, 2..8 tavolozza, -1 secondario. */
export function dots(look, mood, t = 0, lvl = 0) {
    const c = COLS, r = ROWS;
    const ex1 = c * 0.29, ex2 = c * 0.71, ey = r * 0.40;
    const rx = Math.max(1.2, c * 0.105), ry = Math.max(1.2, r * 0.25);
    let lookX = 0, open = 1, color = 0;
    if (mood === 'listening') {
        open = 1.12;
    } else if (mood === 'thinking') {
        open = 0.55;
        lookX = Math.sin(t * 2.2) * c * 0.06;
    } else if (mood === 'acting') {
        open = 0.7;
        lookX = c * 0.04;
    } else if (mood === 'speaking') {
        open = 0.92 - lvl * 0.2;
    } else if (mood === 'loading') {
        open = 0.25;
    }

    const pattern = (pat, pc, pr, u, v) => {
        if (u < -1 || u > 1 || v < -1 || v > 1)
            return 0;
        const col = Math.min(pc - 1, Math.floor((u + 1) / 2 * pc));
        const row = Math.min(pr - 1, Math.floor((v + 1) / 2 * pr));
        const d = parseInt(pat.charAt(row * pc + col)) || 0;
        if (d > 0)
            color = d;
        return d > 0 ? 1 : 0;
    };

    const eye = (x, y, cx) => {
        const dx = x - cx, dy = y - ey;
        const ryo = ry * open;
        if (ryo < 0.5)
            return Math.abs(dy) < 0.5 && Math.abs(dx) <= rx ? 1 : 0;
        const u = dx / rx, v = dy / ryo;
        switch (look.eyeStyle) {
        case 'quadrati':
            return Math.abs(u) <= 1 && Math.abs(v) <= 1 && !(Math.abs(u) > 0.75 && Math.abs(v) > 0.75) ? 1 : 0;
        case 'linee':
            return Math.abs(dy) <= Math.max(0.5, ryo * 0.32) && Math.abs(dx) <= rx * 1.25 ? 1 : 0;
        case 'triangoli':
            return v >= -1 && v <= 1 && Math.abs(u) <= (v + 1) / 2 + 0.08 ? 1 : 0;
        case 'cuori': {
            const hx = u * 1.25, hy = -v * 1.25 + 0.25;
            const q = hx * hx + hy * hy - 1;
            return q * q * q - hx * hx * hy * hy * hy <= 0 ? 1 : 0;
        }
        case 'disegnati':
            return pattern(look.customEye, 9, 9, u, v);
        default: {
            const d = u * u + v * v;
            return d <= 1 ? 1 : d <= 1.25 ? 0.35 : 0;
        }
        }
    };

    const cross = (x, y, cx) => {
        const dx = x - cx, dy = y - ey, s = rx * 0.8;
        return Math.abs(dx) <= s && Math.abs(dy) <= s && (Math.abs(dx - dy) < 0.6 || Math.abs(dx + dy) < 0.6) ? 1 : 0;
    };

    const mouth = (x, y) => {
        const my = r * 0.80, mw = c * 0.17, mc = (c - 1) / 2, dxm = x - mc;
        color = -1;
        if (mood === 'speaking' || mood === 'listening') {
            if (Math.abs(dxm) > mw)
                return 0;
            const mid = 1 - Math.abs(dxm) / (mw + 1);
            const wob = 0.6 + 0.4 * Math.sin(t * 9 + x * 1.7);
            const h = Math.max(0, lvl * 1.5 * mid * wob * r * 0.16);
            return Math.abs(y - my) <= h + 0.01 ? 1 : 0;
        }
        if (mood === 'thinking' || mood === 'acting' || mood === 'loading') {
            const k = Math.floor(t * (mood === 'acting' ? 10 : 6)) % 3;
            if (Math.round(y) !== Math.round(my))
                return 0;
            for (let i = 0; i < 3; i++) {
                if (Math.round(x) === Math.round(mc - 2 + i * 2))
                    return i === k ? 1 : 0.3;
            }
            return 0;
        }
        if (mood === 'error')
            return Math.round(y) === Math.round(my) && Math.abs(dxm) <= mw * 0.6 ? 0.8 : 0;
        switch (look.mouthStyle) {
        case 'linea':
            return Math.round(y) === Math.round(my) && Math.abs(dxm) <= mw * 0.55 ? 1 : 0;
        case 'o':
            return Math.abs(Math.sqrt(dxm * dxm + (y - my) ** 2) - Math.max(1, r * 0.09)) < 0.6 ? 1 : 0;
        case 'zigzag':
            return Math.abs(dxm) <= mw && Math.abs(y - (my + (Math.round(x) % 2 === 0 ? -0.5 : 0.5))) < 0.6 ? 1 : 0;
        case 'disegnata':
            return pattern(look.customMouth, 15, 5, dxm / (mw * 1.25), (y - my + 0.5) / Math.max(1.5, r * 0.16));
        default: {
            const sw = mw * 0.6;
            if (Math.abs(dxm) > sw)
                return 0;
            return Math.abs(y - (my + (1 - dxm * dxm / (sw * sw)) * 1.3 - 0.6)) < 0.55 ? 1 : 0;
        }
        }
    };

    const out = [];
    for (let y = 0; y < r; y++) {
        for (let x = 0; x < c; x++) {
            color = 0;
            let b = mood === 'error' ? Math.max(cross(x, y, ex1), cross(x, y, ex2))
                : Math.max(eye(x, y, ex1 + lookX), eye(x, y, ex2 + lookX));
            if (b === 0)
                b = mouth(x, y);
            if (b > 0)
                out.push([x, y, b, color]);
        }
    }
    return out;
}
