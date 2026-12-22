// @title Crossword Generator
// @description Builds crossword puzzle templates from your own words and clues: grid, numbered clues, solution word, Swedish style, word search and codeword, solution page, with live preview.
// @version 0.14.1
// @tags crossword, puzzle, template, layout, text
'use strict';
/*
 * Crossword Generator – Affinity script v0.14.1
 *
 * Author: Toblerino
 * Copyright © 2026 Toblerino. All rights reserved.
 *
 * Where to get it:
 * Published by user @Toblerino in the Creofora Affinity forum
 * https://creofora.com/
 * This is currently the only place where the script is published.
 * Creofora is an independent community forum; it is not operated
 * by the author, and the author is not affiliated with it.
 *
 * Terms of Use:
 * Free for personal and commercial use.
 * Redistribution or resale of the original or modified
 * script requires prior permission.
 *
 * Disclaimer:
 * This script is provided "as is", without warranty of any kind.
 * Use it at your own risk. The author is not liable for any
 * damage, including data loss or incorrect document layouts.
 *
 * Back up your documents before using this script
 * in production.
 */

// =====================================================================

const VERSION = '0.14.1';

// ---------------------------------------------------------------------
//  CORE – crossword construction (no Affinity dependency, tested in node)
// ---------------------------------------------------------------------
const CORE = (function () {
    function rng(seed) {
        let a = (seed >>> 0) || 1;
        return function () {
            a = (a + 0x6D2B79F5) >>> 0;
            let t = a;
            t = Math.imul(t ^ (t >>> 15), t | 1);
            t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
            return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
        };
    }
    const UML = { 'Ä': 'AE', 'Ö': 'OE', 'Ü': 'UE' }, PLAIN = { 'Ä': 'A', 'Ö': 'O', 'Ü': 'U' };
    // word -> grid letters; umlauts 'ae' (AE/OE/UE), 'keep' (one cell) or 'plain' (A/O/U, Spanish
    // pingüino); ß -> SS always; Ñ stays a letter of its own (Spanish AÑO is not ANO)
    function normalize(w, umlauts) {
        // 0.14: decomposed letters (A + combining ¨ from some sources) first become one letter
        let s = String(w);
        try { s = s.normalize('NFC'); } catch (e) { /* keep */ }
        s = s.replace(/ß/g, 'SS').replace(/ẞ/g, 'SS').toUpperCase();
        if (umlauts === 'plain') s = s.replace(/[ÄÖÜ]/g, c => PLAIN[c]);
        else if (umlauts !== 'keep') s = s.replace(/[ÄÖÜ]/g, c => UML[c]);
        s = s.replace(/[ÀÁÂÃÅ]/g, 'A').replace(/[ÈÉÊË]/g, 'E').replace(/[ÌÍÎÏ]/g, 'I')
            .replace(/[ÒÓÔÕ]/g, 'O').replace(/[ÙÚÛ]/g, 'U').replace(/Ç/g, 'C')
            .replace(/Œ/g, 'OE').replace(/Æ/g, 'AE').replace(/Ÿ/g, 'Y');
        return s.replace(umlauts === 'keep' ? /[^A-ZÄÖÜÑ]/g : /[^A-ZÑ]/g, '');
    }
    // "WORD = clue" per line (also ';', tab, ' - ', ' – ', ':'); returns { entries, errors, dups }
    function parse(text, umlauts) {
        const entries = [], errors = [], dups = [], seen = {};
        const lines = String(text || '').split(/\r\n|\r|\n/);
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i].trim();
            if (!line || line.charAt(0) === '#') continue;
            const m = line.match(/^(.*?)\s*(?:=|;|\t|\s[-–]\s|:)\s*(.*)$/);
            const raw = m ? m[1].trim() : line;
            const clue = m ? m[2].trim() : '';
            const word = normalize(raw, umlauts);
            if (word.length < 2) { errors.push(line); continue; }
            if (seen[word]) { if (dups.indexOf(raw) < 0) dups.push(raw); continue; }
            seen[word] = true;
            entries.push({ raw, word, clue });
        }
        return { entries, errors, dups };
    }

    // one attempt: greedy placement in a shuffled, length-biased order
    // sw (Swedish style): every word needs a clue box right before its first letter
    // (left of an across word, above a down word); a clue box holds one clue per direction
    function attempt(entries, rand, aspect, sw) {
        const cells = new Map();          // key -> { ch, h, v, x, y }
        const clues = new Map();          // key -> { a: entry, d: entry }   (Swedish only)
        const placed = [];
        const key = (x, y) => (x + 2048) * 4096 + y + 2048;
        let minX = 0, maxX = -1, minY = 0, maxY = -1;
        function canPlace(w, x, y, dir) {
            const dx = dir ? 0 : 1, dy = dir ? 1 : 0;
            if (cells.has(key(x - dx, y - dy)) || cells.has(key(x + dx * w.length, y + dy * w.length))) return -1;
            if (sw) {
                const cb = clues.get(key(x - dx, y - dy));
                if (cb && cb[dir ? 'd' : 'a']) return -1;
            }
            let cross = 0;
            for (let i = 0; i < w.length; i++) {
                const cx = x + dx * i, cy = y + dy * i;
                if (sw && clues.has(key(cx, cy))) return -1;
                const c = cells.get(key(cx, cy));
                if (c) {
                    if (c.ch !== w[i] || (dir ? c.v : c.h)) return -1;
                    cross++;
                } else if (cells.has(key(cx + dy, cy + dx)) || cells.has(key(cx - dy, cy - dx))) return -1;
            }
            return cross === w.length ? -1 : cross;
        }
        function put(e, x, y, dir) {
            const w = e.word, dx = dir ? 0 : 1, dy = dir ? 1 : 0;
            for (let i = 0; i < w.length; i++) {
                const cx = x + dx * i, cy = y + dy * i, k = key(cx, cy);
                const c = cells.get(k) || { ch: w[i], h: false, v: false, x: cx, y: cy };
                if (dir) c.v = true; else c.h = true;
                cells.set(k, c);
                if (cx < minX) minX = cx; if (cx > maxX) maxX = cx;
                if (cy < minY) minY = cy; if (cy > maxY) maxY = cy;
            }
            if (sw) {
                const bx = x - dx, by = y - dy, k = key(bx, by);
                const cb = clues.get(k) || {};
                cb[dir ? 'd' : 'a'] = e;
                clues.set(k, cb);
                if (bx < minX) minX = bx; if (by < minY) minY = by;
            }
            placed.push({ entry: e, x, y, dir });
        }
        // size of the bounding box relative to the wanted aspect (w/h)
        function extent(x0, x1, y0, y1) { return Math.max((x1 - x0 + 1) / aspect, y1 - y0 + 1); }

        const order = entries.slice().sort((a, b) => (b.word.length + rand() * 4) - (a.word.length + rand() * 4));
        const first = order.shift();
        if (rand() < 0.5 || aspect >= 1) put(first, 0, 0, 0); else put(first, 0, 0, 1);
        let rest = order, progress = true;
        while (rest.length && progress) {
            progress = false;
            const next = [];
            for (const e of rest) {
                const w = e.word;
                let best = null, bestScore = -Infinity;
                for (const c of cells.values()) {
                    const cx = c.x, cy = c.y;
                    for (let i = 0; i < w.length; i++) {
                        if (w[i] !== c.ch) continue;
                        for (let dir = 0; dir < 2; dir++) {
                            if (dir ? c.v : c.h) continue;
                            const x = dir ? cx : cx - i, y = dir ? cy - i : cy;
                            const cross = canPlace(w, x, y, dir);
                            if (cross < 1) continue;
                            const x1 = dir ? x : x + w.length - 1, y1 = dir ? y + w.length - 1 : y;
                            const x0 = sw && !dir ? x - 1 : x, y0 = sw && dir ? y - 1 : y;
                            const ext = extent(Math.min(minX, x0), Math.max(maxX, x1), Math.min(minY, y0), Math.max(maxY, y1));
                            const shared = sw && clues.has(key(x0, y0)) ? 1 : 0;
                            const score = cross * 3 + shared - ext * 1.5 + rand() * 2;
                            if (score > bestScore) { bestScore = score; best = { x, y, dir }; }
                        }
                    }
                }
                if (best) { put(e, best.x, best.y, best.dir); progress = true; } else next.push(e);
            }
            rest = next;
        }
        let crossings = 0;
        for (const c of cells.values()) if (c.h && c.v) crossings++;
        return { cells, clues, placed, unplaced: rest, minX, maxX, minY, maxY, crossings,
            extent: extent(minX, maxX, minY, maxY) };
    }

    // best of many attempts; opts: { seed, tries, aspect, umlauts }
    function build(entries, opts) {
        opts = opts || {};
        if (!entries.length) return null;
        const rand = rng(opts.seed || 1);
        const tries = opts.tries || 60, aspect = opts.aspect > 0 ? opts.aspect : 1;
        // solution word (0.13): a layout that lacks one of its letters loses against every layout that
        // has them all (a missing letter could only be noticed when solving)
        // (0.14: at most as often as all words hold it, so a letter no layout can give does not
        // favour layouts that leave words out)
        const want = {}, all = {};
        for (const e of entries) for (const ch of e.word) all[ch] = (all[ch] || 0) + 1;
        if (opts.solution) for (const ch of normalize(opts.solution, opts.umlauts)) want[ch] = Math.min((want[ch] || 0) + 1, all[ch] || 0);
        const lacking = a => {
            const have = {};
            for (const c of a.cells.values()) have[c.ch] = (have[c.ch] || 0) + 1;
            let n = 0;
            for (const ch in want) n += Math.max(0, want[ch] - (have[ch] || 0));
            return n;
        };
        let best = null, bestFit = -Infinity;
        for (let t = 0; t < tries; t++) {
            const a = attempt(entries, rand, aspect, !!opts.swedish);
            const fit = a.placed.length * 1000 - a.extent * 10 + a.crossings - (opts.solution ? lacking(a) * 100000 : 0);
            if (fit > bestFit) { bestFit = fit; best = a; }
        }
        return finish(best, opts);
    }

    // normalize coordinates, number the word starts, pick solution cells
    function finish(a, opts) {
        const cols = a.maxX - a.minX + 1, rows = a.maxY - a.minY + 1;
        const grid = [];
        for (let y = 0; y < rows; y++) grid.push(new Array(cols).fill(null));
        for (const c of a.cells.values()) grid[c.y - a.minY][c.x - a.minX] = { ch: c.ch, num: 0, sol: 0 };
        const words = a.placed.map(p => ({ word: p.entry.word, raw: p.entry.raw, clue: p.entry.clue,
            x: p.x - a.minX, y: p.y - a.minY, dir: p.dir, num: 0 }));
        // Swedish: clue boxes right before each word ({ clue: { a: word, d: word } })
        if (opts.swedish) for (const w of words) {
            const bx = w.dir ? w.x : w.x - 1, by = w.dir ? w.y - 1 : w.y;
            const c = grid[by][bx] || (grid[by][bx] = { clue: {} });
            c.clue[w.dir ? 'd' : 'a'] = w;
        }
        let n = 0;
        for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
            const starts = opts.swedish ? [] : words.filter(w => w.x === x && w.y === y);
            if (starts.length) { n++; grid[y][x].num = n; starts.forEach(w => { w.num = n; }); }
        }
        const across = words.filter(w => !w.dir).sort((p, q) => p.num - q.num);
        const down = words.filter(w => w.dir).sort((p, q) => p.num - q.num);
        const res = { cols, rows, grid, across, down, unplaced: a.unplaced.map(e => e.raw),
            swedish: !!opts.swedish, solution: null };
        if (opts.solution) res.solution = pickSolution(res, normalize(opts.solution, opts.umlauts), opts.seed || 1);
        return res;
    }

    // choose one grid cell per letter of the solution word, spread over the grid
    function pickSolution(res, word, seed) {
        const rand = rng((seed * 7919) ^ 0x5bd1e995);
        const used = {}, cells = [], missing = [];
        for (let i = 0; i < word.length; i++) {
            const ch = word[i];
            let best = null, bestScore = -Infinity;
            for (let y = 0; y < res.rows; y++) for (let x = 0; x < res.cols; x++) {
                const c = res.grid[y][x];
                if (!c || c.ch !== ch || used[x + ',' + y]) continue;
                let d = 1e9;
                for (const s of cells) d = Math.min(d, Math.abs(s.x - x) + Math.abs(s.y - y));
                const score = Math.min(d, 6) + rand() * 3;
                if (score > bestScore) { bestScore = score; best = { x, y }; }
            }
            if (best) {
                used[best.x + ',' + best.y] = true;
                res.grid[best.y][best.x].sol = i + 1;
                cells.push({ x: best.x, y: best.y, ch, index: i + 1 });
            } else { missing.push(ch); cells.push({ x: -1, y: -1, ch, index: i + 1 }); }
        }
        return { word, cells, missing };
    }

    // ---- word search: words hidden in a letter grid of cols × rows boxes
    // dirs 0: right, down · 1: + diagonals down-right, up-right · 2: all 8 (also backwards)
    const DIRS = [[[1, 0], [0, 1]], [[1, 0], [0, 1], [1, 1], [1, -1]],
        [[1, 0], [0, 1], [1, 1], [1, -1], [-1, 0], [0, -1], [-1, -1], [-1, 1]]];
    // need: wanted number of shared boxes (solution word: free boxes = its length);
    // -1 = as few as possible (fewer free boxes), null = as many as possible
    // pack (since 0.9.4, rectangular grids with a solution word): words prefer boxes next to
    // letters or the edge, so the free boxes stay together and far fewer remain empty
    // mask (0.11, word search in a shape): mask[y][x] false = box outside the shape; it holds '#',
    // which no letter matches, so no word runs through it
    // spread (0.13, only without an exact need): 1 = words keep away from each other, 2 = also no
    // shared boxes. dens = letters in the 5 × 5 boxes around each box
    // spread (0.14): weight of a box outside the grid in the density map, bonus of the direction drawn for a word
    const EDGE = 0.08, DIRBONUS = 4;
    function searchAttempt(entries, cols, rows, dirs, rand, need, pack, mask, spread) {
        const g = [], nb = [], dens = [];
        for (let y = 0; y < rows; y++) g.push(mask ? mask[y].map(m => m ? '' : '#') : new Array(cols).fill(''));
        const out = (x, y) => x < 0 || y < 0 || x >= cols || y >= rows || g[y][x] === '#';
        // spread (0.13): dens = letters placed within 2 boxes. 0.14: boxes outside the grid (or
        // the shape) count EDGE each, else the words gathered in the gaps along the edges
        if (spread) for (let y = 0; y < rows; y++) {
            dens.push([]);
            for (let x = 0; x < cols; x++) {
                let o = 0;
                for (let j = y - 2; j <= y + 2; j++) for (let i = x - 2; i <= x + 2; i++) if (out(i, j)) o++;
                dens[y].push(o * EDGE);
            }
        }
        // nb: neighbours of each box (of 4) that hold a letter or lie outside the grid (or the shape)
        if (pack) for (let y = 0; y < rows; y++) {
            nb.push([]);
            for (let x = 0; x < cols; x++) nb[y].push(mask ? out(x - 1, y) + out(x + 1, y) + out(x, y - 1) + out(x, y + 1)
                : (x === 0) + (y === 0) + (x === cols - 1) + (y === rows - 1));
        }
        const placed = [], unplaced = [];
        const order = entries.slice().sort((a, b) => (b.word.length + rand()) - (a.word.length + rand()));
        let overlaps = 0, left = order.length;
        for (const e of order) {
            const w = e.word, L = w.length;
            const exact = need != null && need >= 0;
            const rest = exact ? need - overlaps : 0, share = rest / left--;
            let best = null, bestScore = -Infinity;
            // spread: one direction drawn per word gets a bonus, so all directions stay as
            // common as without spread (else straight words fill the gaps, few diagonals)
            const fav = spread && !exact ? Math.floor(rand() * dirs.length) : -1;
            // spread 2: a word that finds no free place may cross others (pass 1) before it stays out
            for (let pass = 0; !best && pass < (spread === 2 && !exact ? 2 : 1); pass++) for (const [dx, dy] of dirs) {
                const bonus = dirs[fav] && dirs[fav][0] === dx && dirs[fav][1] === dy ? DIRBONUS : 0;
                // only start boxes where the whole word stays inside the grid
                const x0 = dx < 0 ? L - 1 : 0, x1 = dx > 0 ? cols - L : cols - 1;
                const y0 = dy < 0 ? L - 1 : 0, y1 = dy > 0 ? rows - L : rows - 1;
                for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
                    let ov = 0, ok = true;
                    for (let i = 0; i < L; i++) {
                        const c = g[y + dy * i][x + dx * i];
                        if (c) { if (c !== w[i]) { ok = false; break; } ov++; }
                    }
                    if (!ok || ov === L) continue;
                    if (exact && ov > rest) continue;
                    if (spread === 2 && !exact && ov && !pass) continue;
                    let score = need == null ? ov * 1.5 + rand() * 2 : exact ? -Math.abs(ov - share) * 2 + rand() * 1.5 : -ov * 1.5 + rand() * 2;
                    if (spread && !exact) {
                        let crowd = 0;
                        for (let i = 0; i < L; i++) crowd += dens[y + dy * i][x + dx * i];
                        score = -crowd / L * 3 + rand() * 2 + (need == null ? ov * 0.3 : 0) + bonus;
                    }
                    if (pack) {
                        let ct = 0;
                        for (let i = 0; i < L; i++) ct += nb[y + dy * i][x + dx * i];
                        score += ct * 4 / L;
                    }
                    if (score > bestScore) { bestScore = score; best = { x, y, dx, dy, ov }; }
                }
            }
            if (!best) { unplaced.push(e); continue; }
            for (let i = 0; i < L; i++) {
                const x = best.x + best.dx * i, y = best.y + best.dy * i;
                if (spread && !g[y][x]) for (let j = Math.max(0, y - 2); j <= Math.min(rows - 1, y + 2); j++)
                    for (let i = Math.max(0, x - 2); i <= Math.min(cols - 1, x + 2); i++) dens[j][i]++;
                if (pack && !g[y][x]) {
                    if (x > 0) nb[y][x - 1]++;
                    if (x < cols - 1) nb[y][x + 1]++;
                    if (y > 0) nb[y - 1][x]++;
                    if (y < rows - 1) nb[y + 1][x]++;
                }
                g[y][x] = w[i];
            }
            overlaps += best.ov;
            placed.push({ word: w, raw: e.raw, clue: e.clue, x: best.x, y: best.y, dx: best.dx, dy: best.dy });
        }
        // spread left words out (the grid is too full to spread them): the normal way, if it places more
        if (spread && unplaced.length && !(need != null && need >= 0)) {
            const alt = searchAttempt(entries, cols, rows, dirs, rand, need, pack, mask, 0);
            if (alt.unplaced.length < unplaced.length) return alt;
        }
        return { g, placed, unplaced, overlaps };
    }
    // square sizes from..to (the grids before 0.9.1)
    function squareSizes(from, to) {
        const list = [];
        for (let n = from; n <= to; n++) list.push([n, n]);
        return list;
    }
    // grid sizes [cols, rows] with at least 'from' boxes, best first: few boxes and a shape close to
    // the free space on the page (aspect = cols / rows, at most 1.8 times wider or taller); the
    // longest word fits across or down; at least 5 × 6 boxes. Very long words: square grids
    function rectSizes(from, longest, aspect) {
        const list = [], top = Math.max(40, longest), lim = Math.log(1.8);
        from = Math.max(from, 30);
        for (let r = 5; r <= top; r++) for (let c = 5; c <= top; c++) {
            if (Math.max(c, r) < longest || c * r < from) continue;
            const q = Math.abs(Math.log(c / r / aspect));
            if (q <= lim) list.push({ c, r, score: c * r * (1 + 0.15 * q) });
        }
        // (0.14: very many letters need squares above 40 × 40, before no size at all came back)
        const n = Math.max(6, longest, Math.ceil(Math.sqrt(from)));
        if (!list.length) return squareSizes(n, Math.max(top, n));
        list.sort((a, b) => a.score - b.score);
        return list.slice(0, 60).map(s => [s.c, s.r]);
    }
    // ---- shapes for the word search (0.11): inside(u, v) on the unit square (u across, v down),
    // aspect = width / height of the shape. 1 circle, 2 heart, 3 star, 4 hexagon, 5 diamond,
    // 6 the shape selected in Affinity (a bitmap, see figureFromBits)
    function inPolygon(pts, u, v) {
        let c = false;
        for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
            const [xi, yi] = pts[i], [xj, yj] = pts[j];
            if ((yi > v) !== (yj > v) && u < (xj - xi) * (v - yi) / (yj - yi) + xi) c = !c;
        }
        return c;
    }
    const STAR = [];
    for (let k = 0; k < 10; k++) {
        const a = -Math.PI / 2 + k * Math.PI / 5, r = k % 2 ? 0.36 : 0.52;
        STAR.push([0.5 + r * Math.cos(a), 0.54 + r * Math.sin(a) * 0.98]);
    }
    const FIGURES = [null,
        { aspect: 1, inside: (u, v) => (u - 0.5) * (u - 0.5) + (v - 0.5) * (v - 0.5) <= 0.25 },
        { aspect: 1, inside: (u, v) => {
            const x = (u - 0.5) * 2.3, y = 1.24 - v * 2.26, a = x * x + y * y - 1;
            return a * a * a - x * x * y * y * y <= 0;
        } },
        { aspect: 1.05, inside: (u, v) => inPolygon(STAR, u, v) },
        { aspect: 2 / Math.sqrt(3), inside: (u, v) => {
            const x = Math.abs(u - 0.5) * 2, y = Math.abs(v - 0.5) * 2;
            return y <= 1 && x + y / 2 <= 1;
        } },
        { aspect: 1, inside: (u, v) => Math.abs(u - 0.5) + Math.abs(v - 0.5) <= 0.5 }];
    // selected shape, stored as 'w:h:aspect:base64' (w × h bits, row by row)
    function figureFromBits(text) {
        const m = /^(\d+):(\d+):([\d.]+):([A-Za-z0-9+/=]+)$/.exec(String(text || ''));
        if (!m) return null;
        const w = +m[1], h = +m[2], aspect = Math.max(0.2, Math.min(5, +m[3]));
        const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/', bits = [];
        for (const ch of m[4].replace(/=+$/, '')) {
            const n = chars.indexOf(ch);
            for (let b = 5; b >= 0; b--) bits.push((n >> b) & 1);
        }
        if (!w || !h || bits.length < w * h) return null;
        return { aspect, inside: (u, v) => !!bits[Math.min(h - 1, Math.floor(v * h)) * w + Math.min(w - 1, Math.floor(u * w))] };
    }
    function figureOf(opts) {
        if (opts.figure === 6) return figureFromBits(opts.figureBits);
        return FIGURES[opts.figure] || null;
    }
    // boxes inside the shape: at least 5 of 9 sample points of a box lie inside
    function figureMask(fig, cols, rows) {
        const mask = [];
        let count = 0;
        for (let y = 0; y < rows; y++) {
            mask.push([]);
            for (let x = 0; x < cols; x++) {
                let k = 0;
                for (let j = 0; j < 3; j++) for (let i = 0; i < 3; i++) if (fig.inside((x + (i + 0.5) / 3) / cols, (y + (j + 0.5) / 3) / rows)) k++;
                mask[y].push(k >= 5);
                if (k >= 5) count++;
            }
        }
        // empty rows and columns at the edges are dropped
        while (mask.length > 1 && !mask[0].some(Boolean)) mask.shift();
        while (mask.length > 1 && !mask[mask.length - 1].some(Boolean)) mask.pop();
        while (mask[0].length > 1 && !mask.some(r => r[0])) mask.forEach(r => r.shift());
        while (mask[0].length > 1 && !mask.some(r => r[r.length - 1])) mask.forEach(r => r.pop());
        return { mask, count, cols: mask[0].length, rows: mask.length };
    }
    const FIGURE_MIN = 15;     // smallest automatic grid of a shape (a heart of 10 × 10 boxes is hard to see)
    function figureSearch(entries, opts, fig) {
        const rand = rng((opts.seed || 1) * 31 + 7);
        const dirs = DIRS[opts.dirs] || DIRS[1];
        const longest = Math.max(...entries.map(e => e.word.length));
        const letters = entries.reduce((s, e) => s + e.word.length, 0);
        const fixed = opts.size > 0 ? Math.round(opts.size) : 0;
        const sol = opts.solution ? normalize(opts.solution, opts.umlauts) : '';
        const want = sol ? letters * 0.95 + sol.length : letters * 1.4;
        const dims = n => fig.aspect >= 1 ? [n, Math.max(5, Math.round(n / fig.aspect))] : [Math.max(5, Math.round(n * fig.aspect)), n];
        let best = null;
        const top = Math.max(40, longest); // 0.14: a word over 40 letters found no size before
        for (let n = fixed || Math.max(FIGURE_MIN, longest); n <= (fixed || top); n++) {
            const fm = figureMask(fig, ...dims(n)), cols = fm.cols, rows = fm.rows;
            if (!fixed && fm.count < want && n < top) continue;
            let pick = null;
            for (let t = 0; t < 20; t++) {
                // 0.14.1 (mix): with a solution word the words spread over the shape instead of packing
                // together, so the spare boxes and solution letters lie between the words
                const mix = !!sol && !!opts.mix;
                const a = searchAttempt(entries, cols, rows, dirs, rand, sol ? -1 : null, !!sol && !mix, fm.mask, mix ? 1 : opts.spread);
                a.free = fm.count - letters + a.overlaps;
                // equal word count: with a solution word the fewest spare boxes, else the most crossings
                // (spread: the fewest, 0.14)
                if (!pick || a.placed.length > pick.placed.length || a.placed.length === pick.placed.length
                    && (sol ? a.free < pick.free : opts.spread ? a.overlaps < pick.overlaps : a.overlaps > pick.overlaps)) pick = a;
                if (!a.unplaced.length && (!sol || a.free >= sol.length) && t >= 4) break;
            }
            Object.assign(pick, { cols, rows, inside: fm.count });
            if (!best || pick.placed.length > best.placed.length) best = pick;
            if (!pick.unplaced.length && (!sol || pick.free >= sol.length)) { best = pick; break; }
            if (fixed) break;
        }
        const { cols, rows } = best;
        const freeBoxes = [];
        best.g.forEach((row, y) => row.forEach((c, x) => { if (!c) freeBoxes.push([x, y]); }));
        const solOk = !!sol && !best.unplaced.length && freeBoxes.length >= sol.length;
        const pool = entries.map(e => e.word).join('') + 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
        const use = {};
        if (solOk) for (let k = 0; k < sol.length; k++) use[freeBoxes[Math.floor(k * freeBoxes.length / sol.length)].join()] = k + 1;
        const grid = best.g.map((row, y) => row.map((c, x) => c === '#' ? { ch: '', w: false, out: true }
            : c ? { ch: c, w: true }
            : !solOk ? { ch: pool[Math.floor(rand() * pool.length)], w: false }
            : use[x + ',' + y] ? { ch: sol[use[x + ',' + y] - 1], w: false, s: use[x + ',' + y] } : { ch: '', w: false, blank: true }));
        const twice = noSecondCopy(grid, cols, rows, best.placed, solOk ? null : pool, rand);
        return { search: true, figure: opts.figure, inside: best.inside, cols, rows, grid, words: best.placed, twice,
            crossed: opts.spread === 2 && !sol && best.overlaps > 0,
            across: best.placed, down: [], unplaced: best.unplaced.map(e => e.raw), swedish: false, solution: null,
            searchSol: !sol ? null : solOk ? { word: sol, raw: String(opts.solution).trim(), ok: true, blanks: freeBoxes.length - sol.length }
                : { word: sol, raw: String(opts.solution).trim(), ok: false, free: freeBoxes.length } };
    }

    // opts: { seed, size (0 = automatic), dirs (0..2), solution, umlauts, square, aspect }
    // automatic size: any rectangle close to aspect (cols / rows), or square grids (square: true,
    // the grids of puzzles made before 0.9.1); a fixed size is always square
    // solution: the free boxes, read row by row, spell this word (spaces ignored)
    function wordSearch(entries, opts) {
        if (!entries.length) return null;
        const fig = figureOf(opts);
        if (fig) return figureSearch(entries, opts, fig);
        const rand = rng((opts.seed || 1) * 31 + 7);
        const dirs = DIRS[opts.dirs] || DIRS[1];
        const longest = Math.max(...entries.map(e => e.word.length));
        const letters = entries.reduce((s, e) => s + e.word.length, 0);
        const fixed = opts.size > 0 ? Math.round(opts.size) : 0;
        const square = !!(fixed || opts.square);
        const aspect = opts.aspect > 0 ? opts.aspect : 1;
        const sol = opts.solution ? normalize(opts.solution, opts.umlauts) : '';
        if (sol) {
            // free boxes = cols × rows − letters + shared boxes. Smallest grid that holds all words; there the
            // solution should fill the free boxes exactly; if there are more free boxes, the extra ones stay empty
            const L = sol.length;
            const sizes = square ? squareSizes(fixed || Math.max(6, longest, Math.floor(Math.sqrt(letters + L))), fixed || Math.max(40, longest))
                : rectSizes(letters + L - Math.round(letters * 0.12), longest, aspect);
            // square: the first size that works (as before 0.9.1); rectangles: the best of the first few
            let found = null, tried = 0;
            for (const [cols, rows] of sizes) {
                let pick = null;
                const need = L + letters - cols * rows;
                // rectangles: many sizes are tried, so fewer attempts each (far too many shared boxes never work)
                const tries = square ? 80 : need <= letters * 0.12 ? 40 : 0;
                for (let t = 0; t < tries && need >= 0; t++) {
                    const a = searchAttempt(entries, cols, rows, dirs, rand, need, !square);
                    if (!a.unplaced.length && a.overlaps === need) { pick = a; break; }
                }
                for (let t = 0; !pick && t < (square ? 40 : 30); t++) {
                    const a = searchAttempt(entries, cols, rows, dirs, rand, t % 2 ? -1 : null, !square && t % 2 === 1, null, opts.spread);
                    if (a.unplaced.length || cols * rows - letters + a.overlaps < L) continue;
                    if (!pick || a.overlaps < pick.overlaps) pick = a;
                    if (t >= 12) break;
                }
                if (!pick) continue;
                const blanks = cols * rows - letters + pick.overlaps - L;
                if (!found || blanks < found.blanks) found = { pick, cols, rows, blanks };
                if (square || !blanks || ++tried >= 4) break;
            }
            if (found) {
                const { pick, cols, rows } = found;
                // letters of the solution spread evenly over the free boxes in reading order
                const free = [];
                pick.g.forEach((row, y) => row.forEach((c, x) => { if (!c) free.push([x, y]); }));
                const use = {};
                for (let k = 0; k < L; k++) use[free[Math.floor(k * free.length / L)].join()] = k + 1;
                const grid = pick.g.map((row, y) => row.map((c, x) => c ? { ch: c, w: true }
                    : use[x + ',' + y] ? { ch: sol[use[x + ',' + y] - 1], w: false, s: use[x + ',' + y] } : { ch: '', w: false, blank: true }));
                return { search: true, cols, rows, grid, words: pick.placed, twice: noSecondCopy(grid, cols, rows, pick.placed, null, rand),
                    across: pick.placed, down: [], unplaced: [],
                    swedish: false, solution: null, searchSol: { word: sol, raw: String(opts.solution).trim(), ok: true, blanks: free.length - L } };
            }
        }
        const start = fixed || Math.max(6, longest, Math.ceil(Math.sqrt(letters * 1.4)));
        const sizes = square ? squareSizes(start, fixed || Math.max(40, start)) : rectSizes(Math.ceil(letters * 1.4), longest, aspect);
        let best = null;
        for (let i = 0; i < sizes.length && i < (fixed ? 1 : square ? 12 : 60); i++) {
            const [cols, rows] = sizes[i];
            for (let t = 0; t < (fixed ? 40 : 15); t++) {
                const a = searchAttempt(entries, cols, rows, dirs, rand, undefined, false, null, opts.spread);
                if (!best || a.placed.length > best.placed.length || a.placed.length === best.placed.length
                    && (opts.spread ? a.overlaps < best.overlaps : a.overlaps > best.overlaps))
                    best = Object.assign(a, { cols, rows });
                if (!a.unplaced.length && t >= 4) break;
            }
            if (!best.unplaced.length || square && cols >= 40) break;
        }
        // fill the free boxes: letters of the words mixed with the alphabet
        const pool = entries.map(e => e.word).join('') + 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';
        const grid = best.g.map(row => row.map(c => c ? { ch: c, w: true } : { ch: pool[Math.floor(rand() * pool.length)], w: false }));
        const twice = noSecondCopy(grid, best.cols, best.rows, best.placed, pool, rand);
        // solution word did not fit: normal grid, the result text says how many letters would fit
        const free = grid.reduce((s, row) => s + row.filter(c => !c.w).length, 0);
        return { search: true, cols: best.cols, rows: best.rows, grid, words: best.placed, twice,
            crossed: opts.spread === 2 && !sol && best.overlaps > 0,
            across: best.placed, down: [], unplaced: best.unplaced.map(e => e.raw), swedish: false, solution: null,
            searchSol: sol ? { word: sol, raw: String(opts.solution).trim(), ok: false, free } : null };
    }

    // a listed word should be findable only where it was hidden: filler letters that spell it
    // a second time (in any of the 8 directions, solvers look everywhere) are drawn again.
    // Returns the words that still appear twice (e.g. ER inside TIGER). pool null: only report
    function noSecondCopy(grid, cols, rows, words, pool, rand) {
        const all = DIRS[2];
        function copies(w, cb) {
            const W = w.word, L = W.length, ex0 = w.x + w.dx * (L - 1), ey0 = w.y + w.dy * (L - 1);
            for (const [dx, dy] of all) {
                const x0 = dx < 0 ? L - 1 : 0, x1 = dx > 0 ? cols - L : cols - 1;
                const y0 = dy < 0 ? L - 1 : 0, y1 = dy > 0 ? rows - L : rows - 1;
                for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
                    if (grid[y][x].ch !== W[0]) continue;
                    let i = 1;
                    while (i < L && grid[y + dy * i][x + dx * i].ch === W[i]) i++;
                    if (i < L) continue;
                    // the hidden word itself (a palindrome also backwards)
                    if (x === w.x && y === w.y && dx === w.dx && dy === w.dy) continue;
                    if (x === ex0 && y === ey0 && dx === -w.dx && dy === -w.dy) continue;
                    const filler = [];
                    for (let k = 0; k < L; k++) if (!grid[y + dy * k][x + dx * k].w) filler.push(grid[y + dy * k][x + dx * k]);
                    cb(filler);
                }
            }
        }
        for (let round = 0; pool && round < 60; round++) {
            const bad = [];
            for (const w of words) copies(w, f => { if (f.length) bad.push(f); });
            if (!bad.length) break;
            for (const f of bad) f[Math.floor(rand() * f.length)].ch = pool[Math.floor(rand() * pool.length)];
        }
        const twice = [];
        for (const w of words) { let k = 0; copies(w, () => { k++; }); if (k) twice.push(w.raw); }
        return twice;
    }

    // ---- codeword: every letter gets a number (1..N, shuffled); some letters are given
    // opts: { seed, given }
    function codeword(res, opts) {
        const rand = rng((opts.seed || 1) * 97 + 13);
        const count = {};
        for (const row of res.grid) for (const c of row) if (c && c.ch) count[c.ch] = (count[c.ch] || 0) + 1;
        const letters = Object.keys(count);
        for (let i = letters.length - 1; i > 0; i--) {
            const j = Math.floor(rand() * (i + 1));
            const t = letters[i]; letters[i] = letters[j]; letters[j] = t;
        }
        const num = {};
        letters.forEach((ch, i) => { num[ch] = i + 1; });
        // given letters: prefer letters that appear often (more help), with some chance
        const cand = Object.keys(count).sort((a, b) => (count[b] + rand() * 3) - (count[a] + rand() * 3));
        const given = cand.slice(0, Math.max(0, Math.min(cand.length, Math.round(opts.given || 0))));
        for (const row of res.grid) for (const c of row) if (c && c.ch) { c.code = num[c.ch]; c.given = given.indexOf(c.ch) >= 0; }
        res.codeword = true;
        res.code = { letters, given };
        return res;
    }

    return { parse, build, wordSearch, codeword, normalize, rng, figureOf, figureMask };
})();

