# -*- coding: utf-8 -*-
"""구 CASP(CASP69) 선박 DEFINE(.def) 읽기 — 파일 안의 고정 위치를 그대로 읽는다 (어림짐작 없음).

    from casp_def import ship
    s = ship("SKNT")      # 또는 ship(r"C:\\...\\SKNT.def")

돌려주는 것
    ver    파일 형식 (6.00 · 6.10 · 6.30 / 6.50 · 6.60)
    name   선명
    nb, nh, dh   베이 수, 해치 수, 거주구 앞(선수 쪽)에 있는 해치 수
    arr    General plan 배치 [(첫 베이 차례, 끝 베이 차례, x, y, 종류)] — 선수부터. 종류 5 = 20'·40' 해치(베이 3 개), 2 = 20' 한 베이, 3 = 40' 한 베이
    bays   DEFINE 에 적힌 차례(시퀀스)대로 [{seq, bay, hatch, covers, hold_cols, deck_cols, slots}]
             slots   [(로우, 티어, 값, 열 자리)]  값은 비트 합: 1 칸 · 2 리퍼 플러그 · 4 40' 전용
             covers  해치커버 판마다 {deck:(열 자리 시작, 끝), hold:(시작, 끝), x:(그림 시작, 끝), x2:(그림 시작, 끝 — 둘째 값)}
                     DEFINE 은 자리마다 값을 둘 적는다(cCASP 이름: hatchCoverPosition 의 아래 · 위 바이트). 거의 모든 배는 두 값이 같고,
                     여는 순서가 있는 배만 이음 쪽 값이 달라 덮개가 비스듬히 겹쳐 그려진다 → cover_order()
             hold_cols / deck_cols   {열 자리: 로우 번호}
    warn   읽으면서 이상했던 것

파일 구조 (cCASP 가 내려 주는 구조 JSON 과 같은 값을 찾아 맞춘 것 · 2026-12)
                         6.00 ~ 6.30        6.50 · 6.60
    칸 표(short)         0x1F4, 20 x 20     0x2BC, 26 x 26      베이마다 한 장, [줄(티어) * W + 열]
    베이 기록            0xEC54, 144 B      0x212DC, 189 B      이름 · 해치 번호 · 덮개 수 · 덮개 그림 자리 · 홀드 열 · 갑판 열
    이름표               0x15BF3, 120 B     0x2EE64, 234 B      [홀드 로우][티어][갑판 로우] — 칸 표의 열 · 줄 자리와 같은 자리
    General plan 배치    0x1D588            0x3F3B8             9 B x 30
    머리 (해치 수 · 거주구 · 베이 수)  0x90   0x9A
"""
import os, re, struct

DEF_DIRS = [r"C:\Program Files (x86)\CASP69\Define",
            os.path.join(os.path.expanduser("~"), "Desktop", "222Define"),
            os.path.join(os.path.expanduser("~"), "Desktop", "CASP69", "Define")]
SLOT = (1, 3, 5, 7)


def find(code):
    """그 선박 코드의 .def 경로 (없으면 None). 여러 폴더에 있으면 가장 나중에 고친 것."""
    best = None
    for d in DEF_DIRS:
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn.lower() == code.lower() + ".def":
                p = os.path.join(d, fn)
                if os.path.getsize(p) > 1000 and (best is None or os.path.getmtime(p) > os.path.getmtime(best)):
                    best = p
    return best


def _fmt(d):
    ver = re.search(r"(\d\.\d\d)", d[:64].decode("latin-1")).group(1)
    if ver >= "6.50":
        return dict(ver=ver, new=True, W=26, grid=0x2BC, text=0x2EE64, tl=234, cw=3, rec=0x212DC, st=0xBD,
                    hatch=7, pos=0x59, hold=0x79, deck=0x99, ncov=8, arr=0x3F3B8, cnt=0x9A, name=(0x36, 0x54))
    return dict(ver=ver, new=False, W=20, grid=0x1F4, text=0x15BF3, tl=120, cw=2, rec=0xEC54, st=0x90,
                hatch=6, pos=0x48, hold=0x60, deck=0x78, ncov=6, arr=0x1D588, cnt=0x90, name=(0x36, 0x54))


def _labels(d, f, i):
    r = d[f["text"] + f["tl"] * i: f["text"] + f["tl"] * (i + 1)].decode("latin-1")
    k, w = f["tl"] // 3, f["cw"]
    g = lambda s: [s[j:j + w].strip() for j in range(0, k, w)]
    return g(r[:k]), g(r[k:2 * k]), g(r[2 * k:])


