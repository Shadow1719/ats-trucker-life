// 7-segment digits as SVG (same drawing as docs/ui_v7/seg.py)
const SEG = (() => {
  const MAP = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg",
    "9": "abcdfg", "-": "g", " ": ""};
  function digit(ch, x, y, w, h, t, on, off) {
    const s = MAP[ch] ?? "", hh = h / 2;
    const hs = (cx, cy) => `M${cx + t / 2},${cy} l${t / 2},${-t / 2} h${w - 2 * t} l${t / 2},${t / 2} l${-t / 2},${t / 2} h${-(w - 2 * t)} z`;
    const vs = (cx, cy) => `M${cx},${cy + t / 2} l${t / 2},${t / 2} v${hh - 2 * t} l${-t / 2},${t / 2} l${-t / 2},${-t / 2} v${-(hh - 2 * t)} z`;
    const segs = {a: hs(x, y), g: hs(x, y + hh), d: hs(x, y + h), f: vs(x + t / 2, y), b: vs(x + w - t / 2, y), e: vs(x + t / 2, y + hh), c: vs(x + w - t / 2, y + hh)};
    return Object.entries(segs).map(([k, d]) => `<path d="${d}" fill="${s.includes(k) ? on : off}" transform="skewX(-6)" style="transform-origin:${x}px ${y + h}px"/>`).join("");
  }
  return function number(text, {w = 34, h = 60, t = 7, gap = 10, on = "#1f2a12", off = "rgba(31,42,18,.08)"} = {}) {
    let out = "", cx = 4;
    for (const ch of String(text)) {
      if (ch === ":" || ch === ".") {
        out += ch === ":" ? `<rect x="${cx + 2}" y="${h * .28}" width="${t}" height="${t}" fill="${on}"/><rect x="${cx + 2}" y="${h * .66}" width="${t}" height="${t}" fill="${on}"/>`
          : `<rect x="${cx + 1}" y="${h - t / 2}" width="${t}" height="${t}" fill="${on}"/>`;
        cx += t + gap; continue;
      }
      out += digit(ch, cx, 4, w, h, t, on, off); cx += w + gap;
    }
    return `<svg width="${cx + 6}" height="${h + 12}" style="overflow:visible">${out}</svg>`;
  };
})();