// ---------------------------------------------------------------------
//  AFFINITY
// ---------------------------------------------------------------------
const { app } = require('/application.js');
const { Dialog, DialogResult } = require('/dialog.js');
const { Document, NewDocumentOptions } = require('/document.js');
const { PageDocumentProperties } = require('/documentproperties.js');
const { Selection, TextSelection } = require('/selections.js');
const { StoryRange } = require('/story.js');
const { AddChildNodesCommandBuilder, CompoundCommandBuilder, DocumentCommand } = require('/commands.js');
const { InsertionMode } = require('affinity:commands');
const { ContainerNodeDefinition, PolyCurveNodeDefinition, ArtTextNodeDefinition, FrameTextNodeDefinition } = require('/nodes.js');
const { CurveBuilder, PolyCurve, Rectangle, Point } = require('/geometry.js');
const { FillDescriptor } = require('/fills.js');
const { BlendMode } = require('affinity:common');
const { LineStyle, LineStyleDescriptor, LineCap, LineJoin, StrokeAlignment } = require('/linestyle.js');
const { RGBA8, CMYK8, RasterFormat, ColourProfile } = require('/colours.js');
const { StoryBuilder } = require('/storybuilder.js');
const { StoryDelta } = require('/storydelta.js');
const { GlyphAttDoubleType } = require('/glyphatts.js');
const { ParagraphAlignXType, ParagraphAttStringType } = require('/paragraphatts.js');
const { Font, FontWeight, FontWidth } = require('/fonts.js');
const { UnitType } = require('/units.js');

const TAG_KEY = 'crossword.settings';
const CAP = 0.7;                       // cap height / em size (most sans fonts)
// A4, A5, Letter (8.5 x 11 in), [3 = own size], 5 x 8 in, 6 x 9 in, 8 x 10 in (mm)
const PAGE_FORMATS = [[210, 297], [148, 210], [215.9, 279.4], null, [127, 203.2], [152.4, 228.6], [203.2, 254]];
// page size of a new document in mm: one of PAGE_FORMATS or (format 3) the own width and height
function pageSizeMm(v) {
    if (v.format === 3) return [Math.max(50, num(v.pageWMm, 127)), Math.max(50, num(v.pageHMm, 127))];
    return PAGE_FORMATS[v.format] || PAGE_FORMATS[0];
}