def ship(code_or_path):
    path = code_or_path if os.path.exists(code_or_path) else find(code_or_path)
    if not path:
        raise FileNotFoundError("no .def for %s" % code_or_path)
    d = open(path, "rb").read()
    f = _fmt(d)
    W = f["W"]
    nh, dh, nb = struct.unpack_from("<3h", d, f["cnt"])
    if not (0 < nb <= (100 if f["new"] else 75)):
        raise ValueError("bay count %r" % nb)
    arr = []
    for k in range(30):
        s, e, x, y, kind = struct.unpack_from("<4hB", d, f["arr"] + 9 * k)
        if s > 0 and s <= e <= nb:
            arr.append((s, e, x, y, kind))
    labs, vote = [], {}
    for i in range(nb):
        hr, tl, dr = _labels(d, f, i)
        labs.append((hr, tl, dr))
        for T, t in enumerate(tl):
            if t.isdigit():
                vote.setdefault(T, {}).setdefault(int(t), 0)
                vote[T][int(t)] += 1
    common = {T: max(v, key=v.get) for T, v in vote.items()}   # 줄 자리 → 티어 (40' 베이처럼 이름표가 덜 적힌 베이를 메움)
    bays, warn = [], []
    for i in range(nb):
        o = f["rec"] + f["st"] * i
        r = d[o:o + f["st"]]
        name = r[:f["hatch"]].decode("latin-1").strip()[:2]
        if not name.isdigit():
            warn.append("bay name %r at %d" % (name, i + 1))
            continue
        hr, tl, dr = labs[i]
        g = struct.unpack_from("<%dh" % (W * W), d, f["grid"] + i * W * W * 2)
        hatch = struct.unpack_from("<h", r, f["hatch"])[0]
        ncov = r[f["hatch"] + 2]
        covers = []
        for k in range(min(ncov, f["ncov"])):
            p = r[f["pos"] + 4 * k: f["pos"] + 4 * k + 4]
            a = r[f["hold"] + 4 * k: f["hold"] + 4 * k + 4]
            b = r[f["deck"] + 4 * k: f["deck"] + 4 * k + 4]
            covers.append(dict(deck=(b[0], b[2]), hold=(a[0], a[2]), x=(p[0], p[2]), x2=(p[1], p[3])))
        slots = []
        for T in range(W):
            for R in range(W):
                v = g[T * W + R]
                if v not in SLOT:
                    continue
                t = int(tl[T]) if tl[T].isdigit() else common.get(T)
                if t is None:
                    warn.append("%s: no tier for line %d" % (name, T))
                    continue
                rows = hr if t < 50 else dr
                if not rows[R].isdigit():
                    warn.append("%s: no row at col %d tier %02d" % (name, R, t))
                    continue
                slots.append((int(rows[R]), t, v, R))
        bays.append(dict(seq=i + 1, bay=int(name), hatch=hatch, covers=covers,
                         hold_cols={R: int(x) for R, x in enumerate(hr) if x.isdigit()},
                         deck_cols={R: int(x) for R, x in enumerate(dr) if x.isdigit()}, slots=slots))
    name = re.sub(r"\s+", " ", d[f["name"][0]:f["name"][1]].decode("latin-1")).strip()
    return dict(ver=f["ver"], path=path, name=name, nb=nb, nh=nh, dh=dh, arr=arr, bays=bays, warn=warn)


def cover_rows(b):
    """한 베이의 해치커버를 로우 번호로: [(갑판 로우들, 홀드 로우들)] — 좌현부터 판 차례대로.
    홀드 열 범위는 DEFINE 에 실제 열보다 한 칸 넓게 적힌 배가 있어, 그 베이에 있는 열만 남긴다."""
    out = []
    for c in b["covers"]:
        dk = [b["deck_cols"][x] for x in range(c["deck"][0], c["deck"][1] + 1) if x in b["deck_cols"]]
        hd = [b["hold_cols"][x] for x in range(c["hold"][0], c["hold"][1] + 1) if x in b["hold_cols"]]
        out.append((dk, hd))
    return out


def cover_order(b):
    """해치커버 여는 순서 — 이웃한 두 판의 이음마다 1 = 좌현 쪽 판 먼저, 2 = 우현 쪽 판 먼저, 0 = 순서 없음(따로 들림).
    이음이 비스듬한 배: 둘째 값(윗변)이 첫째 값(아랫변)보다 옆 판 쪽으로 더 나간 판이 옆 판의 가장자리를 덮고 있어 먼저 들어야 한다.
    어느 값이 윗변인지는 SKNT 로 맞춤: DEFINE 은 좌현 판의 둘째 값이 더 길고, 팀 매뉴얼 그림은 좌현 판 윗입술이 우현 판 위 · "PORT FIRST"."""
    sg = lambda v: (v > 0) - (v < 0)
    out = []
    for a, c in zip(b["covers"], b["covers"][1:]):
        s = sg(a["x2"][1] - a["x"][1]) + sg(c["x2"][0] - c["x"][0])
        out.append(1 if s > 0 else 2 if s < 0 else 0)
    return out


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    s = ship(sys.argv[1])
    print(s["ver"], s["name"], "| bays", s["nb"], "hatches", s["nh"], "deckhouse after hatch", s["dh"], "|", s["path"])
    print("arrangement:", [(a[0], a[1], a[2], a[4]) for a in s["arr"]])
    for b in s["bays"]:
        print("  seq %2d  BAY %02d  hatch %2d  slots %3d  covers %s" % (
            b["seq"], b["bay"], b["hatch"], len(b["slots"]),
            " | ".join("deck %s / hold %s" % (" ".join("%02d" % x for x in dk), " ".join("%02d" % x for x in hd)) for dk, hd in cover_rows(b))
            + ("   order %s" % cover_order(b) if any(cover_order(b)) else "")))
    if s["warn"]:
        print("warn:", s["warn"][:10])
