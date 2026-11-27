SEG = {"0":"abcdef","1":"bc","2":"abged","3":"abgcd","4":"fgbc","5":"afgcd","6":"afgedc","7":"abc","8":"abcdefg","9":"abcdfg","-":"g"," ":""}
def digit(ch, x, y, w=34, h=60, t=7, on="#1f2a12", off="rgba(31,42,18,.08)", skew=-6):
    s = SEG.get(ch, "")
    hh = h/2
    def hseg(cx, cy): return f"M{cx+t/2},{cy} l{t/2},{-t/2} h{w-2*t} l{t/2},{t/2} l{-t/2},{t/2} h{-(w-2*t)} z"
    def vseg(cx, cy): return f"M{cx},{cy+t/2} l{t/2},{t/2} v{hh-2*t} l{-t/2},{t/2} l{-t/2},{-t/2} v{-(hh-2*t)} z"
    segs = {"a": hseg(x, y), "g": hseg(x, y+hh), "d": hseg(x, y+h),
            "f": vseg(x+t/2, y), "b": vseg(x+w-t/2, y), "e": vseg(x+t/2, y+hh), "c": vseg(x+w-t/2, y+hh)}
    return "".join(f'<path d="{d}" fill="{on if k in s else off}" transform="skewX({skew})" style="transform-origin:{x}px {y+h}px"/>' for k, d in segs.items())
def number(text, x, y, w=34, h=60, t=7, gap=10, **kw):
    out, cx = [], x
    for ch in text:
        if ch == ":":
            c = kw.get("on", "#1f2a12")
            out.append(f'<rect x="{cx+2}" y="{y+h*0.28}" width="{t}" height="{t}" fill="{c}"/><rect x="{cx+2}" y="{y+h*0.66}" width="{t}" height="{t}" fill="{c}"/>')
            cx += t + gap
            continue
        out.append(digit(ch, cx, y, w, h, t, **kw)); cx += w + gap
    return "".join(out)