function say(msg) { try { app.alert(msg); } catch (e) { console.log(msg); } }
function isOk(r) { return (r && r.value !== undefined ? r.value : r) == DialogResult.Ok.value; }
function num(x, d) { const n = Number(x && x.value !== undefined ? x.value : x); return isFinite(n) ? n : d; }
// umlaut option of the dialog -> CORE.normalize mode
function umlautMode(v) { return ['ae', 'keep', 'plain'][v.umlauts] || 'ae'; }
function hexToRGB(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
    const n = m ? parseInt(m[1], 16) : 0;
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function colourToHex(c) {
    if (!c) return null;
    const v = c.rgba8, h = x => ('0' + x.toString(16)).slice(-2);
    return ('#' + h(v.r) + h(v.g) + h(v.b)).toUpperCase();
}

// ---- colours: mode 0 = like the document (RGB or CMYK), 1 = RGB, 2 = CMYK
// (CMYK: greys and black as pure K)
let COLOUR_MODE = 0;
// palette of the current build (set from the dialog values in plan)
let PAL = { text: [0, 0, 0], line: [0, 0, 0], box: [255, 255, 255], dim: [170, 170, 170], bg: [255, 255, 255] };
function setPalette(v) {
    const c = (hex, d) => hex ? hexToRGB(hex) : d;
    PAL = { text: c(v.textCol, [0, 0, 0]), line: c(v.lineCol, [0, 0, 0]), box: c(v.boxCol, [255, 255, 255]),
        dim: c(v.dimCol, [170, 170, 170]), bg: c(v.bgCol, [255, 255, 255]) };
}
function docIsCMYK(doc) { try { return String(doc.format) === 'CMYKA8'; } catch (e) { return false; } }
function isCMYK(doc) { return COLOUR_MODE === 2 || COLOUR_MODE === 0 && docIsCMYK(doc); }
function solid(doc, rgb) {
    let col;
    if (isCMYK(doc)) {
        // greys and black as pure K, other colours by a simple conversion
        const r = rgb[0] / 255, g = rgb[1] / 255, b = rgb[2] / 255, k = 1 - Math.max(r, g, b);
        const d = 1 - k || 1;
        const grey = Math.abs(r - g) < 0.02 && Math.abs(g - b) < 0.02;
        col = grey ? CMYK8(0, 0, 0, Math.round(k * 255))
            : CMYK8(Math.round((1 - r - k) / d * 255), Math.round((1 - g - k) / d * 255), Math.round((1 - b - k) / d * 255), Math.round(k * 255));
    } else col = RGBA8(rgb[0], rgb[1], rgb[2], 255);
    return FillDescriptor.createSolid(col, BlendMode.Normal);
}

// ---- pages: spread coordinates of each page of a spread (pages side by side)
function pagesOf(spread) {
    const e = spread.getSpreadExtents();
    const n = Math.max(1, num(spread.pageCount, 1));
    const res = [];
    for (let i = 0; i < n; i++) res.push({ spread, x: e.x + e.width * i / n, y: e.y, w: e.width / n, h: e.height });
    return res;
}
// content on a page? hidden nodes and the nodes in ignore (the old puzzle when editing) do not count
function hasContent(spread, page, ignore) {
    let found = false;
    (function walk(n) {
        for (const c of n.children) {
            if (found) return;
            try { if (c.isVisible === false) continue; } catch (e) { /* ignore */ }
            if (ignore && ignore.some(x => { try { return x.isSameNode(c); } catch (e) { return false; } })) continue;
            if (String(c) === '[object LayerNode]') { walk(c); continue; }
            try {
                const b = c.getSpreadBaseBox(false);
                if (b.x < page.x + page.w && b.x + b.width > page.x && b.y < page.y + page.h && b.y + b.height > page.y) found = true;
            } catch (e) { /* ignore */ }
        }
    })(spread);
    return found;
}
// chosen once when the script starts (the live preview itself is content and must not move the
// puzzle): the empty page of the current spread (or its first page), or the page of the puzzle
// being edited; whether that page and the next page are empty
function choosePage(doc, near, ignore) {
    const spreads = [...doc.spreads];
    const spread = near ? near.spread : doc.currentSpread;
    const si = Math.max(0, spreads.findIndex(s => s.isSameNode(spread)));
    const pages = pagesOf(spread);
    let idx = 0;
    if (near) idx = Math.max(0, pages.findIndex(p => near.x >= p.x && near.x < p.x + p.w));
    else if (pages.length > 1) {
        const empty = pages.findIndex(p => !hasContent(spread, p, ignore));
        idx = empty >= 0 ? empty : 0;
    }
    let next = null;
    if (idx + 1 < pages.length) next = pages[idx + 1];
    else if (si + 1 < spreads.length) next = pagesOf(spreads[si + 1])[0];
    return { spread, page: pages[idx], next,
        busy: !near && hasContent(spread, pages[idx], ignore),
        nextBusy: !!next && hasContent(next.spread, next, ignore) };
}
// puzzle page and solution page: the next page if it is empty, else beside the puzzle page
// on the pasteboard (solMoved: 'busy' = next page not empty, 'none' = no next page)
function targetPages(doc, v, choice) {
    const page = choice.page;
    let sol = null, solMoved = '';
    if (v.solutionPlace === 0) {
        if (choice.next && !choice.nextBusy) sol = choice.next;
        else solMoved = choice.next ? 'busy' : 'none';
    }
    if (v.solutionPlace !== 2 && !sol) {
        const gap = 20 * mmToPx(doc);
        const e = choice.spread.getSpreadExtents();
        sol = { spread: choice.spread, x: e.x + e.width + gap, y: page.y, w: page.w, h: page.h };
    }
    return { page, sol: v.solutionPlace === 2 ? null : sol, busy: choice.busy, solMoved };
}
function mmToPx(doc) {
    try { return doc.unitValueConverter.getConversionFactor(UnitType.Millimetre, UnitType.Pixel); } catch (e) { return doc.dpi / 25.4; }
}

// ---- text helpers
// rough width of a text in Arial-like fonts (no font metrics in the SDK)
function textWidth(text, sizePx, bold) {
    let w = 0;
    for (const ch of String(text)) {
        if (/[A-ZÄÖÜÀ-ÞŒ0-9]/.test(ch)) w += /[IJ1]/.test(ch) ? 0.4 : /[MWŒ]/.test(ch) ? 0.85 : 0.68;
        else if (/[a-zß-ÿœ]/.test(ch)) w += /[ijlft]/.test(ch) ? 0.3 : /[mw]/.test(ch) ? 0.8 : 0.54;
        else w += ch === ' ' ? 0.28 : 0.36;
    }
    return w * sizePx * (bold ? 1.06 : 1);
}
// font size that keeps a one-line text inside maxW (at least floor × the size, default 60 %)
function fitSize(text, sizePx, maxW, bold, floor) {
    const w = textWidth(text, sizePx, bold);
    return w > maxW ? Math.max(sizePx * (floor || 0.6), sizePx * maxW / w) : sizePx;
}
// lines of a word-wrapped text
function wrapLines(text, w, sizePx, bold) {
    let lines = 1, line = '';
    for (const wd of String(text).split(/\s+/).filter(Boolean)) {
        const t = line ? line + ' ' + wd : wd;
        if (line && textWidth(t, sizePx, bold) > w) { lines++; line = wd; } else line = t;
    }
    return lines;
}
// left-aligned text that wraps inside width w; h = cap top of the first line to the last baseline
function hintText(doc, text, x, capTop, w, sizePx, style, fam, bold) {
    const lines = wrapLines(text, w * 0.95, sizePx, bold);
    const h = (lines - 1) * sizePx * 1.2 + sizePx * CAP;
    return { def: cellText(doc, text, x, capTop, w, sizePx, 'l', style, fam, bold, h + sizePx * 1.5), h };
}
// title: one line that shrinks to the width of the page (down to 70 %), a longer title wraps
function titleText(doc, text, x, top, sizePx, maxW, style, fam) {
    const size = fitSize(text, sizePx, maxW, true, 0.7);
    if (textWidth(text, size, true) <= maxW) return { def: artText(doc, text, x, top + size * CAP, size, 'l', style, fam, true), h: size * CAP };
    return hintText(doc, text, x, top, maxW, size, style, fam, true);
}
function fontOf(family, bold) {
    try { return Font.create(family, bold ? FontWeight.Bold : FontWeight.Normal, false, FontWidth.Normal); } catch (e) { return null; }
}
// 0.14: setting a font costs about 1 ms per text in Affinity 3.3.1, even when it is the font the
// text has anyway; skipped when the default text style already uses it (23 × 23 word search in
// Arial: 529 letters 0.85 s -> 0.03 s). Compared by family, weight, italic and width
// (postscriptName is empty in 3.3.1)
const FONT_CACHE = {};
const fontId = f => [f.familyName, f.weight, f.isItalic, f.width].join('|');
function setFont(ga, family, bold) {
    const key = family + (bold ? '|b' : '');
    if (!(key in FONT_CACHE)) {
        const f = fontOf(family, bold);
        let id = '';
        try { id = f ? fontId(f) : ''; } catch (e) { id = ''; }
        FONT_CACHE[key] = { f, id };
    }
    const c = FONT_CACHE[key];
    if (!c.f) return;
    try { if (c.id && fontId(ga.font) === c.id) return; } catch (e) { /* set it */ }
    ga.font = c.f;
}
// one-line artistic text; anchor = baseline point; align 'l' | 'c' | 'r'
function artText(doc, text, x, y, sizePx, align, style, family, bold) {
    const sb = StoryBuilder.create();
    sb.setToArtisticTextDefaultStyle(doc.dpi, doc.format);
    const pa = sb.paragraphAtts;
    pa.alignXType = align === 'c' ? ParagraphAlignXType.Centre : align === 'r' ? ParagraphAlignXType.Right : ParagraphAlignXType.Left;
    pa.styleName = style;
    sb.setParagraphAtts(pa);
    const ga = sb.glyphAtts;
    ga.setDoubleValue(GlyphAttDoubleType.Height, sizePx);
    setFont(ga, family, bold);
    ga.brushFill = solid(doc, PAL.text);
    sb.setGlyphAtts(ga);
    sb.addText(text);
    const def = ArtTextNodeDefinition.createFromStoryBuilder({ x, y }, sb);
    return def;
}
// one-line text frame inside a box: capTop = top of the capitals (a frame's first
// baseline sits one cap height below its top); align 'l' | 'c' | 'r'
function cellText(doc, text, x, capTop, w, sizePx, align, style, family, bold, h, rgb) {
    const sb = StoryBuilder.create();
    sb.setToFrameTextDefaultStyle(doc.dpi, doc.format);
    const pa = sb.paragraphAtts;
    pa.alignXType = align === 'c' ? ParagraphAlignXType.Centre : align === 'r' ? ParagraphAlignXType.Right : ParagraphAlignXType.Left;
    pa.styleName = style;
    pa.spaceAfter = 0;
    pa.spaceBefore = 0;
    pa.leftIndent = 0;
    pa.firstLineIndent = 0;
    sb.setParagraphAtts(pa);
    const ga = sb.glyphAtts;
    ga.setDoubleValue(GlyphAttDoubleType.Height, sizePx);
    setFont(ga, family, bold);
    ga.brushFill = solid(doc, rgb || PAL.text);
    sb.setGlyphAtts(ga);
    sb.addText(text);
    return FrameTextNodeDefinition.createFromStoryBuilder(new Rectangle(x, capTop, w, h || sizePx * 1.4), sb);
}
// frame text with paragraphs [{ text, style, size, bold, indent, spaceBefore }]
function frameText(doc, rect, paras, family, mm) {
    const sb = StoryBuilder.create();
    sb.setToFrameTextDefaultStyle(doc.dpi, doc.format);
    paras.forEach((p, i) => {
        const pa = sb.paragraphAtts;
        pa.styleName = p.style;
        pa.alignXType = ParagraphAlignXType.Left;
        pa.spaceAfter = 0;
        pa.spaceBefore = p.spaceBefore || 0;
        pa.leftIndent = p.indent || 0;
        pa.firstLineIndent = -(p.indent || 0);
        pa.defaultTabStops = p.indent || 6 * mm;
        sb.setParagraphAtts(pa);
        const ga = sb.glyphAtts;
        ga.setDoubleValue(GlyphAttDoubleType.Height, p.size);
        setFont(ga, family, p.bold);
        ga.brushFill = solid(doc, PAL.text);
        sb.setGlyphAtts(ga);
        if (i > 0) sb.addParagraphBreak();
        sb.addText(p.text);
    });
    return FrameTextNodeDefinition.createFromStoryBuilder(new Rectangle(rect.x, rect.y, rect.w, rect.h), sb);
}
function squares(list) {
    const pc = PolyCurve.create();
    for (const s of list) {
        const cb = CurveBuilder.create().beginXY(s.x, s.y);
        cb.lineToXY(s.x + s.w, s.y); cb.lineToXY(s.x + s.w, s.y + s.h); cb.lineToXY(s.x, s.y + s.h); cb.close();
        pc.addCurve(cb.createCurve());
    }
    return pc;
}
// small filled triangles (arrows of the Swedish clue boxes): [[x,y],[x,y],[x,y]]
function trianglesNode(doc, list, rgb, name) {
    const pc = PolyCurve.create();
    for (const t of list) {
        const cb = CurveBuilder.create().beginXY(t[0][0], t[0][1]);
        cb.lineToXY(t[1][0], t[1][1]); cb.lineToXY(t[2][0], t[2][1]); cb.close();
        pc.addCurve(cb.createCurve());
    }
    const lsd = LineStyleDescriptor.create(LineStyle.create({ weight: 0, cap: LineCap.Butt, join: LineJoin.Miter }),
        { isScale: true, strokeAlignment: StrokeAlignment.Centre });
    return named(PolyCurveNodeDefinition.create(pc, solid(doc, rgb), FillDescriptor.createNone(), lsd, FillDescriptor.createNone()), name);
}
// ---- hyphenation of long clue words (simple syllable rules, no dictionary): a break before a
// single consonant between vowels (Ha-se), between two consonants (Kas-se, Ost-see); of three or
// more the longest onset a word can start with goes to the next line (Haupt-stadt, fahr-zeug);
// 'sch', 'ch', 'ck', 'ph', 'th', 'qu' stay together; French and Spanish keep consonant + l/r
// together (ha-blar); a hyphen in the word is a break too
let HYPH_LANG = 'en';
const HY_LETTER = /[a-zß-öø-ÿœæ]/;
const HY_VOWEL = /[aeiouyäöüàâáãåéèêëíìîïóòôõúùûœæ]/;
const HY_UNITS = { en: ['sch', 'ch', 'ck', 'ph', 'th', 'sh', 'wh', 'qu', 'gh'], de: ['sch', 'ch', 'ck', 'ph', 'th', 'qu'],
    fr: ['ch', 'ph', 'th', 'gn', 'qu'], es: ['ch', 'll', 'rr', 'qu'] };
const HY_ONSETS = ['bl', 'br', 'cl', 'cr', 'dr', 'fl', 'fr', 'gl', 'gr', 'kl', 'kn', 'kr', 'pf', 'pfl', 'pfr', 'pl', 'pr', 'sc', 'scr', 'sk',
    'sl', 'sm', 'sn', 'sp', 'spl', 'spr', 'st', 'str', 'sw', 'tr', 'tw', 'zw', 'wr', 'schl', 'schm', 'schn', 'schr', 'schw', 'thr', 'shr', 'chr', 'phr'];
// positions p where the word may be broken (head = word.slice(0, p)); minimum 2 letters before
// and 3 after a break inside a letter run
function hyphenPoints(word, lang) {
    const lw = String(word).toLowerCase(), pts = [];
    const units = HY_UNITS[lang] || HY_UNITS.en, keepLiquid = lang === 'fr' || lang === 'es';
    let i = 0;
    while (i < lw.length) {
        if (lw[i] === '-' && i > 0 && i < lw.length - 1) pts.push(i + 1);
        if (!HY_LETTER.test(lw[i])) { i++; continue; }
        const start = i;
        while (i < lw.length && HY_LETTER.test(lw[i])) i++;
        const run = lw.slice(start, i);
        // units: vowel groups (V) and consonants or consonant groups (C)
        const u = [];
        for (let k = 0; k < run.length;) {
            const isV = HY_VOWEL.test(run[k]) && !(run[k] === 'y' && k === 0 && HY_VOWEL.test(run[k + 1] || ''));
            if (isV) {
                let e = k + 1;
                while (e < run.length && HY_VOWEL.test(run[e]) && !(run[e] === 'u' && run[e - 1] === 'q')) e++;
                u.push({ v: true, at: k, len: e - k }); k = e; continue;
            }
            const g = units.find(s => run.startsWith(s, k));
            const len = g ? g.length : 1;
            u.push({ v: false, at: k, len, ch: run.slice(k, k + len) }); k += len;
        }
        let prevV = -1;
        for (let k = 0; k < u.length; k++) {
            if (!u[k].v) continue;
            if (prevV >= 0 && k - prevV > 1) {
                const cons = u.slice(prevV + 1, k);
                let b = cons[cons.length - 1];
                if (cons.length === 1) b = cons[0];
                else if (!keepLiquid && cons.length > 2) {
                    for (let j = 0; j < cons.length - 1; j++)
                        if (HY_ONSETS.indexOf(cons.slice(j).map(c => c.ch).join('')) >= 0) { b = cons[j]; break; }
                } else if (keepLiquid && /^[lr]$/.test(b.ch) && /^[bcdfgkptv]$/.test(cons[cons.length - 2].ch)) b = cons[cons.length - 2];
                if (b.at >= 2 && run.length - b.at >= 3) pts.push(start + b.at);
            }
            prevV = k;
        }
    }
    return pts.sort((a, b) => a - b);
}
// clue text in a box: largest size (maxPx..minPx) whose word-wrapped lines fit; a word wider than
// the box is hyphenated (explicit line break after the hyphen) when that allows a size at least
// 20 % larger; a hyphen in a word is always a break; Arial-like widths. Result: { size, lines, fits, text } (text with the breaks)
function fitClue(text, w, h, maxPx, minPx) {
    const words = String(text).split(/\s+/).filter(Boolean);
    const layout = (size, hyph) => {
        const fit = t => textWidth(t, size, false) <= w;
        let lines = 0, line = '';
        const out = [];
        for (const wd of words) {
            const t = line ? line + ' ' + wd : wd;
            if (fit(t)) { line = t; out.push(wd); continue; }
            if (fit(wd)) { lines++; line = wd; out.push(wd); continue; }
            const pts = hyphenPoints(wd, HYPH_LANG).filter(p => hyph || wd[p - 1] === '-');
            let pos = 0, piece = '';
            while (!fit(wd.slice(pos))) {
                let best = -1;
                for (const p of pts) {
                    if (p <= pos) continue;
                    const head = wd.slice(pos, p) + (wd[p - 1] === '-' ? '' : '-');
                    if (fit(line ? line + ' ' + head : head)) best = p; else break;
                }
                if (best < 0) {
                    if (line) { lines++; line = ''; continue; }
                    return null;
                }
                const head = wd.slice(pos, best) + (wd[best - 1] === '-' ? '' : '-');
                piece += head + '\u2028';
                lines++; line = ''; pos = best;
            }
            line = wd.slice(pos);
            out.push(piece + line);
        }
        return { lines: lines + 1, text: out.join(' ') };
    };
    const fitsH = (n, size) => (n - 1) * size * 1.2 + size * 0.95 <= h;
    let plain = null, hyph = null;
    for (let size = maxPx; size >= minPx; size *= 0.95) {
        if (!hyph) { const r = layout(size, true); if (r && fitsH(r.lines, size)) hyph = { size, lines: r.lines, fits: true, text: r.text }; }
        const r = layout(size, false);
        if (r && fitsH(r.lines, size)) { plain = { size, lines: r.lines, fits: true, text: r.text }; break; }
    }
    if (plain && (!hyph || plain.size * 1.2 >= hyph.size)) return plain;
    if (hyph) return hyph;
    const r = layout(minPx, true) || layout(minPx, false);
    return { size: minPx, lines: r ? r.lines : Math.ceil(textWidth(text, minPx, false) / w), fits: false, text: r ? r.text : String(text) };
}
function boxesNode(doc, list, fillRGB, strokeRGB, weight, name) {
    const fill = fillRGB ? solid(doc, fillRGB) : FillDescriptor.createNone();
    const pen = strokeRGB ? solid(doc, strokeRGB) : FillDescriptor.createNone();
    const lsd = LineStyleDescriptor.create(LineStyle.create({ weight: strokeRGB ? weight : 0, cap: LineCap.Butt, join: LineJoin.Miter }),
        { isScale: true, strokeAlignment: StrokeAlignment.Centre });
    const def = PolyCurveNodeDefinition.create(squares(list), fill, pen, lsd, FillDescriptor.createNone());
    try { def.userDescription = name; } catch (e) { try { def.setUserDescription(name); } catch (e2) { /* ignore */ } }
    return def;
}
function named(def, name) {
    try { def.userDescription = name; } catch (e) { try { def.setUserDescription(name); } catch (e2) { /* ignore */ } }
    return def;
}

// ---------------------------------------------------------------------
//  LAYOUT – plans all parts of the puzzle page (and the solution page)
//  Result: { groups: [{ name, parts: [def] }], solGroups, info }
// ---------------------------------------------------------------------
const STYLES = {
    title: 'Crossword Title', number: 'Crossword Number', heading: 'Crossword Heading',
    clue: 'Crossword Clue', solNumber: 'Crossword Solution Number', solLabel: 'Crossword Solution Label',
    letter: 'Crossword Letter', solWord: 'Crossword Solution Word', clueBox: 'Crossword Clue Box',
    searchLetter: 'Crossword Search Letter', wordList: 'Crossword Word List',
    codeHint: 'Crossword Code Hint', alphabet: 'Crossword Alphabet'
};

function estimateLines(text, widthPx, sizePx) {
    const perLine = Math.max(8, Math.floor(widthPx / (sizePx * 0.5)));
    return Math.max(1, Math.ceil(text.length / perLine));
}

// preview: live preview of the puzzle page; with "Show the solution in the preview" the
// area for the puzzle: the page minus the margins; on a wide page at most maxWidthMm wide and
// centred (0.9.7, e.g. 16:9 pages), 0 = the whole width
function contentBox(page, v, mm) {
    const margin = v.marginMm * mm;
    const box = { x: page.x + margin, y: page.y + margin, w: page.w - 2 * margin, h: page.h - 2 * margin };
    const max = num(v.maxWidthMm, 0) * mm;
    if (max > 0 && box.w > max) { box.x += (box.w - max) / 2; box.w = max; }
    return box;
}
// puzzle page shows the answers (word search: marked words, grey filler; others: grey letters)
function plan(doc, v, T, puzzle, page, solPage, preview) {
    COLOUR_MODE = num(v.colourMode, 0);
    setPalette(v);
    HYPH_LANG = (typeof LANGS !== 'undefined' && LANGS[num(v.language, 0)]) || 'en';
    const show = !!(preview && v.previewSolution);
    const r = puzzle.search ? planSearch(doc, v, T, puzzle, page, solPage, show)
        : puzzle.codeword ? planCodeword(doc, v, T, puzzle, page, solPage, show)
        : planClassic(doc, v, T, puzzle, page, solPage, show);
    // optional page background: one filled rectangle at the very back of each page
    if (v.pageBg) {
        const bg = p => ({ name: T.layer.background, parts: [boxesNode(doc, [{ x: p.x, y: p.y, w: p.w, h: p.h }], PAL.bg, null, 0, T.layer.background)] });
        r.groups.unshift(bg(page));
        if (r.solGroups && solPage) r.solGroups.unshift(bg(solPage));
    }
    r.info.unit = num(v.unit, 0);
    return r;
}

// grid and list/clues share the free height (0.9.15). plan(size) gives { listH, ... } for a type
// size. share 0 = automatic: the type gets smaller (down to minPt) until the grid comes close to
// the size it could reach with the smallest type. share 30–80: the grid gets that part of the free
// height and the type the largest size that fits in the rest. The result has cell (not yet limited
// to 3 mm), size and smallest (the plan with the smallest type, for the fit estimate).
function fitLayout(maxPt, minPt, free, rows, target, share, plan) {
    const plans = [];
    for (let s = maxPt; s >= minPt - 1e-6; s -= 0.5) {
        const p = plan(s);
        p.size = s;
        p.cell = Math.min(target, (free - p.listH) / rows);
        plans.push(p);
    }
    const smallest = plans[plans.length - 1];
    let p;
    if (share > 0) {
        const cell = Math.min(target, free * Math.max(30, Math.min(80, share)) / 100 / rows);
        p = Object.assign({}, plans.find(q => q.listH <= free - cell * rows + 1) || smallest, { cell });
    } else {
        const best = Math.max(...plans.map(q => q.cell));
        p = plans.find(q => q.cell >= best * 0.85) || smallest;
    }
    p.smallest = smallest;
    return p;
}

// traffic light for the result text: 'ok', 'tight' (small type or boxes) or 'full' (does not fit
// with readable boxes); for 'full' an estimate of how many words fit and a page size that would do
// format indices from small to large: metric units A5, A4; inch the book sizes and Letter (0.11)
const BOOK_SIZES = [[1, 0], [1, 0], [4, 5, 6, 2]];
function fitStatus(o) {
    const { mm, C, free, rows, cols, fit, cell, readMin, maxPt, overflow, tooBig, words, v } = o;
    let status = 'ok';
    if (fit.size < maxPt - 1.5 || cell < readMin + mm) status = 'tight';
    if (overflow || tooBig || cell < readMin - 0.01 * mm) status = 'full';
    const r = { status, pt: fit.size, cellMm: cell / mm };
    if (status === 'full') {
        // room needed with readable boxes and the smallest type: height against the free height,
        // width of the grid against the content width (a wide grid needs a wider page)
        const rH = Math.max(1, (rows * readMin + fit.smallest.listH) / Math.max(1, free));
        const needW = cols * readMin;
        const ratio = Math.max(1.05, rH * Math.max(1, needW / Math.max(1, C.w)));
        r.words = Math.max(2, Math.floor(words / ratio));
        const m = 2 * num(v.marginMm, 0);
        r.page = (BOOK_SIZES[num(v.unit, 0)] || BOOK_SIZES[0]).find(i => {
            const f = PAGE_FORMATS[i];
            return (f[0] - m) * mm >= needW && (f[1] - m) * mm >= C.h * rH;
        });
        if (r.page === undefined) r.page = -1;
    }
    return r;
}

function planClassic(doc, v, T, puzzle, page, solPage, show) {
    const mm = mmToPx(doc), pt = doc.dpi / 72;
    const margin = v.marginMm * mm;
    const C = contentBox(page, v, mm);
    const fam = v.font;
    const black = PAL.line, shade = hexToRGB(v.shade);
    const line = v.lineWidth * pt;
    let y = C.y;
    const groups = [];

    // title
    const space = Math.min(8 * mm, C.h * 0.05);       // gaps shrink on small pages
    if (v.title.trim()) {
        const t = titleText(doc, v.title.trim(), C.x, y, 20 * pt, C.w, STYLES.title, fam);
        groups.push({ name: T.layer.title, parts: [named(t.def, T.layer.title)] });
        y += t.h + space;
    }

    // clue texts: estimate their height first, the grid gets the rest
    const gap = Math.min(6 * mm, C.w * 0.04);
    const colW = (C.w - gap) / 2;
    const sw = !!puzzle.swedish;                       // Swedish: clues in the grid, no clue lists
    const hasSol = !!(puzzle.solution && puzzle.solution.cells.length);
    const reserveSol = hasSol ? 14 * mm + space : 0;
    const maxCell = (sw ? v.cellSwMm : v.cellMm) * mm;
    const target = Math.min(maxCell, C.w / puzzle.cols);
    // clue type 9 pt, on small pages down to 7 pt, so that grid and clues share the page
    const free = C.y + C.h - y - space;
    const fit = fitLayout(9, sw ? 9 : 7, free, puzzle.rows, target, sw ? 0 : num(v.gridShare, 0), size => {
        const clueSize = size * pt, headSize = size * 11 / 9 * pt, indent = Math.min(7 * mm, size * 0.78 * mm);
        // a missing clue shows '?' (never the answer); the result text lists these words
        const clueParas = list => list.map(w => ({ text: w.num + '\t' + (w.clue || '?'), style: STYLES.clue, size: clueSize, indent }));
        const across = [{ text: T.across, style: STYLES.heading, size: headSize, bold: true }].concat(clueParas(puzzle.across));
        const down = [{ text: T.down, style: STYLES.heading, size: headSize, bold: true }].concat(clueParas(puzzle.down));
        const linesOf = paras => paras.reduce((s, p) => s + estimateLines(p.text, colW - (p.indent || 0), p.size) * p.size * 1.25, 0);
        const cluesH = sw ? 0 : Math.max(linesOf(across), linesOf(down)) + 4 * mm;
        return { listH: cluesH + reserveSol, across, down, cluesH };
    });
    const { across, down, cluesH } = fit;
    // letters are written into the boxes: with very many clues the grid keeps at least 5 mm
    // (or 35 % of the page height) and the clues may run over (warning in the result)
    const cell = num(v.gridShare, 0) > 0 && !sw ? Math.max(3 * mm, fit.cell)
        : Math.max(3 * mm, fit.cell, Math.min(target, 5 * mm, C.h * 0.35 / puzzle.rows));
    const gw = cell * puzzle.cols, gh = cell * puzzle.rows;
    const gx = C.x + (C.w - gw) / 2, gy = y;
    // boxes have a minimum size of 3 mm: a very long word can make the grid bigger than the page
    const tooBig = gw > C.w + 1 || gy + gh > C.y + C.h + 1;

    const longClues = [];
    const clueRGB = hexToRGB(v.clueShade);
    const gridParts = sw ? swGridDefs(doc, puzzle, gx, gy, cell, fam, line, black, shade, clueRGB, hasSol, show ? 'preview' : false, T, longClues)
        : gridDefs(doc, puzzle, gx, gy, cell, fam, line, black, shade, hasSol, show ? 'preview' : false, T);
    groups.push({ name: T.layer.grid, parts: gridParts });
    y = gy + gh + Math.min(6 * mm, space);

    // solution word boxes
    if (hasSol) {
        const n = puzzle.solution.cells.length;
        const labelSize = 10 * pt, labelW = textWidth(T.solutionLabel, labelSize, true) + 4 * mm;
        const sc = Math.min(Math.max(cell, 5 * mm), 9 * mm, (C.w - labelW) / n);   // stays writable on small grids
        const parts = [];
        const label = named(artText(doc, T.solutionLabel, C.x, y + sc / 2 + labelSize * CAP / 2, labelSize, 'l', STYLES.solLabel, fam, true), T.solutionLabel);
        const bx = C.x + labelW;
        const boxes = [];
        for (let i = 0; i < n; i++) boxes.push({ x: bx + i * sc, y, w: sc, h: sc });
        parts.push(named(boxesNode(doc, boxes, shade, black, line, T.layer.boxes), T.layer.boxes));
        for (let i = 0; i < n; i++) {
            const s = sc * 0.26;
            parts.push(named(cellText(doc, String(i + 1), boxes[i].x, y + sc - sc * 0.08 - s * CAP, sc - sc * 0.07, s, 'r', STYLES.solNumber, fam, false), String(i + 1)));
        }
        // preview with the solution (0.13): the word in grey; a letter no word holds as a black '?'
        if (show) for (let i = 0; i < n; i++) {
            const c = puzzle.solution.cells[i], ls = sc * 0.58, ok = c.x >= 0;
            parts.push(named(cellText(doc, ok ? c.ch : '?', boxes[i].x, y + sc * 0.55 - ls * CAP / 2, sc, ls, 'c', STYLES.letter, fam, true,
                null, ok ? PAL.dim : null), ok ? c.ch : '?'));
        }
        parts.push(label);
        groups.push({ name: T.layer.solution, parts });
        y += sc + space;
    }

    // clues
    const ch = Math.max(20 * mm, C.y + C.h - y);
    // only directions that have words (both columns stay where they are)
    const clueFrames = [];
    if (puzzle.across.length) clueFrames.push(named(frameText(doc, { x: C.x, y, w: colW, h: ch }, across, fam, mm), T.across));
    if (puzzle.down.length) clueFrames.push(named(frameText(doc, { x: C.x + (puzzle.across.length ? colW + gap : 0), y, w: colW, h: ch }, down, fam, mm), T.down));
    if (!sw) groups.push({ name: T.layer.clues, parts: clueFrames });
    const overflow = !sw && cluesH > ch + 2 * mm;

    // solution page
    let solGroups = null;
    if (solPage) {
        const S = contentBox(solPage, v, mm);
        let sy = S.y;
        const parts = [];
        const head = titleText(doc, (v.title.trim() ? v.title.trim() + ' – ' : '') + T.solutionTitle, S.x, sy, 16 * pt, S.w, STYLES.title, fam);
        parts.push(named(head.def, T.solutionTitle));
        sy += head.h + Math.min(8 * mm, S.h * 0.05);
        const sCell = Math.max(3 * mm, Math.min(maxCell, S.w / puzzle.cols, (S.h - (sy - S.y) - 20 * mm) / puzzle.rows));
        const sx = S.x + (S.w - sCell * puzzle.cols) / 2;
        const sg = sw ? swGridDefs(doc, puzzle, sx, sy, sCell, fam, line, black, shade, clueRGB, hasSol, true, T, null)
            : gridDefs(doc, puzzle, sx, sy, sCell, fam, line, black, shade, hasSol, true, T);
        sy += sCell * puzzle.rows + Math.min(8 * mm, S.h * 0.05);
        if (hasSol) {
            const text = T.solutionLabel + ' ' + puzzle.solution.word, ws = fitSize(text, 12 * pt, S.w, true);
            parts.push(named(artText(doc, text, S.x, sy + ws * CAP, ws, 'l', STYLES.solWord, fam, true), T.solutionLabel));
        }
        solGroups = [{ name: T.layer.solutionGrid, parts: sg }, { name: T.layer.solutionText, parts }];
    }
    const fitInfo = sw ? null : fitStatus({ mm, C, free, rows: puzzle.rows, cols: puzzle.cols, fit, cell, readMin: 5 * mm, maxPt: 9, overflow, tooBig,
        words: puzzle.across.length + puzzle.down.length, v });
    return { groups, solGroups, info: { cellMm: cell / mm, overflow, tooBig, longClues, cmyk: isCMYK(doc), auto: COLOUR_MODE === 0, fit: fitInfo } };
}

// word search: title, letter grid, word list in columns; solution page with the words marked
function planSearch(doc, v, T, puzzle, page, solPage, show) {
    const mm = mmToPx(doc), pt = doc.dpi / 72;
    const margin = v.marginMm * mm;
    const C = contentBox(page, v, mm);
    const fam = v.font, black = PAL.line, line = v.lineWidth * pt;
    let y = C.y;
    const groups = [];
    const space = Math.min(8 * mm, C.h * 0.05);       // gaps shrink on small pages
    if (v.title.trim()) {
        const t = titleText(doc, v.title.trim(), C.x, y, 20 * pt, C.w, STYLES.title, fam);
        groups.push({ name: T.layer.title, parts: [named(t.def, T.layer.title)] });
        y += t.h + space;
    }
    // word list in as many columns as fit, alphabetical (localeCompare throws an ICU error
    // in Affinity 3.3.1, so compare the grid spelling)
    const list = puzzle.words.map(w => ({ t: String(w.raw).toUpperCase(), k: CORE.normalize(w.raw, 'ae') }))
        .sort((a, b) => a.k < b.k ? -1 : a.k > b.k ? 1 : 0).map(o => o.t);
    // solution word: hint line and one box per letter (gaps between the words) below the list
    const ss = puzzle.searchSol && puzzle.searchSol.ok ? puzzle.searchSol : null;
    const solWords = ss ? ss.raw.split(/\s+/).map(w => CORE.normalize(w, umlautMode(v)).length).filter(Boolean) : [];
    const sc = ss ? Math.min(8 * mm, Math.max(5 * mm, C.h * 0.06), C.w / (ss.word.length + (solWords.length - 1) * 0.6)) : 0;
    const target = Math.min(v.cellMm * mm, C.w / puzzle.cols);
    // list type 10 pt in up to 4 columns, on small pages down to 7 pt in up to 6 columns,
    // so that grid, list and solution word share the page (smaller type helps nobody)
    const free = C.y + C.h - y - space;
    const fit = fitLayout(10, 7, free, puzzle.rows, target, num(v.gridShare, 0), size => {
        const ws = size * pt, hs = size * 1.1 * pt, colGap = Math.min(6 * mm, size * 0.6 * mm);
        const widest = Math.max(...list.map(s => textWidth(s, ws, false))) * 1.1;   // the estimate runs a bit short
        const ncol = Math.max(1, Math.min(size >= 10 ? 4 : 6, Math.floor((C.w + colGap) / (widest + colGap))));
        const perCol = Math.ceil(list.length / ncol);
        const listH = hs * 1.6 + perCol * ws * 1.25 + 4 * mm;
        const hintH = ss ? (wrapLines(T.searchSolHint, C.w * 0.95, hs, true) - 1) * hs * 1.2 + hs * CAP : 0;
        const solH = ss ? hintH + hs * 0.9 + sc + Math.min(6 * mm, space) : 0;
        return { listH: listH + solH, ws, hs, colGap, ncol, perCol };
    });
    const { ws, hs, colGap, ncol, perCol } = fit;
    const cell = Math.max(3 * mm, fit.cell);
    const gx = C.x + (C.w - cell * puzzle.cols) / 2;
    const tooBig = cell * puzzle.cols > C.w + 1 || y + cell * puzzle.rows > C.y + C.h + 1;
    groups.push({ name: T.layer.grid, parts: searchGridDefs(doc, v, puzzle, gx, y, cell, fam, line, show, T) });
    y += cell * puzzle.rows + space;
    // list
    const listParts = [named(artText(doc, T.findWords, C.x, y + hs * CAP, hs, 'l', STYLES.heading, fam, true), T.findWords)];
    const ly = y + hs * 1.6, colW = (C.w - colGap * (ncol - 1)) / ncol;
    const lh = ss ? perCol * ws * 1.25 + 2 * mm : Math.max(10 * mm, C.y + C.h - ly);
    for (let i = 0; i < ncol; i++) {
        const words = list.slice(i * perCol, (i + 1) * perCol);
        if (!words.length) continue;
        listParts.push(named(frameText(doc, { x: C.x + i * (colW + colGap), y: ly, w: colW, h: lh },
            words.map(t => ({ text: t, style: STYLES.wordList, size: ws })), fam, mm), T.layer.words + ' ' + (i + 1)));
    }
    groups.push({ name: T.layer.words, parts: listParts });
    let overflow = ly + perCol * ws * 1.25 > C.y + C.h + 2 * mm ? 'list' : false;
    if (ss) {
        let sy = ly + perCol * ws * 1.25 + Math.min(6 * mm, space);
        const h = hintText(doc, T.searchSolHint, C.x, sy, C.w, hs, STYLES.solLabel, fam, true);
        const parts = [named(h.def, T.solutionLabel)];
        sy += h.h + hs * 0.9;
        const boxes = [];
        let bx = C.x;
        solWords.forEach(n => { for (let i = 0; i < n; i++, bx += sc) boxes.push({ x: bx, y: sy, w: sc, h: sc }); bx += sc * 0.6; });
        parts.push(named(boxesNode(doc, boxes, hexToRGB(v.shade), black, line, T.layer.boxes), T.layer.boxes));
        groups.push({ name: T.layer.solution, parts });
        overflow = overflow || (sy + sc > C.y + C.h + 2 * mm ? 'list' : false);
    }
    let solGroups = null;
    if (solPage) {
        const S = contentBox(solPage, v, mm);
        let sy = S.y;
        const head = titleText(doc, (v.title.trim() ? v.title.trim() + ' – ' : '') + T.solutionTitle, S.x, sy, 16 * pt, S.w, STYLES.title, fam);
        const parts = [named(head.def, T.solutionTitle)];
        sy += head.h + Math.min(8 * mm, S.h * 0.05);
        const sCell = Math.max(3 * mm, Math.min(v.cellMm * mm, S.w / puzzle.cols, (S.h - (sy - S.y) - (ss ? 15 * mm : 0)) / puzzle.rows));
        const sx = S.x + (S.w - sCell * puzzle.cols) / 2;
        if (ss) {
            const text = T.solutionLabel + ' ' + ss.raw.toUpperCase(), ws2 = fitSize(text, 12 * pt, S.w, true), wy = sy + sCell * puzzle.rows + Math.min(8 * mm, S.h * 0.05);
            parts.push(named(artText(doc, text, S.x, wy + ws2 * CAP, ws2, 'l', STYLES.solWord, fam, true), T.solutionLabel));
        }
        solGroups = [{ name: T.layer.solutionGrid, parts: searchGridDefs(doc, v, puzzle, sx, sy, sCell, fam, line, true, T) },
            { name: T.layer.solutionText, parts }];
    }
    const fitInfo = fitStatus({ mm, C, free, rows: puzzle.rows, cols: puzzle.cols, fit, cell, readMin: 4 * mm, maxPt: 10, overflow, tooBig, words: list.length, v });
    return { groups, solGroups, info: { cellMm: cell / mm, overflow, tooBig, longClues: [], cmyk: isCMYK(doc), auto: COLOUR_MODE === 0, fit: fitInfo } };
}

// codeword: title, hint, grid with numbers (given letters filled in), key 1..N, alphabet;
// solution page: grid and key with all letters
function planCodeword(doc, v, T, puzzle, page, solPage, show) {
    const mm = mmToPx(doc), pt = doc.dpi / 72;
    const margin = v.marginMm * mm;
    const fam = v.font, black = PAL.line, line = v.lineWidth * pt;
    const n = puzzle.code.letters.length;
    // alphabet to cross off: A–Z plus other letters of the puzzle (Ñ after N as in Spanish, umlauts at the end)
    const extra = puzzle.code.letters.filter(ch => !/[A-Z]/.test(ch)).sort();
    const alphabet = 'ABCDEFGHIJKLMN'.split('').concat(extra.filter(ch => ch === 'Ñ'), 'OPQRSTUVWXYZ'.split(''), extra.filter(ch => ch !== 'Ñ'));
    function pagePlan(P, solution, show) {
        const C = contentBox(P, v, mm);
        let y = C.y;
        const head = [];
        const title = solution ? (v.title.trim() ? v.title.trim() + ' – ' : '') + T.solutionTitle : v.title.trim();
        if (title) {
            const t = titleText(doc, title, C.x, y, (solution ? 16 : 20) * pt, C.w, STYLES.title, fam);
            head.push(named(t.def, solution ? T.solutionTitle : T.layer.title));
            y += t.h + (solution ? 8 : 5) * mm;
        }
        if (!solution) {
            const h = hintText(doc, T.codeHint, C.x, y, C.w, 10 * pt, STYLES.codeHint, fam, false);
            head.push(named(h.def, T.codeHint));
            y += h.h + 6 * mm;
        }
        // key: up to 13 boxes per row; alphabet line below (puzzle page only)
        const perRow = Math.min(n, 13);
        const keyRows = Math.ceil(n / perRow);
        const kc = Math.min(9 * mm, C.w / perRow);
        const as = 10 * pt;
        const keyH = keyRows * kc + 6 * mm + (solution ? 0 : as * 2 + 4 * mm);
        const gridMaxH = Math.max(C.h * 0.35, C.y + C.h - y - keyH - 8 * mm);
        const cell = Math.max(3 * mm, Math.min(v.cellMm * mm, C.w / puzzle.cols, gridMaxH / puzzle.rows));
        const gx = C.x + (C.w - cell * puzzle.cols) / 2;
        const tooBig = cell * puzzle.cols > C.w + 1 || y + cell * puzzle.rows > C.y + C.h + 1;
        const grid = codeGridDefs(doc, puzzle, gx, y, cell, fam, line, black, solution || (show ? 'preview' : false), T);
        y += cell * puzzle.rows + 8 * mm;
        const key = [];
        const boxes = [];
        const kx = C.x + (C.w - perRow * kc) / 2;
        for (let i = 0; i < n; i++) boxes.push({ x: kx + (i % perRow) * kc, y: y + Math.floor(i / perRow) * kc, w: kc, h: kc });
        key.push(boxesNode(doc, boxes, PAL.box, black, line, T.layer.keyBoxes));
        const ns = kc * 0.26, ls = kc * 0.52;
        puzzle.code.letters.forEach((ch, i) => {
            const b = boxes[i];
            key.push(named(cellText(doc, String(i + 1), b.x + kc * 0.07, b.y + kc * 0.07, kc * 0.86, ns, 'l', STYLES.number, fam, false), String(i + 1)));
            if (solution || puzzle.code.given.indexOf(ch) >= 0)
                key.push(named(cellText(doc, ch, b.x, b.y + kc * 0.6 - ls * CAP / 2, kc, ls, 'c', STYLES.letter, fam, true), ch));
        });
        y += keyRows * kc + 6 * mm;
        if (!solution) {
            // alphabet to cross off; given letters grey
            const aw = Math.min(6 * mm, C.w / alphabet.length);
            const ax = C.x + (C.w - aw * alphabet.length) / 2;
            alphabet.forEach((ch, i) => key.push(named(cellText(doc, ch, ax + i * aw, y, aw, as, 'c', STYLES.alphabet, fam, false, null,
                puzzle.code.given.indexOf(ch) >= 0 ? PAL.dim : null), ch)));
        }
        return { head, grid, key, cell, tooBig };
    }
    const p = pagePlan(page, false, show);
    const groups = [];
    if (p.head.length) groups.push({ name: T.layer.title, parts: p.head });
    groups.push({ name: T.layer.grid, parts: p.grid });
    groups.push({ name: T.layer.key, parts: p.key });
    let solGroups = null;
    if (solPage) {
        const s = pagePlan(solPage, true);
        solGroups = [{ name: T.layer.solutionGrid, parts: s.grid }, { name: T.layer.key, parts: s.key }, { name: T.layer.solutionText, parts: s.head }];
    }
    return { groups, solGroups, info: { cellMm: p.cell / mm, overflow: false, tooBig: p.tooBig, longClues: [], cmyk: isCMYK(doc), auto: COLOUR_MODE === 0, code: { n, given: puzzle.code.given.length } } };
}

// codeword grid: boxes, a number in every box, given letters (all letters on the solution page)
function codeGridDefs(doc, puzzle, gx, gy, cell, fam, line, black, solution, T) {
    const cells = [], parts = [];
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++)
        if (puzzle.grid[y][x]) cells.push({ x: gx + x * cell, y: gy + y * cell, w: cell, h: cell });
    parts.push(boxesNode(doc, cells, PAL.box, black, line, T.layer.cells));
    const ns = cell * 0.26, ls = cell * 0.52;
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++) {
        const c = puzzle.grid[y][x];
        if (!c) continue;
        const cx = gx + x * cell, cy = gy + y * cell;
        parts.push(named(cellText(doc, String(c.code), cx + cell * 0.07, cy + cell * 0.07, cell * 0.86, ns, 'l', STYLES.number, fam, false), String(c.code)));
        if (solution || c.given) parts.push(named(cellText(doc, c.ch, cx, cy + cell * 0.6 - ls * CAP / 2, cell, ls, 'c', STYLES.letter, fam, true,
            null, solution === 'preview' && !c.given ? PAL.dim : null), c.ch));
    }
    return parts;
}

// selected shape for the word search (0.11): the selected curves, shapes or texts are sampled on a
// 48 × 48 raster over their common box -> 'w:h:aspect:base64' (see CORE.figureOf)
const FIGURE_RES = 48;
function figureParts(node, out) {
    let ppc = null;
    try { ppc = node.curvesInterface && node.curvesInterface.polyPolyCurves; } catch (e) { ppc = null; }
    if (ppc) { out.push({ node, ppc }); return; }
    let kids = [];
    try { kids = node.children ? [...node.children] : []; } catch (e) { kids = []; }
    for (const k of kids) figureParts(k, out);
}
function captureFigure(doc) {
    const parts = [];
    try { for (const n of doc.selection.nodes.toArray()) figureParts(n, parts); } catch (e) { return ''; }
    if (!parts.length) return '';
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    // 0.14: box and transform read once per part; a point is only tested against the parts whose
    // box holds it (a selected group with many parts made the start slow)
    for (const p of parts) {
        const b = p.box = p.node.getSpreadBaseBox(false);
        try { p.tf = p.node.spreadToBaseTransform; } catch (e) { p.tf = null; }
        x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height);
    }
    const w = x1 - x0, h = y1 - y0;
    if (!(w > 0 && h > 0)) return '';
    let bits = '', any = 0;
    for (let j = 0; j < FIGURE_RES; j++) for (let i = 0; i < FIGURE_RES; i++) {
        const pt = new Point(x0 + (i + 0.5) * w / FIGURE_RES, y0 + (j + 0.5) * h / FIGURE_RES);
        let hit = false;
        for (const p of parts) {
            const b = p.box;
            if (!p.tf || pt.x < b.x || pt.y < b.y || pt.x > b.x + b.width || pt.y > b.y + b.height) continue;
            try { if (p.ppc.containsPoint(p.tf.applyToPoint(pt))) { hit = true; break; } } catch (e) { /* skip */ }
        }
        bits += hit ? '1' : '0';
        any += hit;
    }
    if (any < FIGURE_RES) return '';
    const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    let b64 = '';
    for (let i = 0; i < bits.length; i += 6) b64 += chars[parseInt(bits.slice(i, i + 6).padEnd(6, '0'), 2)];
    return FIGURE_RES + ':' + FIGURE_RES + ':' + (w / h).toFixed(3) + ':' + b64;
}

// outline of a word search shape: closed loops along the edges between boxes inside and outside
// the shape (inside on the right when walking), corners only where the direction changes
function outlineLoops(puzzle) {
    const inside = (x, y) => x >= 0 && y >= 0 && x < puzzle.cols && y < puzzle.rows && !puzzle.grid[y][x].out;
    const next = new Map(), key = (x, y) => x + ',' + y;
    const add = (x0, y0, x1, y1) => { const k = key(x0, y0); if (!next.has(k)) next.set(k, []); next.get(k).push([x1, y1]); };
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++) {
        if (!inside(x, y)) continue;
        if (!inside(x, y - 1)) add(x, y, x + 1, y);
        if (!inside(x + 1, y)) add(x + 1, y, x + 1, y + 1);
        if (!inside(x, y + 1)) add(x + 1, y + 1, x, y + 1);
        if (!inside(x - 1, y)) add(x, y + 1, x, y);
    }
    const loops = [];
    for (const [k, list] of next) while (list.length) {
        const [sx, sy] = k.split(',').map(Number), pts = [[sx, sy]];
        let [x, y] = list.pop();
        while (!(x === sx && y === sy)) {
            pts.push([x, y]);
            const l = next.get(key(x, y));
            if (!l || !l.length) break;
            [x, y] = l.pop();
        }
        // drop points in the middle of straight runs
        const n = pts.length;
        loops.push(pts.filter((p, i) => {
            const a = pts[(i + n - 1) % n], b = pts[(i + 1) % n];
            return (p[0] - a[0]) * (b[1] - p[1]) !== (p[1] - a[1]) * (b[0] - p[0]);
        }));
    }
    return loops;
}
function outlineCurve(puzzle, gx, gy, cell) {
    const pc = PolyCurve.create();
    for (const loop of outlineLoops(puzzle)) {
        if (loop.length < 3) continue;
        const cb = CurveBuilder.create().beginXY(gx + loop[0][0] * cell, gy + loop[0][1] * cell);
        for (let i = 1; i < loop.length; i++) cb.lineToXY(gx + loop[i][0] * cell, gy + loop[i][1] * cell);
        cb.close();
        pc.addCurve(cb.createCurve());
    }
    return pc;
}

// word search grid: optional box lines (else only a frame), one text frame per letter;
// solution: a rounded highlight line under every word, other letters grey
function searchGridDefs(doc, v, puzzle, gx, gy, cell, fam, line, solution, T) {
    const black = PAL.line, parts = [];
    // solution page: boxes of the solution word letters shaded
    const solBoxes = [];
    if (solution) for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++)
        if (puzzle.grid[y][x].s) solBoxes.push({ x: gx + x * cell, y: gy + y * cell, w: cell, h: cell });
    if (solBoxes.length) parts.push(boxesNode(doc, solBoxes, hexToRGB(v.shade), null, 0, T.layer.shade));
    if (solution) {
        const pc = PolyCurve.create();
        for (const w of puzzle.words) {
            const L = w.word.length - 1;
            const x0 = gx + (w.x + 0.5) * cell, y0 = gy + (w.y + 0.5) * cell;
            const cb = CurveBuilder.create().beginXY(x0, y0);
            cb.lineToXY(x0 + w.dx * L * cell, y0 + w.dy * L * cell);
            pc.addCurve(cb.createCurve());
        }
        const lsd = LineStyleDescriptor.create(LineStyle.create({ weight: cell * 0.66, cap: LineCap.Round, join: LineJoin.Round }),
            { isScale: true, strokeAlignment: StrokeAlignment.Centre });
        parts.push(named(PolyCurveNodeDefinition.create(pc, FillDescriptor.createNone(), solid(doc, hexToRGB(v.mark || '#FFE680')), lsd, FillDescriptor.createNone()), T.layer.marks));
    }
    if (v.gridLines) {
        const cells = [];
        for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++)
            if (!puzzle.grid[y][x].out) cells.push({ x: gx + x * cell, y: gy + y * cell, w: cell, h: cell });
        parts.push(boxesNode(doc, cells, null, black, line, T.layer.cells));
    } else if (puzzle.figure) {
        // shape (0.11): its outline along the box edges
        const lsd = LineStyleDescriptor.create(LineStyle.create({ weight: line, cap: LineCap.Butt, join: LineJoin.Miter }),
            { isScale: true, strokeAlignment: StrokeAlignment.Centre });
        parts.push(named(PolyCurveNodeDefinition.create(outlineCurve(puzzle, gx, gy, cell), FillDescriptor.createNone(), solid(doc, black), lsd,
            FillDescriptor.createNone()), T.layer.frame));
    } else parts.push(boxesNode(doc, [{ x: gx, y: gy, w: cell * puzzle.cols, h: cell * puzzle.rows }], null, black, line, T.layer.frame));
    // boxes left over next to the solution word (0.12): small dot or light grey, quiet on purpose
    const spare = num(v.spareBoxes, 0), blanks = [];
    if (spare) for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++)
        if (puzzle.grid[y][x].blank) blanks.push({ x: gx + x * cell, y: gy + y * cell, w: cell, h: cell });
    if (blanks.length && spare === 2) {
        const light = PAL.dim.map(c => Math.round(c + (255 - c) * 0.8));
        parts.unshift(boxesNode(doc, blanks, light, null, 0, T.layer.spare));
    } else if (blanks.length) {
        const pc = PolyCurve.create(), r = cell * 0.06, k = r * 0.5523;
        for (const b of blanks) {
            const cx = b.x + cell / 2, cy = b.y + cell / 2;
            const cb = CurveBuilder.create().beginXY(cx + r, cy);
            cb.addBezierXY(cx + r, cy + k, cx + k, cy + r, cx, cy + r);
            cb.addBezierXY(cx - k, cy + r, cx - r, cy + k, cx - r, cy);
            cb.addBezierXY(cx - r, cy - k, cx - k, cy - r, cx, cy - r);
            cb.addBezierXY(cx + k, cy - r, cx + r, cy - k, cx + r, cy);
            cb.close();
            pc.addCurve(cb.createCurve());
        }
        const none = LineStyleDescriptor.create(LineStyle.create({ weight: 0, cap: LineCap.Butt, join: LineJoin.Miter }),
            { isScale: true, strokeAlignment: StrokeAlignment.Centre });
        parts.push(named(PolyCurveNodeDefinition.create(pc, solid(doc, PAL.dim), FillDescriptor.createNone(), none, FillDescriptor.createNone()), T.layer.spare));
    }
    const ls = cell * 0.55;
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++) {
        const c = puzzle.grid[y][x];
        if (c.blank || c.out) continue;
        parts.push(named(cellText(doc, c.ch, gx + x * cell, gy + y * cell + cell * 0.5 - ls * CAP / 2, cell, ls, 'c', STYLES.searchLetter, fam, false,
            null, solution && !c.w && !c.s ? PAL.dim : null), c.ch));
    }
    return parts;
}

// Swedish grid: clue boxes (one or two clues, split in half) with arrows into the first
// letter box; letter boxes; letters true: solution page (letters instead of clue texts and
// arrows), 'preview': clues and grey letters (live preview with the solution)
function swGridDefs(doc, puzzle, gx, gy, cell, fam, line, black, shade, clueRGB, withSol, letters, T, longOut) {
    const pt = doc.dpi / 72;
    const cells = [], shaded = [], clueBoxes = [], arrows = [], texts = [];
    const a = cell * 0.075, inset = line / 2;
    const ns = cell * 0.24, ls = cell * 0.58;
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++) {
        const c = puzzle.grid[y][x];
        if (!c) continue;
        const cx = gx + x * cell, cy = gy + y * cell;
        if (c.clue) {
            const both = c.clue.a && c.clue.d;
            const parts = [];
            if (c.clue.a) parts.push({ w: c.clue.a, r: { x: cx, y: cy, w: cell, h: both ? cell / 2 : cell } });
            if (c.clue.d) parts.push({ w: c.clue.d, r: { x: cx, y: both ? cy + cell / 2 : cy, w: cell, h: both ? cell / 2 : cell } });
            for (const p of parts) {
                clueBoxes.push(p.r);
                if (letters === true) continue;
                const across = !p.w.dir;
                if (across) {
                    const lx = cx + cell + inset, ym = p.r.y + p.r.h / 2;
                    arrows.push([[lx, ym - a], [lx + a * 1.3, ym], [lx, ym + a]]);
                } else {
                    const ty = cy + cell + inset, xm = cx + cell / 2;
                    arrows.push([[xm - a, ty], [xm + a, ty], [xm, ty + a * 1.3]]);
                }
                const text = p.w.clue || '?';
                const pad = cell * 0.05;
                const f = fitClue(text, p.r.w - 2 * pad, p.r.h - 2 * pad, Math.min(9 * pt, cell * 0.2), 4.5 * pt);
                if (!f.fits && longOut) longOut.push(p.w.raw);
                const block = (f.lines - 1) * f.size * 1.2 + f.size * CAP;
                const capTop = Math.max(p.r.y + pad * 0.5, p.r.y + (p.r.h - block) / 2);
                texts.push(named(cellText(doc, f.text, p.r.x + pad, capTop, p.r.w - 2 * pad, f.size, 'c', STYLES.clueBox, fam, false,
                    Math.max(block + f.size * 0.5, p.r.y + p.r.h - capTop)), text));
            }
            continue;
        }
        cells.push({ x: cx, y: cy, w: cell, h: cell });
        if (withSol && c.sol) {
            shaded.push({ x: cx + inset, y: cy + inset, w: cell - 2 * inset, h: cell - 2 * inset });
            texts.push(named(cellText(doc, String(c.sol), cx, cy + cell - cell * 0.08 - ns * CAP, cell * 0.93, ns, 'r', STYLES.solNumber, fam, false), '(' + c.sol + ')'));
        }
        if (letters) texts.push(named(cellText(doc, c.ch, cx, cy + cell * 0.55 - ls * CAP / 2, cell, ls, 'c', STYLES.letter, fam, true,
            null, letters === 'preview' ? PAL.dim : null), c.ch));
    }
    const res = [boxesNode(doc, cells, PAL.box, black, line, T.layer.cells)];
    if (clueBoxes.length) res.push(boxesNode(doc, clueBoxes, clueRGB, black, line, T.layer.clueBoxes));
    if (shaded.length) res.push(boxesNode(doc, shaded, shade, null, 0, T.layer.shade));
    if (arrows.length) res.push(trianglesNode(doc, arrows, black, T.layer.arrows));
    return res.concat(texts);
}

// grid: white cells with frame, shaded solution cells, numbers (and letters on the solution page,
// grey letters for letters === 'preview')
function gridDefs(doc, puzzle, gx, gy, cell, fam, line, black, shade, withSol, letters, T) {
    const cells = [], shaded = [], parts = [];
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++) {
        const c = puzzle.grid[y][x];
        if (!c) continue;
        cells.push({ x: gx + x * cell, y: gy + y * cell, w: cell, h: cell });
        if (withSol && c.sol) {
            const i = line / 2;
            shaded.push({ x: gx + x * cell + i, y: gy + y * cell + i, w: cell - 2 * i, h: cell - 2 * i });
        }
    }
    parts.push(boxesNode(doc, cells, PAL.box, black, line, T.layer.cells));
    if (shaded.length) parts.push(boxesNode(doc, shaded, shade, null, 0, T.layer.shade));
    const ns = cell * 0.28, ss = cell * 0.24, ls = cell * 0.58;
    for (let y = 0; y < puzzle.rows; y++) for (let x = 0; x < puzzle.cols; x++) {
        const c = puzzle.grid[y][x];
        if (!c) continue;
        const cx = gx + x * cell, cy = gy + y * cell;
        if (c.num) parts.push(named(cellText(doc, String(c.num), cx + cell * 0.07, cy + cell * 0.07, cell * 0.86, ns, 'l', STYLES.number, fam, false), String(c.num)));
        if (withSol && c.sol) parts.push(named(cellText(doc, String(c.sol), cx, cy + cell - cell * 0.08 - ss * CAP, cell * 0.93, ss, 'r', STYLES.solNumber, fam, false), '(' + c.sol + ')'));
        if (letters) parts.push(named(cellText(doc, c.ch, cx, cy + cell * 0.58 - ls * CAP / 2, cell, ls, 'c', STYLES.letter, fam, true,
            null, letters === 'preview' ? PAL.dim : null), c.ch));
    }
    return parts;
}

// ---------------------------------------------------------------------
//  COMMANDS
// ---------------------------------------------------------------------
// outer group > sub groups > parts, in one compound (pattern verified in 3.3.1)
function addGroupTree(cb, target, outerName, groups) {
    const ob = AddChildNodesCommandBuilder.create();
    ob.addContainerNode(named(ContainerNodeDefinition.create(), outerName));
    ob.setInsertionTarget(target);
    ob.setInsertionMode(InsertionMode.Inside_AtBack);
    cb.addCommand(ob.createCommand(true));
    groups.filter(g => g.parts.length).forEach((g, i) => {
        const gb = AddChildNodesCommandBuilder.create();
        gb.addContainerNode(named(ContainerNodeDefinition.create(), g.name));
        gb.setInsertionMode(i === 0 ? InsertionMode.Inside_AtBack : InsertionMode.Default);
        cb.addCommand(gb.createCommand(true));
        const pb = AddChildNodesCommandBuilder.create();
        pb.setInsertionMode(InsertionMode.Inside_AtBack);
        for (const p of g.parts) pb.addNode(p);
        cb.addCommand(pb.createCommand(false));
    });
}

function buildCommand(doc, v, T, puzzle, pages, hideNodes, withSolution) {
    const layout = plan(doc, v, T, puzzle, pages.page, withSolution ? pages.sol : null, !withSolution);
    const cb = CompoundCommandBuilder.create();
    // hide the old puzzle (edit mode); commands need the node's spread as the current spread,
    // the preview only hides what is on the puzzle spread
    let cur = doc.currentSpread;
    for (const n of hideNodes || []) {
        const sp = spreadOf(n);
        if (!sp) continue;
        if (!sp.isSameNode(cur)) {
            if (!withSolution) continue;
            cb.addCommand(DocumentCommand.createSetCurrentSpread(sp));
            cur = sp;
        }
        cb.addCommand(DocumentCommand.createSetVisibility(Selection.create(doc, n), false));
    }
    if (!pages.page.spread.isSameNode(cur)) cb.addCommand(DocumentCommand.createSetCurrentSpread(pages.page.spread));
    addGroupTree(cb, pages.page.spread, T.layer.puzzle, layout.groups);
    if (layout.solGroups) {
        const other = !pages.sol.spread.isSameNode(pages.page.spread);
        if (other) cb.addCommand(DocumentCommand.createSetCurrentSpread(pages.sol.spread));
        addGroupTree(cb, pages.sol.spread, T.layer.solutionPage, layout.solGroups);
        if (other) cb.addCommand(DocumentCommand.createSetCurrentSpread(pages.page.spread));
    }
    return { command: cb.createCommand(), info: layout.info };
}

// ---------------------------------------------------------------------
//  TEXT STYLES – Affinity cannot create text styles. Every text carries a fixed
//  paragraph style name; the user creates styles with exactly these names once.
//  "Use my text styles": every text whose style exists gets it (local
//  formatting removed: StyleName '' then the name). A probe text finds the
//  existing styles; its steps are undone right away.
// ---------------------------------------------------------------------
function spreadOf(n) {
    let sp = n;
    while (sp && !sp.isSpreadNode) sp = sp.parent;
    return sp || null;
}
function storyOf(n) { try { return n.storyInterface ? n.storyInterface.story : null; } catch (e) { return null; } }
function signature(st) {
    const ga = st.getGlyphAtts(0);
    let rgb = '', f = '';
    try { rgb = JSON.stringify(ga.brushFill.fill.colour.rgba8); } catch (e) { /* no solid fill */ }
    try { f = ga.font.familyName + '/' + ga.font.traitsName; } catch (e) { /* ignore */ }
    return ga.getDoubleValue(GlyphAttDoubleType.Height).toFixed(3) + '|' + rgb + '|' + f;
}
function existingStyles(doc, spread) {
    const res = new Set();
    // probe text with odd local formatting: '' + style name changes it only if the style exists
    function probe(name) {
        const sb = StoryBuilder.create();
        sb.setToArtisticTextDefaultStyle(doc.dpi, doc.format);
        const ga = sb.glyphAtts;
        ga.setDoubleValue(GlyphAttDoubleType.Height, 33.3);
        ga.brushFill = FillDescriptor.createSolid(RGBA8(1, 2, 3, 255), BlendMode.Normal);
        sb.setGlyphAtts(ga);
        sb.addText('x');
        const b = AddChildNodesCommandBuilder.create();
        b.setInsertionTarget(spread);
        b.setInsertionMode(InsertionMode.Inside_AtBack);
        b.addNode(ArtTextNodeDefinition.createFromStoryBuilder({ x: 0, y: 0 }, sb));
        const cmd = b.createCommand();
        doc.executeCommand(cmd);
        let steps = 1;
        try {
            const n = cmd.newNodes[0];
            const before = signature(storyOf(n));
            for (const s of ['', name]) {
                doc.executeCommand(DocumentCommand.createFormatText(n.selfSelection, StoryDelta.createParagraphString(ParagraphAttStringType.StyleName, s)));
                steps++;
            }
            return signature(storyOf(n)) !== before;
        } finally { while (steps-- > 0) doc.undo(); }
    }
    for (const name of Object.values(STYLES)) {
        try { if (probe(name)) res.add(name); } catch (e) { console.log('Crossword style probe: ' + e); }
    }
    return res;
}
function allTexts(node, out) {
    for (const c of node.children) {
        if (storyOf(c)) out.push(c); else allTexts(c, out);
    }
    return out;
}

// ---------------------------------------------------------------------
//  FIND an existing puzzle (for editing): the selection or its parents carry the tag
// ---------------------------------------------------------------------
function taggedParent(node) {
    let n = node;
    while (n && !n.isSpreadNode) {
        try { if (n.tagInterface && n.tagInterface.hasKey(TAG_KEY)) return n; } catch (e) { /* ignore */ }
        n = n.parent;
    }
    return null;
}
// every puzzle group of the document with its settings: cb(node, settings)
function eachTagged(doc, cb) {
    for (const sp of doc.spreads) (function walk(n) {
        for (const c of n.children) {
            try {
                if (c.tagInterface && c.tagInterface.hasKey(TAG_KEY)) {
                    cb(c, JSON.parse(c.tagInterface.getValueForKey(TAG_KEY)));
                    continue;
                }
            } catch (e) { /* ignore */ }
            try { walk(c); } catch (e) { /* no children */ }
        }
    })(sp);
}
function findAllTagged(doc, id) {
    const res = [];
    eachTagged(doc, (n, s) => { if (s.id === id) res.push(n); });
    return res;
}
// settings of the newest puzzle in the document (a new puzzle starts with them; time since 0.9)
function newestSettings(doc) {
    let best = null;
    eachTagged(doc, (n, s) => { if (!best || (s.time || 0) >= (best.time || 0)) best = s; });
    return best;
}
// ---------------------------------------------------------------------
//  TEXTS – add another language by copying the 'en' block (and LANGS)
// ---------------------------------------------------------------------
const LANGS = ['en', 'de', 'fr', 'es'];
const LANG_NAMES = ['English', 'Deutsch', 'Français', 'Español'];
const TEXT = {
    en: {
        title: 'Crossword Generator',
        language: 'Language',
        tabs: ['Info', 'Words', 'Puzzle', 'Layout', 'Colours', 'Styles'],
        gInfo: 'About this script',
        info: 'Builds a finished crossword from your own words and clues.\n'
            + 'Templates: Classic, With solution word, Swedish style\n(clues in the grid), Word search, Codeword.\n\n'
            + '1. Insert an empty page and go to it\n    (scripts cannot add pages).\n'
            + '2. Words: one entry per line, WORD = clue.\n'
            + '3. Puzzle: title, template, solution word, other layout.\n'
            + '4. Layout: output, solution page, box size, font.\n'
            + '5. Colours: colour model and all colours, page background.\n'
            + '6. Styles: paragraph style names for your own text styles, settings code.\n'
            + '7. OK builds the puzzle, the solution goes on the next page.\n\n'
            + 'Edit: select the puzzle and run the script again.\n'
            + 'Letters, numbers and clue boxes are text frames.',
        gWords: 'Words and clues',
        wordsHelp: 'One entry per line:  WORD = clue\n(also  WORD ; clue  or  WORD : clue)\nWord search and codeword: clues are not needed.',
        umlauts: 'Umlauts',
        umlautItems: ['Ä → AE, Ö → OE, Ü → UE', 'Ä, Ö, Ü in one box', 'Ä → A, Ö → O, Ü → U (e.g. Spanish)'],
        gPuzzle: 'Puzzle',
        puzzleTitle: 'Title',
        template: 'Template',
        templateItems: ['Classic', 'With solution word', 'Swedish style', 'Word search', 'Codeword'],
        solution: 'Solution word',
        solutionSw: 'Solution word (optional)',
        seed: 'Layout no.',
        shuffle: 'New layout',
        directions: 'Directions',
        directionItems: ['→ ↓', '→ ↓ ↘ ↗', 'All 8 (also backwards)'],
        searchSize: 'Grid size (0 = auto)',
        searchShape: 'Grid shape', searchShapeItems: ['Automatic (also rectangular)', 'Square'],
        spareBoxes: 'Spare boxes', spareItems: ['Empty', 'Dot', 'Light grey'], spareTip: 'With a solution word: how the boxes look that are left over (no word, no letter of the solution).',
        figure: 'Shape', figureItems: ['Rectangle', 'Circle', 'Heart', 'Star', 'Hexagon', 'Diamond', 'Selected shape'],
        figureTip: 'The word search fills a shape. Selected shape: select a curve, shape or text in Affinity before starting the script.',
        figureNone: 'No shape was selected: select a curve, shape or text before starting the script (rectangle used).',
        figureSmall: '⚠ Shape hard to see: use more words or a larger grid size.',
        inchShort: 'in', dec: '.',
        gridLines: 'Box lines',
        colourMode: 'Colour model',
        gColours: 'Colours',
        textCol: 'Text',
        lineCol: 'Lines',
        boxCol: 'Boxes',
        dimCol: 'Grey letters',
        pageBg: 'Page background',
        bgCol: 'Background',
        resetColours: 'Default colours',
        colourModeItems: ['Like the document', 'RGB', 'CMYK'],
        colourInfo: (i) => 'Colours: ' + (i.cmyk ? 'CMYK' : 'RGB') + (i.auto ? ' (like the document)' : ''),
        findWords: 'Find these words:',
        searchSolHint: 'The remaining letters, read row by row, give the solution:',
        searchSolInfo: (s) => s.blanks ? 'Solution word: ' + s.blanks + ' boxes are left over (more words = fewer)' : 'Solution word fills all free boxes',
        searchSolSmall: (s) => 'Solution word does not fit: ' + s.word.length + ' letters, but only ' + s.free + ' free boxes – make the grid bigger (0 = auto)',
        searchSolUnplaced: 'Solution word does not fit: not all words fit in the grid – make the grid bigger (0 = auto)',
        given: 'Given letters',
        codeHint: 'Same number = same letter. Find out which letter belongs to each number.',
        codeInfo: (c) => c.n + ' different letters · ' + c.given + ' given',
        gLayout: 'Page',
        output: 'Output',
        outputItems: ['Current page', 'New document'],
        outputEdit: 'Replaces the selected puzzle (old one is hidden).',
        format: 'Page size',
        formatItems: ['A4', 'A5', 'Letter (8.5 × 11 in)', 'Custom size', '5 × 8 in', '6 × 9 in', '8 × 10 in'], pageW: 'Width', pageH: 'Height', unit: 'Units', unitItems: ['mm', 'cm', 'inch'],
        solutionPlace: 'Solution',
        solutionPlaceItems: ['On the next page', 'Beside the page', 'None'],
        cell: 'Max. box size',
        margin: 'Margin',
        gridShare: 'Grid share % (0 = auto)', gridShareTip: 'How much of the free page height the grid gets; the word list or the clues get the rest. 0 = the script decides.',
        fitOk: '✔ Fits the page',
        fitTight: i => '⚠ Tight: list ' + fmt1(i.pt) + ' pt, boxes ' + i.cell,
        fitFull: (i, T) => '✖ Too full for readable boxes. Use about ' + i.words + ' words, or choose ' + (i.page >= 0 ? 'page size ' + T.formatItems[i.page] : 'a bigger page') + ' (or a smaller margin).',
        maxWidth: 'Max. width', maxWidthTip: 'On a wide page the puzzle is at most this wide and centred. 0 = whole page width. The grid only gets wider if Max. box size and the page height allow it.',
        font: 'Font',
        lineWidth: 'Line width (pt)',
        shade: 'Solution boxes',
        clueShade: 'Clue boxes',
        mark: 'Marking (solution)',
        gStyles: 'Text styles',
        codeLabel: 'Settings code: copy it to keep your settings, paste one to use it (words, title and solution word are not part of it).',
        stylesInfo: 'Affinity scripts cannot create text styles. Every text of the puzzle carries a fixed paragraph style name. Create paragraph styles with exactly these names once (Text Styles panel, +¶), and every puzzle can use them.',
        styleList: 'Style names',
        useStyles: 'Use my text styles',
        useStylesTip: 'Texts whose style exists in the document get it (their local formatting is removed). Texts without a style keep the script formatting.',
        styleExplain: {
            title: 'Title', number: 'Box number', heading: 'Across / Down heading', clue: 'Clue',
            solNumber: 'Number of a solution box', solLabel: '"Solution word" label', letter: 'Letter (solution page)',
            solWord: 'Solution word (solution page)', clueBox: 'Clue in a clue box (Swedish style)',
            searchLetter: 'Letter (word search)', wordList: 'Word in the word list',
            codeHint: 'Codeword instruction', alphabet: 'Alphabet (codeword)'
        },
        gResult: 'Result',
        preview: 'Live preview',
        previewSolution: 'Show solution',
        coverage: (c) => 'The words fill ' + c.used + ' of ' + c.total + ' boxes (' + c.pct + ' %)',
        resultText: (r) => r.placed + ' of ' + r.total + ' words placed · ' + r.cols + ' × ' + r.rows + ' boxes · box ' + r.cell,
        notPlaced: 'Not placed: ',
        noClue: 'Without a clue (shows ?): ',
        tooBig: 'The grid is bigger than the page – fewer or shorter words, a smaller margin or a bigger page.',
        dups: 'Entered twice (used once): ',
        twice: 'Also inside other words (can be found twice): ',
        pageBusy: 'The page is not empty – the puzzle lies on top of its content. Insert an empty page first.',
        solMoved: { busy: 'The next page is not empty – the solution goes beside the page.', none: 'There is no next page – the solution goes beside the page.' },
        badLines: 'Lines without a word: ',
        missingFew: (l) => '✖ Solution word incomplete: the words contain too few ' + l + '. Add a word with it or choose another solution word.',
        missingNoWord: (l) => '✖ Solution word incomplete: no word contains ' + l + '. Add a word with it or choose another solution word.',
        missingLayout: (l) => '✖ Solution word incomplete: ' + l + ' is missing in this layout. Try another layout.',
        spreadCrossed: 'Spread out, no crossings: the grid is too full, some words cross.', spread: 'Words', spreadItems: ['Cross often', 'Spread out', 'Spread out, no crossings'], spreadTip: 'Spread out: the words keep away from each other and use the whole grid (good for large grids).',
        overflow: 'The clues may not fit on the page – make the boxes smaller or shorten the clues.',
        overflowList: 'The word list may not fit on the page – make the boxes smaller or use fewer words.',
        longClues: 'Clue too long for its box (shorten it or make the boxes bigger): ',
        noWords: 'Please enter at least two words.',
        previewNew: 'The preview is shown on the current page only. With "New document" the puzzle appears after OK.',
        across: 'Across', down: 'Down',
        solutionLabel: 'Solution word:',
        solutionTitle: 'Solution',
        layer: {
            spare: 'Spare boxes', puzzle: 'Crossword', title: 'Title', grid: 'Grid', cells: 'Boxes', shade: 'Solution boxes',
            boxes: 'Boxes', solution: 'Solution word', clues: 'Clues', clueBoxes: 'Clue boxes', arrows: 'Arrows', words: 'Word list', marks: 'Marked words', frame: 'Frame', key: 'Key', keyBoxes: 'Key boxes', background: 'Background',
            solutionPage: 'Crossword – solution', solutionGrid: 'Solution grid', solutionText: 'Solution text'
        },
        sample: 'CAT = Pet that purrs\nDOG = Man\'s best friend\nELEPHANT = Large animal with a trunk\nGIRAFFE = Animal with a long neck\nPENGUIN = Bird that cannot fly\nZEBRA = Striped horse\nLION = King of the animals\nCROCODILE = Reptile with a big mouth\nBUTTERFLY = Colourful insect\nSQUIRREL = Collects nuts\nMOUSE = Small rodent\nOWL = Night bird\nFOX = Clever animal in the forest\nHEDGEHOG = Has spines\nDOLPHIN = Clever sea mammal',
        sampleTitle: 'Animal crossword',
        noSolution: 'Type a solution word (tab Puzzle), otherwise the puzzle has none.',
        failed: 'Crossword Generator failed: '
    },
    de: {
        title: 'Kreuzworträtsel-Generator',
        language: 'Sprache',
        tabs: ['Info', 'Wörter', 'Rätsel', 'Seite', 'Farben', 'Stile'],
        gInfo: 'Über dieses Skript',
        info: 'Baut aus deinen Wörtern und Hinweisen ein fertiges Kreuzworträtsel.\n'
            + 'Vorlagen: Klassisch, Mit Lösungswort, Schwedenrätsel\n(Fragen im Gitter), Wortsuchrätsel, Codewort.\n\n'
            + '1. Leere Seite einfügen und dorthin wechseln\n    (Skripte können keine Seiten anlegen).\n'
            + '2. Wörter: ein Eintrag pro Zeile, WORT = Hinweis.\n'
            + '3. Rätsel: Titel, Vorlage, Lösungswort, andere Anordnung.\n'
            + '4. Seite: Ausgabe, Lösungsseite, Kästchengröße, Schrift.\n'
            + '5. Farben: Farbmodell und alle Farben, Seitenhintergrund.\n'
            + '6. Stile: Absatzstil-Namen für eigene Textstile, Einstellungs-Code.\n'
            + '7. OK baut das Rätsel, die Lösung kommt auf die nächste Seite.\n\n'
            + 'Bearbeiten: Rätsel auswählen und Skript erneut starten.\n'
            + 'Buchstaben, Nummern und Fragefelder sind Textrahmen.',
        gWords: 'Wörter und Hinweise',
        wordsHelp: 'Ein Eintrag pro Zeile:  WORT = Hinweis\n(auch  WORT ; Hinweis  oder  WORT : Hinweis)\nWortsuchrätsel und Codewort: Hinweise sind nicht nötig.',
        umlauts: 'Umlaute',
        umlautItems: ['Ä → AE, Ö → OE, Ü → UE', 'Ä, Ö, Ü in einem Kästchen', 'Ä → A, Ö → O, Ü → U (z. B. Spanisch)'],
        gPuzzle: 'Rätsel',
        puzzleTitle: 'Titel',
        template: 'Vorlage',
        templateItems: ['Klassisch', 'Mit Lösungswort', 'Schwedenrätsel', 'Wortsuchrätsel', 'Codewort'],
        solution: 'Lösungswort',
        solutionSw: 'Lösungswort (optional)',
        seed: 'Anordnung Nr.',
        shuffle: 'Neu anordnen',
        directions: 'Richtungen',
        directionItems: ['→ ↓', '→ ↓ ↘ ↗', 'Alle 8 (auch rückwärts)'],
        searchSize: 'Rastergröße (0 = automatisch)',
        searchShape: 'Rasterform', searchShapeItems: ['Automatisch (auch rechteckig)', 'Quadratisch'],
        spareBoxes: 'Übrige Kästchen', spareItems: ['Leer', 'Punkt', 'Hellgrau'], spareTip: 'Mit Lösungswort: wie die Kästchen aussehen, die übrig bleiben (kein Wort, kein Buchstabe des Lösungsworts).',
        figure: 'Form', figureItems: ['Rechteck', 'Kreis', 'Herz', 'Stern', 'Sechseck', 'Raute', 'Ausgewählte Form'],
        figureTip: 'Das Wortsuchrätsel füllt eine Form. Ausgewählte Form: vor dem Start des Skripts in Affinity eine Kurve, Form oder einen Text auswählen.',
        figureNone: 'Es war keine Form ausgewählt: vor dem Start eine Kurve, Form oder einen Text auswählen (jetzt Rechteck).',
        figureSmall: '⚠ Form kaum erkennbar: mehr Wörter oder größere Gittergröße.',
        inchShort: 'Zoll', dec: ',',
        gridLines: 'Kästchenlinien',
        colourMode: 'Farbmodell',
        gColours: 'Farben',
        textCol: 'Text',
        lineCol: 'Linien',
        boxCol: 'Kästchen',
        dimCol: 'Graue Buchstaben',
        pageBg: 'Seitenhintergrund',
        bgCol: 'Hintergrund',
        resetColours: 'Standardfarben',
        colourModeItems: ['Wie das Dokument', 'RGB', 'CMYK'],
        colourInfo: (i) => 'Farben: ' + (i.cmyk ? 'CMYK' : 'RGB') + (i.auto ? ' (wie das Dokument)' : ''),
        findWords: 'Finde diese Wörter:',
        searchSolHint: 'Die übrigen Buchstaben ergeben, Zeile für Zeile gelesen, das Lösungswort:',
        searchSolInfo: (s) => s.blanks ? 'Lösungswort: ' + s.blanks + ' Kästchen bleiben übrig (mehr Wörter = weniger)' : 'Lösungswort füllt alle freien Kästchen',
        searchSolSmall: (s) => 'Lösungswort passt nicht: ' + s.word.length + ' Buchstaben, aber nur ' + s.free + ' freie Kästchen – Raster größer stellen (0 = automatisch)',
        searchSolUnplaced: 'Lösungswort passt nicht: Nicht alle Wörter passen ins Raster – Raster größer stellen (0 = automatisch)',
        given: 'Vorgegebene Buchstaben',
        codeHint: 'Gleiche Zahl = gleicher Buchstabe. Finde heraus, welcher Buchstabe zu welcher Zahl gehört.',
        codeInfo: (c) => c.n + ' verschiedene Buchstaben · ' + c.given + ' vorgegeben',
        gLayout: 'Seite',
        output: 'Ausgabe',
        outputItems: ['Aktuelle Seite', 'Neues Dokument'],
        outputEdit: 'Ersetzt das ausgewählte Rätsel (das alte wird ausgeblendet).',
        format: 'Seitenformat',
        formatItems: ['A4', 'A5', 'Letter (8,5 × 11 Zoll)', 'Eigene Größe', '5 × 8 Zoll', '6 × 9 Zoll', '8 × 10 Zoll'], pageW: 'Breite', pageH: 'Höhe', unit: 'Maßeinheit', unitItems: ['mm', 'cm', 'Zoll'],
        solutionPlace: 'Lösung',
        solutionPlaceItems: ['Auf der nächsten Seite', 'Neben der Seite', 'Keine'],
        cell: 'Max. Kästchengröße',
        margin: 'Rand',
        gridShare: 'Gitteranteil % (0 = automatisch)', gridShareTip: 'Wie viel der freien Seitenhöhe das Gitter bekommt; Wortliste oder Hinweise bekommen den Rest. 0 = das Skript entscheidet.',
        fitOk: '✔ Passt auf die Seite',
        fitTight: i => '⚠ Eng: Liste ' + fmt1(i.pt).replace('.', ',') + ' pt, Kästchen ' + i.cell,
        fitFull: (i, T) => '✖ Zu voll für lesbare Kästchen. Nimm etwa ' + i.words + ' Wörter oder ' + (i.page >= 0 ? 'das Seitenformat ' + T.formatItems[i.page] : 'eine größere Seite') + ' (oder weniger Rand).',
        maxWidth: 'Max. Breite', maxWidthTip: 'Auf einer breiten Seite wird das Rätsel höchstens so breit und mittig gesetzt. 0 = ganze Seitenbreite. Das Gitter wird nur breiter, wenn Max. Kästchengröße und Seitenhöhe es zulassen.',
        font: 'Schrift',
        lineWidth: 'Linienstärke (pt)',
        shade: 'Lösungsfelder',
        clueShade: 'Fragefelder',
        mark: 'Markierung (Lösung)',
        gStyles: 'Textstile',
        codeLabel: 'Einstellungs-Code: kopieren zum Aufheben, einfügen zum Übernehmen (Wörter, Titel und Lösungswort gehören nicht dazu).',
        stylesInfo: 'Skripte können in Affinity keine Textstile anlegen. Jeder Text des Rätsels trägt einen festen Absatzstil-Namen. Lege einmal Absatzstile mit genau diesen Namen an (Bedienfeld Textstile, +¶), dann kann jedes Rätsel sie nutzen.',
        styleList: 'Stilnamen',
        useStyles: 'Meine Textstile nutzen',
        useStylesTip: 'Texte, deren Stil im Dokument angelegt ist, bekommen ihn (die direkte Formatierung wird entfernt). Texte ohne Stil behalten die Formatierung des Skripts.',
        styleExplain: {
            title: 'Titel', number: 'Kästchennummer', heading: 'Überschrift Waagerecht / Senkrecht', clue: 'Hinweis',
            solNumber: 'Nummer eines Lösungsfelds', solLabel: 'Beschriftung „Lösungswort“', letter: 'Buchstabe (Lösungsseite)',
            solWord: 'Lösungswort (Lösungsseite)', clueBox: 'Frage im Fragefeld (Schwedenrätsel)',
            searchLetter: 'Buchstabe (Wortsuchrätsel)', wordList: 'Wort in der Wortliste',
            codeHint: 'Anleitung (Codewort)', alphabet: 'Alphabet (Codewort)'
        },
        gResult: 'Ergebnis',
        preview: 'Live-Vorschau',
        previewSolution: 'Lösung zeigen',
        coverage: (c) => 'Die Wörter belegen ' + c.used + ' von ' + c.total + ' Kästchen (' + c.pct + ' %)',
        resultText: (r) => r.placed + ' von ' + r.total + ' Wörtern platziert · ' + r.cols + ' × ' + r.rows + ' Kästchen · Kästchen ' + r.cell,
        notPlaced: 'Nicht platziert: ',
        noClue: 'Ohne Hinweis (erscheint als ?): ',
        tooBig: 'Das Gitter ist größer als die Seite – weniger oder kürzere Wörter, kleinerer Rand oder größeres Format.',
        dups: 'Doppelt eingegeben (einmal verwendet): ',
        twice: 'Steckt auch in anderen Wörtern (doppelt zu finden): ',
        pageBusy: 'Die Seite ist nicht leer – das Rätsel liegt über ihrem Inhalt. Am besten vorher eine leere Seite einfügen.',
        solMoved: { busy: 'Die nächste Seite ist nicht leer – die Lösung kommt neben die Seite.', none: 'Es gibt keine nächste Seite – die Lösung kommt neben die Seite.' },
        badLines: 'Zeilen ohne Wort: ',
        missingFew: (l) => '✖ Lösungswort unvollständig: zu wenige ' + l + ' in den Wörtern. Ein Wort damit ergänzen oder ein anderes Lösungswort wählen.',
        missingNoWord: (l) => '✖ Lösungswort unvollständig: kein Wort enthält ' + l + '. Ein Wort damit ergänzen oder ein anderes Lösungswort wählen.',
        missingLayout: (l) => '✖ Lösungswort unvollständig: ' + l + ' fehlt in dieser Anordnung. Eine andere Anordnung wählen.',
        spreadCrossed: 'Verteilt, ohne Kreuzungen: Das Gitter ist zu voll, einige Wörter kreuzen sich.', spread: 'Wörter', spreadItems: ['Kreuzen sich oft', 'Verteilt', 'Verteilt, ohne Kreuzungen'], spreadTip: 'Verteilt: Die Wörter halten Abstand voneinander und nutzen das ganze Gitter (gut bei großen Gittern).',
        overflow: 'Die Hinweise passen vielleicht nicht auf die Seite – Kästchen kleiner machen oder Hinweise kürzen.',
        overflowList: 'Die Wortliste passt vielleicht nicht auf die Seite – Kästchen kleiner machen oder weniger Wörter.',
        longClues: 'Frage zu lang für ihr Feld (kürzen oder Kästchen größer machen): ',
        noWords: 'Bitte mindestens zwei Wörter eingeben.',
        previewNew: 'Die Vorschau erscheint nur auf der aktuellen Seite. Bei „Neues Dokument“ kommt das Rätsel nach OK.',
        across: 'Waagerecht', down: 'Senkrecht',
        solutionLabel: 'Lösungswort:',
        solutionTitle: 'Lösung',
        layer: {
            spare: 'Übrige Kästchen', puzzle: 'Kreuzworträtsel', title: 'Titel', grid: 'Gitter', cells: 'Kästchen', shade: 'Lösungsfelder',
            boxes: 'Kästchen', solution: 'Lösungswort', clues: 'Hinweise', clueBoxes: 'Fragefelder', arrows: 'Pfeile', words: 'Wortliste', marks: 'Markierte Wörter', frame: 'Rahmen', key: 'Schlüssel', keyBoxes: 'Schlüsselkästchen', background: 'Hintergrund',
            solutionPage: 'Kreuzworträtsel – Lösung', solutionGrid: 'Lösungsgitter', solutionText: 'Lösungstext'
        },
        sample: 'KATZE = Haustier, das schnurrt\nHUND = Bester Freund des Menschen\nELEFANT = Großes Tier mit Rüssel\nGIRAFFE = Tier mit langem Hals\nPINGUIN = Vogel, der nicht fliegen kann\nZEBRA = Gestreiftes Pferd\nLÖWE = König der Tiere\nKROKODIL = Reptil mit großem Maul\nSCHMETTERLING = Bunter Falter\nEICHHÖRNCHEN = Sammelt Nüsse\nMAUS = Kleines Nagetier\nEULE = Nachtvogel\nFUCHS = Schlaues Tier im Wald\nIGEL = Hat Stacheln\nDELFIN = Kluger Meeressäuger',
        sampleTitle: 'Tierisches Rätsel',
        noSolution: 'Lösungswort eintippen (Reiter Rätsel), sonst hat das Rätsel keins.',
        failed: 'Kreuzworträtsel-Generator fehlgeschlagen: '
    },
    fr: {
        title: 'Générateur de mots croisés',
        language: 'Langue',
        tabs: ['Info', 'Mots', 'Grille', 'Page', 'Couleurs', 'Styles'],
        gInfo: 'À propos de ce script',
        info: 'Crée des mots croisés complets à partir de vos mots et définitions.\n'
            + 'Modèles : Classique, Avec mot mystère, Mots fléchés\n(définitions dans la grille), Mots mêlés, Mots codés.\n\n'
            + '1. Insérez une page vide et allez-y\n    (un script ne peut pas ajouter de pages).\n'
            + '2. Mots : une entrée par ligne, MOT = définition.\n'
            + '3. Grille : titre, modèle, mot mystère, autre disposition.\n'
            + '4. Page : sortie, solution, taille des cases, police.\n'
            + '5. Couleurs : modèle de couleur, toutes les couleurs, fond de page.\n'
            + '6. Styles : noms de styles de paragraphe pour vos styles, code des réglages.\n'
            + '7. OK crée la grille, la solution va sur la page suivante.\n\n'
            + 'Modifier : sélectionnez la grille et relancez le script.\n'
            + 'Lettres, numéros et cases de définition sont des cadres de texte.',
        gWords: 'Mots et définitions',
        wordsHelp: 'Une entrée par ligne :  MOT = définition\n(aussi  MOT ; définition  ou  MOT : définition)\nMots mêlés et mots codés : pas besoin de définitions.',
        umlauts: 'Trémas allemands',
        umlautItems: ['Ä → AE, Ö → OE, Ü → UE', 'Ä, Ö, Ü dans une case', 'Ä → A, Ö → O, Ü → U (p. ex. espagnol)'],
        gPuzzle: 'Grille',
        puzzleTitle: 'Titre',
        template: 'Modèle',
        templateItems: ['Classique', 'Avec mot mystère', 'Mots fléchés', 'Mots mêlés', 'Mots codés'],
        solution: 'Mot mystère',
        solutionSw: 'Mot mystère (facultatif)',
        seed: 'Disposition n°',
        shuffle: 'Nouvelle disposition',
        directions: 'Directions',
        directionItems: ['→ ↓', '→ ↓ ↘ ↗', 'Les 8 (aussi à l’envers)'],
        searchSize: 'Taille de grille (0 = auto)',
        searchShape: 'Forme de la grille', searchShapeItems: ['Automatique (aussi rectangulaire)', 'Carrée'],
        spareBoxes: 'Cases restantes', spareItems: ['Vides', 'Point', 'Gris clair'], spareTip: 'Avec un mot mystère : aspect des cases restantes (ni mot, ni lettre du mot mystère).',
        figure: 'Forme', figureItems: ['Rectangle', 'Cercle', 'Cœur', 'Étoile', 'Hexagone', 'Losange', 'Forme sélectionnée'],
        figureTip: 'La grille remplit une forme. Forme sélectionnée : sélectionnez une courbe, une forme ou un texte dans Affinity avant de lancer le script.',
        figureNone: 'Aucune forme sélectionnée : sélectionnez une courbe, une forme ou un texte avant de lancer le script (rectangle utilisé).',
        figureSmall: '⚠ Forme peu visible : plus de mots ou une grille plus grande.',
        inchShort: 'po', dec: ',',
        gridLines: 'Traits des cases',
        colourMode: 'Modèle de couleur',
        gColours: 'Couleurs',
        textCol: 'Texte',
        lineCol: 'Traits',
        boxCol: 'Cases',
        dimCol: 'Lettres grises',
        pageBg: 'Fond de page',
        bgCol: 'Fond',
        resetColours: 'Couleurs par défaut',
        colourModeItems: ['Comme le document', 'RVB', 'CMJN'],
        colourInfo: (i) => 'Couleurs : ' + (i.cmyk ? 'CMJN' : 'RVB') + (i.auto ? ' (comme le document)' : ''),
        findWords: 'Trouvez ces mots :',
        searchSolHint: 'Les lettres restantes, lues ligne par ligne, donnent le mot mystère :',
        searchSolInfo: (s) => s.blanks ? 'Mot mystère : ' + s.blanks + ' cases restent libres (plus de mots = moins)' : 'Le mot mystère remplit toutes les cases libres',
        searchSolSmall: (s) => 'Le mot mystère ne tient pas : ' + s.word.length + ' lettres, mais seulement ' + s.free + ' cases libres – agrandissez la grille (0 = auto)',
        searchSolUnplaced: 'Le mot mystère ne tient pas : tous les mots ne tiennent pas dans la grille – agrandissez la grille (0 = auto)',
        given: 'Lettres données',
        codeHint: 'Même nombre = même lettre. Trouvez quelle lettre correspond à chaque nombre.',
        codeInfo: (c) => c.n + ' lettres différentes · ' + c.given + ' données',
        gLayout: 'Page',
        output: 'Sortie',
        outputItems: ['Page actuelle', 'Nouveau document'],
        outputEdit: 'Remplace la grille sélectionnée (l’ancienne est masquée).',
        format: 'Format de page',
        formatItems: ['A4', 'A5', 'Letter (8,5 × 11 po)', 'Taille personnalisée', '5 × 8 po', '6 × 9 po', '8 × 10 po'], pageW: 'Largeur', pageH: 'Hauteur', unit: 'Unité', unitItems: ['mm', 'cm', 'pouce'],
        solutionPlace: 'Solution',
        solutionPlaceItems: ['Sur la page suivante', 'À côté de la page', 'Aucune'],
        cell: 'Taille max. des cases',
        margin: 'Marge',
        gridShare: 'Part de la grille % (0 = auto)', gridShareTip: 'Part de la hauteur libre de la page pour la grille ; la liste ou les définitions ont le reste. 0 = le script décide.',
        fitOk: '✔ Tient sur la page',
        fitTight: i => '⚠ Serré : liste ' + fmt1(i.pt).replace('.', ',') + ' pt, cases ' + i.cell,
        fitFull: (i, T) => '✖ Trop plein pour des cases lisibles. Prenez environ ' + i.words + ' mots ou ' + (i.page >= 0 ? 'le format ' + T.formatItems[i.page] : 'une page plus grande') + ' (ou moins de marge).',
        maxWidth: 'Largeur max.', maxWidthTip: 'Sur une page large, la grille ne dépasse pas cette largeur et est centrée. 0 = toute la largeur. La grille ne s’élargit que si la taille max. des cases et la hauteur de page le permettent.',
        font: 'Police',
        lineWidth: 'Épaisseur des traits (pt)',
        shade: 'Cases du mot mystère',
        clueShade: 'Cases de définition',
        mark: 'Surlignage (solution)',
        gStyles: 'Styles de texte',
        codeLabel: 'Code des réglages : copiez-le pour garder vos réglages, collez-en un pour l’utiliser (sans les mots, le titre ni le mot mystère).',
        stylesInfo: 'Un script Affinity ne peut pas créer de styles de texte. Chaque texte de la grille porte un nom de style de paragraphe fixe. Créez une fois des styles de paragraphe avec exactement ces noms (panneau Styles de texte, +¶) et chaque grille pourra les utiliser.',
        styleList: 'Noms de styles',
        useStyles: 'Utiliser mes styles de texte',
        useStylesTip: 'Les textes dont le style existe dans le document le reçoivent (leur mise en forme locale est supprimée). Les autres gardent la mise en forme du script.',
        styleExplain: {
            title: 'Titre', number: 'Numéro de case', heading: 'Titre Horizontalement / Verticalement', clue: 'Définition',
            solNumber: 'Numéro d’une case du mot mystère', solLabel: 'Libellé « Mot mystère »', letter: 'Lettre (page solution)',
            solWord: 'Mot mystère (page solution)', clueBox: 'Définition dans une case (mots fléchés)',
            searchLetter: 'Lettre (mots mêlés)', wordList: 'Mot de la liste',
            codeHint: 'Consigne (mots codés)', alphabet: 'Alphabet (mots codés)'
        },
        gResult: 'Résultat',
        preview: 'Aperçu en direct',
        previewSolution: 'Afficher la solution',
        coverage: (c) => 'Les mots occupent ' + c.used + ' cases sur ' + c.total + ' (' + c.pct + ' %)',
        resultText: (r) => r.placed + ' mots placés sur ' + r.total + ' · ' + r.cols + ' × ' + r.rows + ' cases · case ' + r.cell,
        notPlaced: 'Non placés : ',
        noClue: 'Sans définition (affiché « ? ») : ',
        tooBig: 'La grille dépasse la page – moins de mots ou des mots plus courts, une marge plus petite ou un format plus grand.',
        dups: 'Saisis deux fois (utilisés une fois) : ',
        twice: 'Aussi dans d’autres mots (trouvables deux fois) : ',
        pageBusy: 'La page n’est pas vide – la grille recouvre son contenu. Insérez d’abord une page vide.',
        solMoved: { busy: 'La page suivante n’est pas vide – la solution va à côté de la page.', none: 'Il n’y a pas de page suivante – la solution va à côté de la page.' },
        badLines: 'Lignes sans mot : ',
        missingFew: (l) => '✖ Mot mystère incomplet : pas assez de ' + l + ' dans les mots. Ajoutez un mot qui la contient ou choisissez un autre mot mystère.',
        missingNoWord: (l) => '✖ Mot mystère incomplet : aucun mot ne contient ' + l + '. Ajoutez un mot qui la contient ou choisissez un autre mot mystère.',
        missingLayout: (l) => '✖ Mot mystère incomplet : ' + l + ' manque dans cette disposition. Essayez une autre disposition.',
        spreadCrossed: 'Répartis, sans croisement : la grille est trop pleine, certains mots se croisent.', spread: 'Mots', spreadItems: ['Se croisent souvent', 'Répartis', 'Répartis, sans croisement'], spreadTip: 'Répartis : les mots restent éloignés les uns des autres et occupent toute la grille (utile pour les grandes grilles).',
        overflow: 'Les définitions risquent de ne pas tenir sur la page – réduisez les cases ou raccourcissez les définitions.',
        overflowList: 'La liste de mots risque de ne pas tenir sur la page – réduisez les cases ou utilisez moins de mots.',
        longClues: 'Définition trop longue pour sa case (raccourcir ou agrandir les cases) : ',
        noWords: 'Veuillez saisir au moins deux mots.',
        previewNew: 'L’aperçu s’affiche seulement sur la page actuelle. Avec « Nouveau document », la grille apparaît après OK.',
        across: 'Horizontalement', down: 'Verticalement',
        solutionLabel: 'Mot mystère :',
        solutionTitle: 'Solution',
        layer: {
            spare: 'Cases restantes', puzzle: 'Mots croisés', title: 'Titre', grid: 'Grille', cells: 'Cases', shade: 'Cases du mot mystère',
            boxes: 'Cases', solution: 'Mot mystère', clues: 'Définitions', clueBoxes: 'Cases de définition', arrows: 'Flèches', words: 'Liste de mots', marks: 'Mots marqués', frame: 'Cadre', key: 'Clé', keyBoxes: 'Cases de la clé', background: 'Fond',
            solutionPage: 'Mots croisés – solution', solutionGrid: 'Grille solution', solutionText: 'Texte solution'
        },
        sample: 'CHAT = Animal qui ronronne\nCHIEN = Meilleur ami de l’homme\nÉLÉPHANT = Grand animal avec une trompe\nGIRAFE = Animal au long cou\nPINGOUIN = Oiseau noir et blanc\nZÈBRE = Cheval rayé\nLION = Roi des animaux\nCROCODILE = Reptile à grande gueule\nPAPILLON = Insecte coloré\nÉCUREUIL = Ramasse des noisettes\nSOURIS = Petit rongeur\nHIBOU = Oiseau de nuit\nRENARD = Animal rusé de la forêt\nHÉRISSON = A des piquants\nDAUPHIN = Mammifère marin intelligent',
        sampleTitle: 'Mots croisés des animaux',
        noSolution: 'Saisissez un mot mystère (onglet Grille), sinon la grille n’en a pas.',
        failed: 'Le générateur de mots croisés a échoué : '
    },
    es: {
        title: 'Generador de crucigramas',
        language: 'Idioma',
        tabs: ['Info', 'Palabras', 'Crucigrama', 'Página', 'Colores', 'Estilos'],
        gInfo: 'Acerca de este script',
        info: 'Crea un crucigrama terminado con tus propias palabras y definiciones.\n'
            + 'Plantillas: Clásico, Con palabra oculta, Autodefinido\n(definiciones en la cuadrícula), Sopa de letras, Crucigrama cifrado.\n\n'
            + '1. Inserta una página vacía y ve a ella\n    (un script no puede añadir páginas).\n'
            + '2. Palabras: una entrada por línea, PALABRA = definición.\n'
            + '3. Crucigrama: título, plantilla, palabra oculta, otra disposición.\n'
            + '4. Página: salida, página de solución, tamaño de casilla, fuente.\n'
            + '5. Colores: modelo de color, todos los colores, fondo de página.\n'
            + '6. Estilos: nombres de estilos de párrafo para tus propios estilos, código de ajustes.\n'
            + '7. OK crea el crucigrama, la solución va en la página siguiente.\n\n'
            + 'Editar: selecciona el crucigrama y vuelve a ejecutar el script.\n'
            + 'Letras, números y casillas de definición son marcos de texto.',
        gWords: 'Palabras y definiciones',
        wordsHelp: 'Una entrada por línea:  PALABRA = definición\n(también  PALABRA ; definición  o  PALABRA : definición)\nSopa de letras y crucigrama cifrado: no hacen falta definiciones.',
        umlauts: 'Diéresis',
        umlautItems: ['Ä → AE, Ö → OE, Ü → UE', 'Ä, Ö, Ü en una casilla', 'Ä → A, Ö → O, Ü → U (español)'],
        gPuzzle: 'Crucigrama',
        puzzleTitle: 'Título',
        template: 'Plantilla',
        templateItems: ['Clásico', 'Con palabra oculta', 'Autodefinido', 'Sopa de letras', 'Crucigrama cifrado'],
        solution: 'Palabra oculta',
        solutionSw: 'Palabra oculta (opcional)',
        seed: 'Disposición n.º',
        shuffle: 'Nueva disposición',
        directions: 'Direcciones',
        directionItems: ['→ ↓', '→ ↓ ↘ ↗', 'Las 8 (también al revés)'],
        searchSize: 'Tamaño de cuadrícula (0 = auto)',
        searchShape: 'Forma de la cuadrícula', searchShapeItems: ['Automática (también rectangular)', 'Cuadrada'],
        spareBoxes: 'Casillas sobrantes', spareItems: ['Vacías', 'Punto', 'Gris claro'], spareTip: 'Con palabra oculta: aspecto de las casillas que sobran (sin palabra ni letra de la palabra oculta).',
        figure: 'Figura', figureItems: ['Rectángulo', 'Círculo', 'Corazón', 'Estrella', 'Hexágono', 'Rombo', 'Forma seleccionada'],
        figureTip: 'La sopa de letras llena una figura. Forma seleccionada: selecciona una curva, forma o texto en Affinity antes de iniciar el script.',
        figureNone: 'No había ninguna forma seleccionada: selecciona una curva, forma o texto antes de iniciar el script (se usa un rectángulo).',
        figureSmall: '⚠ La figura apenas se ve: más palabras o una cuadrícula más grande.',
        inchShort: 'in', dec: ',',
        gridLines: 'Líneas de casillas',
        colourMode: 'Modelo de color',
        gColours: 'Colores',
        textCol: 'Texto',
        lineCol: 'Líneas',
        boxCol: 'Casillas',
        dimCol: 'Letras grises',
        pageBg: 'Fondo de página',
        bgCol: 'Fondo',
        resetColours: 'Colores predeterminados',
        colourModeItems: ['Como el documento', 'RGB', 'CMYK'],
        colourInfo: (i) => 'Colores: ' + (i.cmyk ? 'CMYK' : 'RGB') + (i.auto ? ' (como el documento)' : ''),
        findWords: 'Encuentra estas palabras:',
        searchSolHint: 'Las letras restantes, leídas fila por fila, forman la palabra oculta:',
        searchSolInfo: (s) => s.blanks ? 'Palabra oculta: ' + s.blanks + ' casillas sobran (más palabras = menos)' : 'La palabra oculta llena todas las casillas libres',
        searchSolSmall: (s) => 'La palabra oculta no cabe: ' + s.word.length + ' letras, pero solo ' + s.free + ' casillas libres – agranda la cuadrícula (0 = auto)',
        searchSolUnplaced: 'La palabra oculta no cabe: no todas las palabras caben en la cuadrícula – agranda la cuadrícula (0 = auto)',
        given: 'Letras dadas',
        codeHint: 'Mismo número = misma letra. Descubre qué letra corresponde a cada número.',
        codeInfo: (c) => c.n + ' letras distintas · ' + c.given + ' dadas',
        gLayout: 'Página',
        output: 'Salida',
        outputItems: ['Página actual', 'Documento nuevo'],
        outputEdit: 'Sustituye el crucigrama seleccionado (el anterior se oculta).',
        format: 'Tamaño de página',
        formatItems: ['A4', 'A5', 'Carta (8,5 × 11 in)', 'Tamaño propio', '5 × 8 in', '6 × 9 in', '8 × 10 in'], pageW: 'Ancho', pageH: 'Alto', unit: 'Unidad', unitItems: ['mm', 'cm', 'pulgada'],
        solutionPlace: 'Solución',
        solutionPlaceItems: ['En la página siguiente', 'Junto a la página', 'Ninguna'],
        cell: 'Tamaño máx. de casilla',
        margin: 'Margen',
        gridShare: 'Parte de la cuadrícula % (0 = auto)', gridShareTip: 'Qué parte de la altura libre de la página recibe la cuadrícula; la lista o las pistas reciben el resto. 0 = decide el script.',
        fitOk: '✔ Cabe en la página',
        fitTight: i => '⚠ Justo: lista ' + fmt1(i.pt).replace('.', ',') + ' pt, casillas ' + i.cell,
        fitFull: (i, T) => '✖ Demasiado lleno para casillas legibles. Usa unas ' + i.words + ' palabras o ' + (i.page >= 0 ? 'el tamaño ' + T.formatItems[i.page] : 'una página más grande') + ' (o menos margen).',
        maxWidth: 'Ancho máx.', maxWidthTip: 'En una página ancha, el crucigrama tiene como máximo este ancho y va centrado. 0 = todo el ancho. La cuadrícula solo se ensancha si el tamaño máx. de casilla y el alto de página lo permiten.',
        font: 'Fuente',
        lineWidth: 'Grosor de línea (pt)',
        shade: 'Casillas de la palabra oculta',
        clueShade: 'Casillas de definición',
        mark: 'Marcado (solución)',
        gStyles: 'Estilos de texto',
        codeLabel: 'Código de ajustes: cópialo para guardar tus ajustes, pega uno para usarlo (sin las palabras, el título ni la palabra oculta).',
        stylesInfo: 'Un script de Affinity no puede crear estilos de texto. Cada texto del crucigrama lleva un nombre de estilo de párrafo fijo. Crea una vez estilos de párrafo con exactamente estos nombres (panel Estilos de texto, +¶) y todos los crucigramas podrán usarlos.',
        styleList: 'Nombres de estilos',
        useStyles: 'Usar mis estilos de texto',
        useStylesTip: 'Los textos cuyo estilo existe en el documento lo reciben (se quita su formato local). Los textos sin estilo conservan el formato del script.',
        styleExplain: {
            title: 'Título', number: 'Número de casilla', heading: 'Título Horizontales / Verticales', clue: 'Definición',
            solNumber: 'Número de una casilla de la palabra oculta', solLabel: 'Rótulo «Palabra oculta»', letter: 'Letra (página de solución)',
            solWord: 'Palabra oculta (página de solución)', clueBox: 'Definición en una casilla (autodefinido)',
            searchLetter: 'Letra (sopa de letras)', wordList: 'Palabra de la lista',
            codeHint: 'Instrucción (crucigrama cifrado)', alphabet: 'Alfabeto (crucigrama cifrado)'
        },
        gResult: 'Resultado',
        preview: 'Vista previa en vivo',
        previewSolution: 'Mostrar la solución',
        coverage: (c) => 'Las palabras ocupan ' + c.used + ' de ' + c.total + ' casillas (' + c.pct + ' %)',
        resultText: (r) => r.placed + ' de ' + r.total + ' palabras colocadas · ' + r.cols + ' × ' + r.rows + ' casillas · casilla ' + r.cell,
        notPlaced: 'No colocadas: ',
        noClue: 'Sin definición (aparece «?»): ',
        tooBig: 'La cuadrícula es más grande que la página – menos palabras o más cortas, un margen menor o una página más grande.',
        dups: 'Escritas dos veces (se usan una vez): ',
        twice: 'También dentro de otras palabras (se encuentran dos veces): ',
        pageBusy: 'La página no está vacía – el crucigrama queda encima de su contenido. Inserta antes una página vacía.',
        solMoved: { busy: 'La página siguiente no está vacía – la solución va junto a la página.', none: 'No hay página siguiente – la solución va junto a la página.' },
        badLines: 'Líneas sin palabra: ',
        missingFew: (l) => '✖ Palabra oculta incompleta: las palabras tienen muy pocas ' + l + '. Añade una palabra con esa letra o elige otra palabra oculta.',
        missingNoWord: (l) => '✖ Palabra oculta incompleta: ninguna palabra contiene ' + l + '. Añade una palabra con esa letra o elige otra palabra oculta.',
        missingLayout: (l) => '✖ Palabra oculta incompleta: falta ' + l + ' en esta disposición. Prueba otra disposición.',
        spreadCrossed: 'Repartidas, sin cruces: la cuadrícula está demasiado llena, algunas palabras se cruzan.', spread: 'Palabras', spreadItems: ['Se cruzan a menudo', 'Repartidas', 'Repartidas, sin cruces'], spreadTip: 'Repartidas: las palabras se mantienen separadas y ocupan toda la cuadrícula (útil en cuadrículas grandes).',
        overflow: 'Puede que las definiciones no quepan en la página – reduce las casillas o acorta las definiciones.',
        overflowList: 'Puede que la lista de palabras no quepa en la página – reduce las casillas o usa menos palabras.',
        longClues: 'Definición demasiado larga para su casilla (acórtala o agranda las casillas): ',
        noWords: 'Escribe al menos dos palabras.',
        previewNew: 'La vista previa solo aparece en la página actual. Con «Documento nuevo», el crucigrama aparece después de OK.',
        across: 'Horizontales', down: 'Verticales',
        solutionLabel: 'Palabra oculta:',
        solutionTitle: 'Solución',
        layer: {
            spare: 'Casillas sobrantes', puzzle: 'Crucigrama', title: 'Título', grid: 'Cuadrícula', cells: 'Casillas', shade: 'Casillas de la palabra oculta',
            boxes: 'Casillas', solution: 'Palabra oculta', clues: 'Definiciones', clueBoxes: 'Casillas de definición', arrows: 'Flechas', words: 'Lista de palabras', marks: 'Palabras marcadas', frame: 'Marco', key: 'Clave', keyBoxes: 'Casillas de la clave', background: 'Fondo',
            solutionPage: 'Crucigrama – solución', solutionGrid: 'Cuadrícula de solución', solutionText: 'Texto de solución'
        },
        sample: 'GATO = Mascota que ronronea\nPERRO = El mejor amigo del hombre\nELEFANTE = Animal grande con trompa\nJIRAFA = Animal de cuello largo\nPINGÜINO = Ave que no puede volar\nCEBRA = Caballo a rayas\nLEÓN = Rey de los animales\nCOCODRILO = Reptil de boca enorme\nMARIPOSA = Insecto de colores\nARDILLA = Recoge nueces\nRATÓN = Roedor pequeño\nBÚHO = Ave nocturna\nZORRO = Animal astuto del bosque\nARAÑA = Teje su tela\nDELFÍN = Mamífero marino inteligente',
        sampleTitle: 'Crucigrama de animales',
        noSolution: 'Escriba una palabra oculta (pestaña Crucigrama), si no, no habrá ninguna.',
        failed: 'El generador de crucigramas ha fallado: '
    }
};

function detectLang() {
    try {
        const { CommandApi } = require('affinity:commands');
        const name = CommandApi.getDescription(DocumentCommand.createAddGuide(false, 0).handle) || '';
        if (/hinzufügen|Hilfslinie/i.test(name)) return 'de';
        if (/ajouter|repère/i.test(name)) return 'fr';
        if (/añadir|agregar|guía/i.test(name)) return 'es';
    } catch (e) { /* fall back to English */ }
    return 'en';
}

// ---------------------------------------------------------------------
//  SETTINGS (stored as JSON tag on the puzzle groups)
// ---------------------------------------------------------------------
function defaults(lang) {
    const T = TEXT[lang];
    return {
        language: LANGS.indexOf(lang), tab: 0,
        words: T.sample, umlauts: lang === 'es' ? 2 : 0,
        title: T.sampleTitle, template: 0, solution: '', searchSolution: '', seed: 1,
        output: 0, format: 0, unit: 0, gridShare: 0, pageWMm: 127, pageHMm: 127, solutionPlace: 0, cellMm: 10, cellSwMm: 18, marginMm: 15, maxWidthMm: 190,
        font: 'Arial', lineWidth: 0.75, shade: '#D9D9D9', clueShade: '#E6E6E6', mark: '#FFE680',
        textCol: '#000000', lineCol: '#000000', boxCol: '#FFFFFF', dimCol: '#AAAAAA', pageBg: false, bgCol: '#FFFFFF',
        directions: 1, searchSize: 0, searchShape: 0, figure: 0, figureBits: '', spareBoxes: 1, spread: 0, gridLines: false, colourMode: 0, given: 2,
        figMix: 1, useStyles: false, preview: true, previewSolution: true
    };
}
const SAVED_KEYS = ['language', 'words', 'umlauts', 'title', 'template', 'solution', 'searchSolution', 'seed', 'format', 'unit', 'gridShare', 'pageWMm', 'pageHMm', 'solutionPlace',
    'cellMm', 'cellSwMm', 'marginMm', 'maxWidthMm', 'font', 'lineWidth', 'shade', 'clueShade', 'useStyles',
    'directions', 'searchSize', 'searchShape', 'figure', 'figureBits', 'spareBoxes', 'spread', 'gridLines', 'colourMode', 'mark', 'given',
    'textCol', 'lineCol', 'boxCol', 'dimCol', 'pageBg', 'bgCol', 'previewSolution', 'figMix'];
// a new puzzle takes these settings from the newest puzzle in the document (not its words; figMix:
// a new puzzle always gets the 0.14.1 layout of a shape with solution word, not that of an older puzzle)
const CARRY_KEYS = SAVED_KEYS.filter(k => ['language', 'words', 'title', 'solution', 'searchSolution', 'seed', 'figMix'].indexOf(k) < 0);
// all colour pickers of the dialog (value = '#RRGGBB')
const COLOUR_KEYS = ['textCol', 'lineCol', 'boxCol', 'shade', 'clueShade', 'mark', 'dimCol', 'bgCol'];

// ---- settings code to copy and paste (no file access needed): 'CW1' + JSON of the settings that
// differ from the defaults; words, title, solution word and layout no. are not part of it
const CODE_PREFIX = 'CW1';
// allowed range of the number settings (a pasted code cannot set impossible values)
const CODE_RANGES = { umlauts: [0, 2], template: [0, 4], format: [0, 6], unit: [0, 2], gridShare: [0, 80], pageWMm: [50, 1000], pageHMm: [50, 1000], solutionPlace: [0, 2], cellMm: [4, 25],
    cellSwMm: [8, 40], marginMm: [0, 50], maxWidthMm: [0, 2000], lineWidth: [0.1, 5], directions: [0, 2], searchSize: [0, 40],
    searchShape: [0, 1], figure: [0, 6], spareBoxes: [0, 2], spread: [0, 2], colourMode: [0, 2], given: [0, 10] };
function settingsCode(v) {
    const d = defaults('en'), o = {};
    for (const k of CARRY_KEYS) if (v[k] !== undefined && v[k] !== d[k]) o[k] = v[k];
    return CODE_PREFIX + JSON.stringify(o);
}
// all settings of a code (missing ones = defaults), or null when the text is not a valid code
function readCode(text) {
    const t = String(text || '').trim();
    if (t.indexOf(CODE_PREFIX) !== 0) return null;
    let o;
    try { o = JSON.parse(t.slice(CODE_PREFIX.length)); } catch (e) { return null; }
    if (!o || typeof o !== 'object' || Array.isArray(o)) return null;
    const d = defaults('en'), res = {};
    for (const k of CARRY_KEYS) {
        let x = o[k];
        if (x === undefined || typeof x !== typeof d[k]) x = d[k];
        else if (CODE_RANGES[k]) {
            x = Math.max(CODE_RANGES[k][0], Math.min(CODE_RANGES[k][1], x));
            // choices and counts are whole numbers (0.14: 2.5 matched no template); lengths may have decimals
            if (!/Mm$|^lineWidth$/.test(k)) x = Math.round(x);
        }
        else if (typeof x === 'string' && /^#/.test(d[k]) && !/^#[0-9a-f]{6}$/i.test(x)) x = d[k];
        res[k] = x;
    }
    return res;
}

// solution word in use: templates "With solution word" and Swedish (optional there); the word search
// has its own optional solution word, empty by default (with one, extra free boxes stay empty)
function solutionOf(v) {
    if (v.template === 3) return String(v.searchSolution || '').trim();
    return v.template === 1 || v.template === 2 ? String(v.solution || '').trim() : '';
}
// the sample texts of a language (words, title, solution word) and its umlaut default
function sampleOf(lang) {
    const d = defaults(lang);
    return { words: d.words, title: d.title, solution: d.solution, umlauts: d.umlauts };
}
// language switch: texts the user has not changed (still the old sample) become the sample of
// the new language, so the dialog and the puzzle do not mix two languages
function switchSample(v, from, to) {
    const a = sampleOf(from), b = sampleOf(to);
    const same = (x, y) => String(x || '').replace(/\r\n?/g, '\n').trim() === String(y || '').replace(/\r\n?/g, '\n').trim();
    for (const k of ['words', 'title', 'solution']) if (same(v[k], a[k])) v[k] = b[k];
    if (v.umlauts === a.umlauts) v.umlauts = b.umlauts;
    return v;
}

function puzzleFor(v, page, mm, cache) {
    const um = umlautMode(v);
    const C = contentBox(page, v, mm);
    const sw = v.template === 2;
    const code = v.template === 4;
    const aspect = Math.max(0.5, Math.min(3, C.w / (C.h * (sw ? 0.8 : code ? 0.7 : 0.55))));
    const search = v.template === 3;
    // word search: shape of the free space for the grid (title, word list and solution word take ~30 %)
    const wsAspect = Math.max(0.6, Math.min(1.8, C.w / (C.h * 0.7)));
    // 0.14: the key holds exactly what CORE gets (before: aspect rounded, word search shape missing,
    // so after a small margin change the preview could show another layout than OK built)
    const key = JSON.stringify([v.words, um, v.seed, solutionOf(v), v.template, search ? wsAspect : aspect,
        search ? [v.directions, v.searchSize, v.searchShape, v.figure, v.figure === 6 ? v.figureBits : '', solutionOf(v) ? 0 : v.spread, v.figMix] : code ? v.given : 0]);
    if (cache.key === key) return cache.value;
    const parsed = CORE.parse(v.words, um);
    let puzzle = null;
    if (parsed.entries.length >= 2 && search)
        puzzle = CORE.wordSearch(parsed.entries, { seed: v.seed, size: v.searchSize, dirs: v.directions, solution: solutionOf(v), umlauts: um,
            square: v.searchShape === 1, aspect: wsAspect, figure: v.figure, figureBits: v.figureBits,
            spread: solutionOf(v) ? 0 : num(v.spread, 0), mix: v.figMix !== 0 });
    else if (parsed.entries.length >= 2)
        puzzle = CORE.build(parsed.entries, { seed: v.seed, tries: 80, aspect, solution: solutionOf(v), umlauts: um, swedish: sw });
    if (puzzle && code) CORE.codeword(puzzle, { seed: v.seed, given: v.given });
    cache.key = key;
    cache.value = { parsed, puzzle, needsSolution: v.template === 1 && !CORE.normalize(solutionOf(v), um),
        figureNone: search && v.figure === 6 && !(puzzle && puzzle.figure) };
    return cache.value;
}

// at most n names, then '…'
function shortList(list, n) { return list.slice(0, n || 8).join(', ') + (list.length > (n || 8) ? ', …' : ''); }
// pages: { busy, solMoved } of the target pages (null: no page notes, e.g. new document)
function fmt1(x) { return (Math.round(x * 10) / 10).toString(); }
// a length in mm in the chosen units (0 mm, 1 cm, 2 inch) with the decimal sign of the language
function fmtLen(mm, unit, T) {
    const t = unit === 2 ? (mm / 25.4).toFixed(2) + ' ' + T.inchShort : unit === 1 ? (mm / 10).toFixed(2) + ' cm' : mm.toFixed(1) + ' mm';
    return t.replace('.', T.dec);
}
function resultLines(T, pz, info, pages) {
    const lines = [];
    if (!pz.puzzle) { lines.push(T.noWords); return lines.join('\n'); }
    const p = pz.puzzle;
    const unit = info ? num(info.unit, 0) : 0;
    lines.push(T.resultText({ placed: p.across.length + p.down.length, total: pz.parsed.entries.length, cols: p.cols, rows: p.rows, cell: fmtLen(info ? info.cellMm : 0, unit, T) }));
    if (info && info.fit) lines.push(info.fit.status === 'ok' ? T.fitOk
        : info.fit.status === 'tight' ? T.fitTight(Object.assign({ cell: fmtLen(info.fit.cellMm, unit, T) }, info.fit)) : T.fitFull(info.fit, T));
    if (pz.figureNone) lines.push(T.figureNone);
    if (p.figure && Math.min(p.cols, p.rows) < 13) lines.push(T.figureSmall);
    if (p.search) {
        // how much of the grid the words cover: fewer filler letters = more words would fit
        const used = p.grid.reduce((s, row) => s + row.filter(c => c.w).length, 0), total = p.inside || p.cols * p.rows;
        lines.push(T.coverage({ used, total, pct: Math.round(used * 100 / total) }));
    }
    if (p.unplaced.length) lines.push(T.notPlaced + shortList(p.unplaced));
    if (pz.parsed.errors.length) lines.push(T.badLines + pz.parsed.errors.slice(0, 3).join(' | '));
    if (pz.parsed.dups && pz.parsed.dups.length) lines.push(T.dups + shortList(pz.parsed.dups));
    if (!p.search && !p.codeword) {
        const noClue = p.across.concat(p.down).filter(w => !w.clue).map(w => w.raw);
        if (noClue.length) lines.push(T.noClue + shortList(noClue));
    }
    if (p.twice && p.twice.length) lines.push(T.twice + shortList(p.twice));
    if (p.crossed) lines.push(T.spreadCrossed);
    if (pages && pages.busy) lines.push(T.pageBusy);
    if (pages && pages.solMoved) lines.push(T.solMoved[pages.solMoved]);
    if (pz.needsSolution) lines.push(T.noSolution);
    if (p.solution && p.solution.missing.length) {
        // prominent (0.13): a missing letter is only noticed when solving otherwise
        // 0.14: a letter the words hold, but too rarely (LAAZ needs two A), is its own case
        const count = s => { const o = {}; for (const ch of s) o[ch] = (o[ch] || 0) + 1; return o; };
        const have = count(pz.parsed.entries.map(e => e.word).join('')), need = count(p.solution.word);
        const miss = p.solution.missing.filter((ch, i, a) => a.indexOf(ch) === i);
        const none = miss.filter(ch => !have[ch]), few = miss.filter(ch => have[ch] && have[ch] < need[ch]);
        const rest = miss.filter(ch => have[ch] >= need[ch]);
        const at = info && info.fit ? 2 : 1;
        if (rest.length) lines.splice(at, 0, T.missingLayout(rest.join(', ')));
        if (few.length) lines.splice(at, 0, T.missingFew(few.join(', ')));
        if (none.length) lines.splice(at, 0, T.missingNoWord(none.join(', ')));
    }
    if (info && info.tooBig && !(info.fit && info.fit.status === 'full')) lines.push(T.tooBig);
    if (info && info.overflow && !(info.fit && info.fit.status === 'full')) lines.push(info.overflow === 'list' ? T.overflowList : T.overflow);
    if (info && info.longClues && info.longClues.length) lines.push(T.longClues + info.longClues.join(', '));
    if (info && info.code) lines.push(T.codeInfo(info.code));
    // 0.14: when words were left out, the free boxes are not the reason
    if (p.searchSol) lines.push(p.searchSol.ok ? T.searchSolInfo(p.searchSol) : p.unplaced.length ? T.searchSolUnplaced : T.searchSolSmall(p.searchSol));
    if (info) lines.push(T.colourInfo(info));
    return lines.join('\n');
}

// ---------------------------------------------------------------------
//  DIALOG – one column per language, only the active one is visible
// ---------------------------------------------------------------------
let IS_WINDOWS = true;
try { IS_WINDOWS = /^win/i.test(String(app.platformName || 'Win')); } catch (e) { /* keep Windows layout */ }
const MAC_EXTRA_LINES = 9;
// units of the length fields (setting 'unit'): mm, cm, inch. Lengths are always stored in mm;
// a field cannot change its display unit, so each length has one field per unit and only the
// field of the chosen unit is shown. Start value: the units of the open document (else mm).
const UNITS = [{ name: 'Millimetre', digits: 1 }, { name: 'Centimetre', digits: 2 }, { name: 'Inch', digits: 2 }];
function docUnitIndex(doc) {
    try { const i = UNITS.findIndex(u => u.name === String(doc.units)); if (i >= 0) return i; } catch (e) { /* mm */ }
    return 0;
}

function buildSet(column, T, v, ctx) {
    const c = { column };
    const full = x => { try { x.isFullWidth = true; } catch (e) { /* older Affinity */ } return x; };
    const top = column.addGroup('');
    c.language = top.addComboBox(T.language, LANG_NAMES, v.language);
    c.tabs = full(top.addButtonSet('', T.tabs, v.tab));

    // Info
    const gI = column.addGroup(T.gInfo);
    // (0.9.7) on macOS the window keeps the height it had when it opened (always on the Info tab),
    // taller tabs were cut off at the bottom: empty lines make the Info tab the tallest one there
    full(gI.addStaticText('', T.info + '\n\n' + T.title + ' v' + VERSION + (IS_WINDOWS ? '' : '\n'.repeat(MAC_EXTRA_LINES))));

    // Words
    const gW = column.addGroup(T.gWords);
    full(gW.addStaticText('', T.wordsHelp));
    c.words = gW.addTextBox('', v.words);
    c.words.isMultiLine = true;
    c.words.rowSpan = 9;
    full(c.words);
    c.umlauts = gW.addComboBox(T.umlauts, T.umlautItems, v.umlauts);

    // Puzzle
    const gP = column.addGroup(T.gPuzzle);
    c.title = gP.addTextBox(T.puzzleTitle, v.title);
    c.template = gP.addComboBox(T.template, T.templateItems, v.template);
    c.solution = gP.addTextBox(T.solution, v.solution);
    c.solutionSw = gP.addTextBox(T.solutionSw, v.solution);
    c.solutionWs = gP.addTextBox(T.solutionSw, v.searchSolution);
    c.directions = gP.addComboBox(T.directions, T.directionItems, v.directions);
    c.searchShape = gP.addComboBox(T.searchShape, T.searchShapeItems, v.searchShape);
    c.spread = gP.addComboBox(T.spread, T.spreadItems, v.spread);
    try { c.spread.setDescription(T.spreadTip); } catch (e) { /* no tooltip */ }
    c.figure = gP.addComboBox(T.figure, T.figureItems, v.figure);
    try { c.figure.setDescription(T.figureTip); } catch (e) { /* no tooltip */ }
    c.spareBoxes = gP.addComboBox(T.spareBoxes, T.spareItems, v.spareBoxes);
    try { c.spareBoxes.setDescription(T.spareTip); } catch (e) { /* no tooltip */ }
    c.searchSize = gP.addUnitValueEditor(T.searchSize, UnitType.Number, UnitType.Number, v.searchSize, 0, 40).setPrecision(0);
    c.gridLines = gP.addCheckBox(T.gridLines, v.gridLines).setIsFullWidth(true);
    c.given = gP.addUnitValueEditor(T.given, UnitType.Number, UnitType.Number, v.given, 0, 10).setPrecision(0);
    for (const e of [c.searchSize, c.given]) try { e.setShowPopupSlider(true); } catch (e2) { /* number field only */ }
    c.seed = gP.addUnitValueEditor(T.seed, UnitType.Number, UnitType.Number, v.seed, 1, 9999).setPrecision(0);
    c.shuffle = gP.addButton(T.shuffle);

    // Page
    const gL = column.addGroup(T.gLayout);
    c.output = gL.addComboBox(T.output, T.outputItems, v.output);
    c.outputEdit = full(gL.addStaticText('', T.outputEdit));
    c.format = gL.addComboBox(T.format, T.formatItems, v.format);
    // length fields: one per unit (mm / cm / inch), only the one of the chosen unit is shown (0.9.14)
    c.unitIdx = v.unit;
    const lengths = [];
    const length = (label, value, min, max, mmDigits) => {
        const all = UNITS.map(u => gL.addUnitValueEditor(label, UnitType.Millimetre, UnitType[u.name], value, min, max)
            .setPrecision(u.name === 'Millimetre' ? mmDigits : u.digits));
        let shown = true;
        const f = {
            all,
            get value() { return all[c.unitIdx] ? all[c.unitIdx].value : all[0].value; },
            set value(x) { for (const e of all) e.value = x; },
            set isVisible(b) { shown = !!b; all.forEach((e, i) => { e.isVisible = shown && i === c.unitIdx; }); },
            refresh() { this.isVisible = shown; }
        };
        lengths.push(f);
        return f;
    };
    c.unit = gL.addComboBox(T.unit, T.unitItems, v.unit);
    c.pageW = length(T.pageW, v.pageWMm, 50, 1000, 1);
    c.pageH = length(T.pageH, v.pageHMm, 50, 1000, 1);
    c.solutionPlace = gL.addComboBox(T.solutionPlace, T.solutionPlaceItems, v.solutionPlace);
    c.cell = length(T.cell, v.cellMm, 4, 25, 1);
    c.cellSw = length(T.cell, v.cellSwMm, 8, 40, 1);
    c.margin = length(T.margin, v.marginMm, 0, 50, 1);
    c.maxWidth = length(T.maxWidth, v.maxWidthMm, 0, ctx.widthTop || 500, 0);
    for (const e of c.maxWidth.all) {
        try { e.setShowPopupSlider(true); } catch (e2) { /* number field only */ }
        try { e.description = T.maxWidthTip; } catch (e2) { /* no tooltip */ }
    }
    c.lengths = lengths;
    c.gridShare = gL.addUnitValueEditor(T.gridShare, UnitType.Number, UnitType.Number, v.gridShare, 0, 80).setPrecision(0);
    // sliders for whole numbers (0.9.15)
    for (const e of [c.gridShare].concat(c.margin.all)) try { e.setShowPopupSlider(true); } catch (e2) { /* number field only */ }
    try { c.gridShare.description = T.gridShareTip; } catch (e) { /* no tooltip */ }
    c.font = gL.addFontPicker(T.font);
    try { c.font.text = v.font; } catch (e) { /* ignore */ }
    c.lineWidth = gL.addUnitValueEditor(T.lineWidth, UnitType.Number, UnitType.Number, v.lineWidth, 0.1, 5).setPrecision(2);

    // Colours
    const gC = column.addGroup(T.gColours);
    c.colourMode = gC.addComboBox(T.colourMode, T.colourModeItems, v.colourMode);
    for (const k of COLOUR_KEYS) {
        if (k === 'bgCol') c.pageBg = gC.addCheckBox(T.pageBg, v.pageBg).setIsFullWidth(true);
        c[k] = gC.addColourPicker(T[k], RGBA8(...hexToRGB(v[k]), 255));
    }
    c.resetColours = gC.addButton(T.resetColours);

    // Styles
    const gS = column.addGroup(T.gStyles);
    full(gS.addStaticText('', T.stylesInfo));
    const names = Object.keys(STYLES).map(k => STYLES[k] + ' – ' + T.styleExplain[k]);
    full(gS.addComboBox(T.styleList, names, 0));
    c.useStyles = gS.addCheckBox(T.useStyles, v.useStyles).setIsFullWidth(true).setDescription(T.useStylesTip);
    full(gS.addStaticText('', T.codeLabel));
    c.code = gS.addTextBox('', settingsCode(v));
    c.code.isMultiLine = true;
    c.code.rowSpan = 3;
    full(c.code);

    // always visible
    // (0.9.5) the two preview boxes side by side above the result; the result text starts with
    // empty lines so its field is tall enough from the start (on macOS it did not grow later)
    const gR = column.addGroup(T.gResult);
    const prev = gR.addColumnStack();
    // full width: the label starts at the left edge of its half and is not cut off (0.9.6)
    c.preview = prev.addColumn().addGroup().addCheckBox(T.preview, v.preview).setIsFullWidth(true);
    c.previewSolution = prev.addColumn().addGroup().addCheckBox(T.previewSolution, v.previewSolution).setIsFullWidth(true);
    c.result = full(gR.addStaticText('', '\n\n\n\n'));

    c.tabGroups = [gI, gW, gP, gL, gC, gS];
    c.editMode = ctx.edit;
    c.noOutput = ctx.temp;
    c.figureNew = ctx.figureBits || '';
    return c;
}

function readValues(c, old) {
    let font = old.font;
    try { font = c.font.text || old.font; } catch (e) { /* keep */ }
    const v = {
        language: num(c.language.selectedIndex, 0), tab: Math.max(0, num(c.tabs.selectedIndex, 0)),
        words: String(c.words.text || ''), umlauts: num(c.umlauts.selectedIndex, 0),
        title: String(c.title.text || ''), template: num(c.template.selectedIndex, 0),
        solution: String((num(old.template, 0) === 2 ? c.solutionSw.text : c.solution.text) || ''),
        searchSolution: String(c.solutionWs.text || ''),
        seed: Math.max(1, Math.round(num(c.seed.value, 1))),
        output: num(c.output.selectedIndex, 0), format: num(c.format.selectedIndex, 0), unit: num(c.unit.selectedIndex, 0),
        gridShare: (g => g < 15 ? 0 : Math.min(80, Math.max(30, g)))(Math.round(num(c.gridShare.value, 0))),
        pageWMm: Math.min(1000, Math.max(50, num(c.pageW.value, old.pageWMm))), pageHMm: Math.min(1000, Math.max(50, num(c.pageH.value, old.pageHMm))),
        solutionPlace: num(c.solutionPlace.selectedIndex, 0),
        cellMm: num(c.cell.value, old.cellMm), cellSwMm: num(c.cellSw.value, old.cellSwMm), marginMm: num(c.margin.value, old.marginMm), maxWidthMm: Math.max(0, num(c.maxWidth.value, old.maxWidthMm)),
        font, lineWidth: num(c.lineWidth.value, old.lineWidth), pageBg: !!c.pageBg.value,
        directions: num(c.directions.selectedIndex, 1), searchSize: Math.max(0, Math.round(num(c.searchSize.value, 0))),
        searchShape: num(c.searchShape.selectedIndex, 0), figure: num(c.figure.selectedIndex, 0), spareBoxes: num(c.spareBoxes.selectedIndex, 1), spread: num(c.spread.selectedIndex, 0),
        figureBits: num(c.figure.selectedIndex, 0) === 6 && c.figureNew ? c.figureNew : old.figureBits || '',
        gridLines: !!c.gridLines.value, colourMode: num(c.colourMode.selectedIndex, 0), given: Math.max(0, Math.round(num(c.given.value, 2))),
        useStyles: !!c.useStyles.value, preview: !!c.preview.value, previewSolution: !!c.previewSolution.value,
        figMix: old.figMix === 0 ? 0 : 1
    };
    for (const k of COLOUR_KEYS) v[k] = colourToHex(c[k].value) || old[k];
    return v;
}

// skipText: do not write the text boxes of the set being typed in (keeps the cursor)
function writeValues(c, v, skipText) {
    c.language.selectedIndex = v.language;
    c.tabs.selectedIndex = v.tab;
    if (!skipText) {
        if (c.words.text !== v.words) c.words.text = v.words;
        if (c.title.text !== v.title) c.title.text = v.title;
        if (c.solution.text !== v.solution) c.solution.text = v.solution;
        if (c.solutionSw.text !== v.solution) c.solutionSw.text = v.solution;
        if (c.solutionWs.text !== v.searchSolution) c.solutionWs.text = v.searchSolution;
    }
    c.umlauts.selectedIndex = v.umlauts;
    c.template.selectedIndex = v.template;
    c.seed.value = v.seed;
    c.output.selectedIndex = v.output;
    c.format.selectedIndex = v.format;
    c.unit.selectedIndex = v.unit;
    c.gridShare.value = v.gridShare;
    c.unitIdx = v.unit;
    c.pageW.value = v.pageWMm;
    c.pageH.value = v.pageHMm;
    c.solutionPlace.selectedIndex = v.solutionPlace;
    c.cell.value = v.cellMm;
    c.cellSw.value = v.cellSwMm;
    c.margin.value = v.marginMm;
    c.maxWidth.value = v.maxWidthMm;
    try { if (c.font.text !== v.font) c.font.text = v.font; } catch (e) { /* ignore */ }
    c.lineWidth.value = v.lineWidth;
    for (const k of COLOUR_KEYS) {
        try { if (colourToHex(c[k].value) !== v[k]) c[k].value = RGBA8(...hexToRGB(v[k]), 255); } catch (e) { /* ignore */ }
    }
    c.pageBg.value = v.pageBg;
    c.directions.selectedIndex = v.directions;
    c.searchSize.value = v.searchSize;
    c.searchShape.selectedIndex = v.searchShape;
    c.figure.selectedIndex = v.figure;
    c.spareBoxes.selectedIndex = v.spareBoxes;
    c.spread.selectedIndex = v.spread;
    c.gridLines.value = v.gridLines;
    c.given.value = v.given;
    c.colourMode.selectedIndex = v.colourMode;
    c.useStyles.value = v.useStyles;
    c.preview.value = v.preview;
    c.previewSolution.value = v.previewSolution;
    // visibility
    c.tabGroups.forEach((g, i) => { g.isVisible = i === v.tab; });
    c.solution.isVisible = v.template === 1;
    c.solutionSw.isVisible = v.template === 2;
    c.solutionWs.isVisible = v.template === 3;
    c.cell.isVisible = v.template !== 2;
    c.cellSw.isVisible = v.template === 2;
    c.clueShade.isVisible = v.template === 2;
    c.shade.isVisible = v.template >= 1 && v.template <= 3;
    c.mark.isVisible = v.template === 3;
    c.dimCol.isVisible = v.template === 3 || v.template === 4;
    c.bgCol.isVisible = !!v.pageBg;
    c.directions.isVisible = c.searchSize.isVisible = c.gridLines.isVisible = v.template === 3;
    // a fixed grid size is always square
    c.searchShape.isVisible = v.template === 3 && !(v.searchSize > 0) && !v.figure;
    c.figure.isVisible = v.template === 3;
    // the exact fit of a solution word decides where words go, so spreading is for puzzles without one
    c.spread.isVisible = v.template === 3 && !String(v.searchSolution || '').trim();
    c.spareBoxes.isVisible = v.template === 3 && !!String(v.searchSolution || '').trim();
    c.given.isVisible = v.template === 4;
    c.previewSolution.isVisible = !!v.preview;
    c.output.isVisible = !c.editMode && !c.noOutput;
    c.outputEdit.isVisible = !!c.editMode;
    // without an open document the puzzle goes into a new one: its page size is chosen here too
    c.format.isVisible = !c.editMode && (c.noOutput || v.output === 1);
    c.pageW.isVisible = c.pageH.isVisible = c.format.isVisible && v.format === 3;
    c.gridShare.isVisible = v.template === 0 || v.template === 1 || v.template === 3;
    for (const f of c.lengths) f.refresh();
}

// ---------------------------------------------------------------------
//  PREVIEW – the puzzle page only (the solution page follows on OK)
// ---------------------------------------------------------------------
// values that do not change the puzzle page (no new preview needed)
// (unit changes the result text and the page tip, so it builds again since 0.11)
const NOT_ON_PAGE = ['tab', 'useStyles', 'format', 'pageWMm', 'pageHMm', 'solutionPlace', 'output', 'preview'];
function createPreview(doc, ctx) {
    let shown = false, lastKey = '', infoKey = '', info = null;
    const cache = {};
    function clear() {
        if (shown) { try { doc.clearPreviews(); } catch (e) { /* ignore */ } shown = false; }
        lastKey = '';
    }
    // returns { pz, info, pages } for the result text
    function update(v, T) {
        const pages = ctx.pages(v);
        const pz = puzzleFor(v, pages.page, mmToPx(doc), cache);
        const key = JSON.stringify([ctx.lang(), Object.keys(v).filter(k => NOT_ON_PAGE.indexOf(k) < 0).map(k => v[k])]);
        if (!pz.puzzle || !v.preview || v.output === 1 && !ctx.edit && !ctx.temp) {
            clear();
            if (key !== infoKey) {
                info = null;
                if (pz.puzzle) try { info = plan(doc, v, T, pz.puzzle, pages.page, null).info; } catch (e) { /* ignore */ }
                infoKey = key;
            }
            return { pz, info, pages };
        }
        if (key !== lastKey) {
            const r = buildCommand(doc, v, T, pz.puzzle, pages, ctx.hide, false);
            doc.executeCommand(r.command, true);
            shown = true;
            lastKey = infoKey = key;
            info = r.info;
        }
        return { pz, info, pages };
    }
    return { update, clear, cache };
}

function showDialog(startLang, v0, ctx, preview) {
    // the window title cannot change later, so it is the product name in every language
    const dlg = Dialog.create(TEXT.en.title + ' v' + VERSION);
    dlg.initialWidth = 420;
    dlg.isResizable = false;
    const stack = dlg.addColumn().addGroup().addColumnStack();
    const sets = {};
    for (const l of LANGS) sets[l] = buildSet(stack.addColumn(), TEXT[l], v0, ctx);
    let lang = startLang;
    ctx.lang = () => lang;
    const show = () => { for (const l of LANGS) sets[l].column.isVisible = l === lang; };
    let state = Object.assign({}, v0);
    for (const l of LANGS) writeValues(sets[l], state, false);
    show();

    function refresh() {
        let r = null;
        if (ctx.resizeTemp) try { ctx.resizeTemp(state, preview); } catch (e) { console.log('Crossword page size: ' + e); }
        try { r = preview.update(state, TEXT[lang]); } catch (e) { console.log('Crossword preview: ' + e); }
        if (r && r.info) r.info.unit = state.unit;
        const newDoc = state.output === 1 && !ctx.edit && !ctx.temp;
        for (const l of LANGS) {
            const t = r ? resultLines(TEXT[l], r.pz, r.info, newDoc ? null : r.pages) + (newDoc ? '\n' + TEXT[l].previewNew : '') : '';
            try { if (sets[l].result.text !== t) sets[l].result.text = t; } catch (e) { /* ignore */ }
        }
    }

    let busy = false, lastCode = settingsCode(state);
    function changed(fromSeedButton, resetColours) {
        if (busy) return;
        busy = true;
        try {
            const nv = readValues(sets[lang], state);
            // settings code: a pasted code sets all its settings at once; text that is not a valid
            // code stays as typed, an empty box gets the code again
            const typed = String(sets[lang].code.text || '').trim();
            let keepCode = false;
            if (typed && typed !== lastCode) {
                const fromCode = readCode(typed);
                if (fromCode) Object.assign(nv, fromCode); else keepCode = true;
            }
            if (fromSeedButton) nv.seed = (nv.seed % 9999) + 1;
            if (resetColours) { const d = defaults(lang); for (const k of COLOUR_KEYS.concat(['pageBg'])) nv[k] = d[k]; }
            if (nv.language !== state.language && LANGS[nv.language]) switchSample(nv, lang, LANGS[nv.language]);
            const sameTemplate = nv.template === state.template && nv.language === state.language;
            state = nv;
            for (const l of LANGS) writeValues(sets[l], state, l === lang && !fromSeedButton && sameTemplate);
            lastCode = settingsCode(state);
            for (const l of LANGS) {
                if (keepCode && l === lang) continue;
                try { if (sets[l].code.text !== lastCode) sets[l].code.text = lastCode; } catch (e) { /* ignore */ }
            }
            const want = LANGS[state.language] || 'en';
            if (want !== lang) { lang = want; show(); }
            refresh();
        } catch (e) {
            console.log('Crossword: ' + e);
        } finally { busy = false; }
    }
    dlg.onControlValueChangedHandler = () => changed(false);
    for (const l of LANGS) sets[l].shuffle.onClickHandler = () => changed(true);
    for (const l of LANGS) sets[l].resetColours.onClickHandler = () => changed(false, true);

    refresh();
    const ok = isOk(dlg.runModal());
    preview.clear();
    if (!ok) return null;
    try { state = readValues(sets[lang], state); } catch (e) { /* last state */ }
    return { values: state, lang };
}

// ---------------------------------------------------------------------
//  MAIN
// ---------------------------------------------------------------------
function newDocument(v) {
    const f = pageSizeMm(v);
    const o = NewDocumentOptions.createDefault();
    o.units = UnitType.Millimetre;
    o.width = f[0];
    o.height = f[1];
    o.dpi = 300;
    o.isMultiPage = true;
    o.pageCount = v.solutionPlace === 0 ? 2 : 1;
    if (v.colourMode === 2) {
        o.rasterFormat = RasterFormat.CMYKA8;
        try { o.colourProfile = ColourProfile.getDefaultForFormat(RasterFormat.CMYKA8); } catch (e) { /* default profile */ }
    }
    return Document.createFromOptions(o);
}

function finalBuild(doc, v, T, pz, pages, hide) {
    // find existing text styles first (probe steps are undone right away)
    let usable = null;
    if (v.useStyles) {
        try {
            if (!pages.page.spread.isSameNode(doc.currentSpread)) doc.executeCommand(DocumentCommand.createSetCurrentSpread(pages.page.spread));
            usable = existingStyles(doc, pages.page.spread);
        } catch (e) { console.log('Crossword styles: ' + e); usable = null; }
    }
    const r = buildCommand(doc, v, T, pz.puzzle, pages, hide, true);
    doc.executeCommand(r.command);
    // second step: settings tag on the puzzle groups (+ text styles)
    const roots = [];
    try {
        const nodes = [...r.command.newNodes];
        for (const n of nodes) {
            const d = n.userDescription;
            if (d === T.layer.puzzle || d === T.layer.solutionPage) roots.push(n);
        }
    } catch (e) { console.log('Crossword: ' + e); }
    const saved = { id: Date.now().toString(36) + Math.floor(Math.random() * 1e6).toString(36), version: VERSION, time: Date.now() };
    for (const k of SAVED_KEYS) saved[k] = v[k];
    // tags and style commands need the spread of their node as the current spread
    const cb = CompoundCommandBuilder.create();
    const start = doc.currentSpread;
    let current = start, any = false;
    for (const g of roots) {
        let sp = g;
        while (sp && !sp.isSpreadNode) sp = sp.parent;
        if (sp && !sp.isSameNode(current)) { cb.addCommand(DocumentCommand.createSetCurrentSpread(sp)); current = sp; }
        cb.addCommand(DocumentCommand.createSetTagValueForKey(Selection.create(doc, g), TAG_KEY, JSON.stringify(saved)));
        any = true;
        if (!usable || !usable.size) continue;
        for (const t of allTexts(g, [])) {
            const st = storyOf(t);
            if (!st) continue;
            const ranges = [...st.paragraphRanges];
            for (const r of ranges) {
                const name = st.getParagraphAtts(r.begin).styleName || '';
                if (!usable.has(name)) continue;
                const sel = () => {
                    if (ranges.length === 1) return t.selfSelection;
                    const s = Selection.create(doc);
                    s.addNode(t);
                    s.addSubSelectionForNode(t, TextSelection.create([new StoryRange(r.begin, r.end)]));
                    return s;
                };
                cb.addCommand(DocumentCommand.createFormatText(sel(), StoryDelta.createParagraphString(ParagraphAttStringType.StyleName, '')));
                cb.addCommand(DocumentCommand.createFormatText(sel(), StoryDelta.createParagraphString(ParagraphAttStringType.StyleName, name)));
            }
        }
    }
    if (current && start && !current.isSameNode(start)) cb.addCommand(DocumentCommand.createSetCurrentSpread(start));
    if (any) doc.executeCommand(cb.createCommand());
    return r.info;
}

function main() {
    let startLang = detectLang();
    let doc = Document.current;
    let tempDoc = null;
    let v0 = defaults(startLang);
    const ctx = { edit: false, temp: false, hide: null, near: null, lastInfo: null };

    // editing: a selected puzzle brings its settings back
    if (doc) {
        try {
            for (const n of doc.selection.nodes.toArray()) {
                const g = taggedParent(n);
                if (!g) continue;
                const s = JSON.parse(g.tagInterface.getValueForKey(TAG_KEY));
                for (const k of SAVED_KEYS) if (s[k] !== undefined) v0[k] = s[k];
                // puzzles from 0.7–0.8.1: the word search used the common solution word
                if (s.searchSolution === undefined && s.template === 3) v0.searchSolution = s.solution || '';
                // puzzles made before 0.9.1 keep their square word search grid
                if (s.searchShape === undefined) v0.searchShape = 1;
                // puzzles made before 0.9.7 keep the whole page width
                if (s.maxWidthMm === undefined) v0.maxWidthMm = 0;
                // puzzles made before 0.12 keep their spare boxes empty
                if (s.spareBoxes === undefined) v0.spareBoxes = 0;
                // puzzles made before 0.14.1 keep their packed word search in a shape with solution word
                if (s.figMix === undefined) v0.figMix = 0;
                // reopen in the language the puzzle was made in (saved since 0.8.2)
                if (LANGS[s.language]) startLang = LANGS[s.language];
                v0.language = LANGS.indexOf(startLang);
                ctx.edit = true;
                ctx.hide = findAllTagged(doc, s.id);
                const b = g.getSpreadBaseBox(false);
                let sp = g;
                while (sp && !sp.isSpreadNode) sp = sp.parent;
                ctx.near = { spread: sp || doc.currentSpread, x: b.x + b.width / 2 };
                break;
            }
        } catch (e) { console.log('Crossword: ' + e); }
    } else {
        // no document open: start a new one (closed again on Cancel)
        tempDoc = doc = newDocument(v0);
        ctx.temp = true;
    }
    // a selected curve, shape or text can become the shape of a word search (0.11)
    if (!ctx.edit && !tempDoc) try { ctx.figureBits = captureFigure(doc); } catch (e) { ctx.figureBits = ''; }
    // a new puzzle starts with the settings of the newest puzzle in this document (words, title,
    // solution word and layout no. stay the sample)
    if (!ctx.edit && !tempDoc) {
        let last = null;
        try { last = newestSettings(doc); } catch (e) { console.log('Crossword: ' + e); }
        if (last) {
            if (LANGS[last.language]) startLang = LANGS[last.language];
            v0 = defaults(startLang);
            for (const k of CARRY_KEYS) if (last[k] !== undefined) v0[k] = last[k];
        }
    }
    v0.output = 0;
    // length units: those of the open document (a new document started by the script: mm, changeable)
    if (!tempDoc) v0.unit = docUnitIndex(doc);
    ctx.choice = choosePage(doc, ctx.near, ctx.hide);
    // slider range of Max. width: up to the page width (at least 220 mm, Letter + margins)
    try { ctx.widthTop = Math.max(220, Math.ceil(ctx.choice.page.w / mmToPx(doc))); } catch (e) { ctx.widthTop = 500; }
    ctx.pages = v => targetPages(doc, v, ctx.choice);
    // no document open: the new document takes the page size chosen in the dialog (0.9.11)
    if (tempDoc) {
        let shownSize = pageSizeMm(v0).join('x');
        ctx.resizeTemp = (v, preview) => {
            const f = pageSizeMm(v), mm = mmToPx(doc);
            if (f.join('x') === shownSize) return;
            preview.clear();
            for (const sp of doc.spreads) {
                for (let i = 0; i < Math.max(1, num(sp.pageCount, 1)); i++) {
                    const pdp = PageDocumentProperties.create();
                    pdp.dimensions = { width: f[0] * mm, height: f[1] * mm };
                    doc.setPageDocumentProperties(sp, i, pdp);
                }
            }
            shownSize = f.join('x');
            ctx.choice = choosePage(doc, null, null);
        };
    }

    const preview = createPreview(doc, ctx);
    const res = showDialog(startLang, v0, ctx, preview);
    if (!res) {
        if (tempDoc) try { tempDoc.close(); } catch (e) { /* ignore */ }
        return;
    }
    const v = res.values, T = TEXT[res.lang];
    try {
        let target = doc, pages;
        if (v.output === 1 && !ctx.edit && !tempDoc) {
            target = newDocument(v);
            pages = targetPages(target, v, choosePage(target, null, null));
        } else pages = targetPages(doc, v, ctx.choice);
        const pz = puzzleFor(v, pages.page, mmToPx(target), {});
        if (!pz.puzzle) { say(T.noWords); return; }
        finalBuild(target, v, T, pz, pages, target === doc ? ctx.hide : null);
    } catch (e) {
        say(T.failed + e);
    }
}

main();
