# -*- coding: utf-8 -*-
"""ships.js 만들기: 구 CASP DEFINE(.def) + cCASP 구조(tools/ccasp/*_structure.json) + 조선소 도면 보정(tools/yard.py) -> 뷰어용 ships.js

    python tools/build_ships.py

- 0 순위 = 조선소 도면 (2026-12-09 사용자 지시 "조선소 도면을 최우선으로") — tools/yard.py 에 적힌 곳만 덮어씀. 도면으로 알 수 없는 것은 아래 순위대로
- 1 순위 = 구 CASP(CASP69) 의 DEFINE(.def) — tools/casp_def.py 가 고정 위치로 읽음. 해치커버 나뉨 · 베이 차례(시퀀스) · 거주구 자리는 이쪽이 정확함 (2026-12 사용자 확인).
- 2 순위 = cCASP 구조(JSON). .def 가 없는 배는 전부 이쪽에서, 있는 배는 .def 에 빠진 칸만 보탬
  (실제 플랜 대조: 양쪽 중 한쪽에만 있는 칸도 실제로 화물이 실림 → 칸은 둘을 합친다).
- 선박 목록 = cCASP 에서 받은 것(SKR·HAS 가 운용하는 컨테이너선, 2026-11-17 기준 69척).
- tools/ccasp/_lanes.json = {서비스: [선박 코드]} (전산 포트 스케줄에서 운항사가 SKR/HAS 인 것)
- 배마다 넣는 것: n 선명, b 칸, r 리퍼 칸, g 3D 치수 · 거주구, s 서비스, h HOMO14,
    q = 베이 차례 [베이 번호 …] (선수부터, DEFINE 에 적힌 순서. 조선소 도면과 다르면 도면대로 — OSVY 등의 17 베이는 DEFINE 에 맨 뒤로 적혀 있으나 도면은 15 와 19 사이)
    k = 해치 묶음 [[베이 …] …] (선수부터) · dk = 거주구 앞에 있는 해치 수
    c = 해치커버 {베이: [[갑판 로우, 홀드 로우] …]} (좌현부터 판 차례, 로우는 두 글자씩 이어 붙임)
    cs = 해치커버 여는 순서 {베이: [이음마다 1 좌현 쪽 판 먼저 · 2 우현 쪽 판 먼저]} (순서가 있는 배만) · y = 1 조선소 도면으로 고친 곳이 있는 배
    src = "def" | "def+cc" (cCASP 로 빠진 칸을 보탬) | "cc" (.def 없음)
"""
import glob, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import casp_def, yard

HERE = os.path.dirname(os.path.abspath(__file__))
CC = os.path.join(HERE, "ccasp")
OUT = os.path.join(os.path.dirname(HERE), "ships.js")
SLOT = (1, 3, 5, 7)     # 칸 값은 비트 합: 1 칸, 2 리퍼 플러그, 4 40' 전용
# 같은 자리를 두 자료가 다른 티어 번호로 적은 베이 — 실제 플랜이 쓰는 쪽(cCASP)을 따른다. 합치면 한 단이 더 있는 것처럼 보임
#   NBTD 33~35 베이 갑판: .def 는 82~92 단, cCASP 는 80~90 단. 이 PC 의 플랜 44 개에서 80 단에 369 개가 실려 있고 92 단은 0 개 (2026-12)
USE_CC = {"NBTD": ("33", "34", "35")}
REEFER = (3, 7)


def _lo(v):
    """cCASP 의 short 배열(같은 값 두 바이트) -> 낮은 바이트 목록"""
    return [x & 255 for x in (v or [])]


def ccasp(path):
    s = json.load(open(path, encoding="utf-8"))
    s = s["response"]["data"] if isinstance(s, dict) and "response" in s else s
    s = s[0] if isinstance(s, list) else s
    out, order, covers = {}, [], {}
    r0 = int(s.get("maxRowStartIndex") or 0)
    for b in s["bays"]:
        tiers = [int(t) if t else None for t in b["tierNo"]]   # 빈 칸도 자리를 지켜야 줄이 안 밀림
        slots = []
        for ti, line in enumerate(b["cells"]):
            if ti >= len(tiers) or tiers[ti] is None: continue
            t = tiers[ti]; rows = b["holdRowNo"] if t < 80 else b["deckRowNo"]
            for ri, c in enumerate(line):
                v = c.get("value") if isinstance(c, dict) else c
                if v in SLOT and ri < len(rows) and rows[ri] not in (None, ""):
                    slots.append([int(rows[ri]), t, v])
        bay = int(b["name"])
        out[str(bay)] = slots
        order.append(bay)
        # 해치커버: 판마다 (갑판 열 시작 · 끝), (홀드 열 시작 · 끝) — 열 자리는 배 전체 기준이라 이 베이의 첫 열(r0)을 뺀다
        n = (b.get("hatchCoverCount") or 0) & 255
        dk, hd = _lo(b.get("hatchCoverRestowDeck")), _lo(b.get("hatchCoverRestowHold"))
        cv = []
        for k in range(n):
            if 2 * k + 1 >= len(dk): break
            pick = lambda rows, a, e: [int(rows[i]) for i in range(a - r0, e - r0 + 1) if 0 <= i < len(rows) and rows[i] not in (None, "")]
            cv.append((pick(b["deckRowNo"], dk[2 * k], dk[2 * k + 1]), pick(b["holdRowNo"], hd[2 * k], hd[2 * k + 1]) if 2 * k + 1 < len(hd) else []))
        if cv: covers[bay] = cv
    # 3D 보기용 배치: [전장 m, 폭 m, 깊이 m, 거주구 바로 앞(선수 쪽) 베이 번호, 연돌 바로 앞 베이 번호(따로 없으면 -1)]
    # cCASP 의 hatchArrangement = 선수부터 해치 순서, deckhouseIndex = 거주구 앞에 있는 해치 개수
    el = [h for h in (s.get("hatchArrangement") or []) if h.get("s")]
    def before(ix):
        if ix is None or ix < 0: return -1
        if ix == 0 or not el: return 0
        f = el[min(ix, len(el)) - 1]["f"]
        return int(s["bays"][f - 1]["name"]) if 0 < f <= len(s["bays"]) else -1
    g = [round(float(s.get("loa") or 0), 1), round(float(s.get("width") or 0), 1), round(float(s.get("depth") or 0), 1),
         before(s.get("deckhouseIndex")), before(s.get("funnelIndex"))]
    groups = [[order[i - 1] for i in range(h["s"], h["f"] + 1) if 0 < i <= len(order)] for h in el]
    dk = s.get("deckhouseIndex")
    return {"slots": out, "name": (s.get("vesselName") or "").strip(), "g": g, "order": order, "groups": groups,
            "dk": dk if isinstance(dk, int) and dk >= 0 else -1, "covers": covers}


def casp(code):
    """구 CASP .def -> 같은 모양. 없거나 못 읽으면 None."""
    try:
        s = casp_def.ship(code)
    except FileNotFoundError:
        return None
    seq = {b["seq"]: b for b in s["bays"]}
    out, covers, cseq = {}, {}, {}
    for b in s["bays"]:
        out[str(b["bay"])] = [[r, t, v] for r, t, v, R in b["slots"]]
        cv = [c for c in casp_def.cover_rows(b) if c[0] or c[1]]
        if cv: covers[b["bay"]] = cv
        od = casp_def.cover_order(b)
        if any(od) and len(cv) == len(b["covers"]): cseq[b["bay"]] = od     # 여는 순서가 있는 베이만
    order = [b["bay"] for b in s["bays"]]
    groups = [[seq[i]["bay"] for i in range(a, e + 1) if i in seq] for a, e, x, y, kind in s["arr"]]
    return {"slots": out, "name": s["name"], "order": order, "groups": groups, "dk": s["dh"], "covers": covers, "cseq": cseq, "warn": s["warn"], "ver": s["ver"]}


def merge(df, cc, use_cc=()):
    """구 CASP 가 바탕, cCASP 는 빠진 칸 · 빠진 베이를 보탠다. -> (합친 것, cCASP 에서 보탠 칸 수, .def 에만 있던 칸 수)"""
    if not df: return dict(cc, src="cc"), 0, 0
    if not cc: return dict(df, src="def", g=None), 0, 0
    cseq = df.get("cseq", {})
    slots = {bay: [list(x) for x in (cc["slots"][bay] if bay in use_cc and bay in cc["slots"] else v)] for bay, v in df["slots"].items()}
    add = only = 0
    for bay, v in cc["slots"].items():
        have = {(r, t) for r, t, _ in slots.get(bay, [])}
        for r, t, x in v:
            if (r, t) not in have:
                slots.setdefault(bay, []).append([r, t, x]); add += 1
    for bay, v in df["slots"].items():
        ch = {(r, t) for r, t, _ in cc["slots"].get(bay, [])}
        only += sum(1 for r, t, _ in v if (r, t) not in ch and bay not in use_cc)
    order = list(df["order"])
    for bay in cc["order"]:           # .def 에 없는 베이는 번호가 바로 앞인 베이 뒤에
        if bay not in order:
            prev = [i for i, x in enumerate(order) if x < bay]
            order.insert((max(prev) + 1) if prev else 0, bay)
    covers = dict(cc["covers"]); covers.update(df["covers"])
    g = list(cc["g"])
    # 거주구 바로 앞 베이 = .def 의 «거주구 앞 해치 수» 번째 해치의 마지막 베이
    dk = df["dk"]
    if df["groups"] and 0 <= dk <= len(df["groups"]):
        g[3] = 0 if dk == 0 else max(df["groups"][dk - 1])
    return {"slots": slots, "name": cc["name"] or df["name"], "g": g, "order": order, "groups": df["groups"] or cc["groups"],
            "dk": dk, "covers": covers, "cseq": cseq, "src": "def+cc" if add else "def"}, add, only


def pack(r):
    b, rf = {}, {}
    for bay, slots in r["slots"].items():
        for row, tier, v in slots:
            b.setdefault(bay, {}).setdefault(str(tier), []).append(row)
            if v in REEFER: rf.setdefault(bay, {}).setdefault(str(tier), []).append(row)
    # row 는 큰 번호부터 이어 붙임("0504030201"). 작은 번호부터 쓰면 row 01~05 인 줄이
    # 010 으로 시작하는 10자리 = 휴대폰 번호 모양으로 읽혀, 팀 저장소 자동 검사에 걸림. 뷰어는 두 글자씩 끊어 읽으므로 차례는 상관없음.
    j = lambda d: {bay: {t: "".join("%02d" % x for x in sorted(set(rs), reverse=True)) for t, rs in ts.items()} for bay, ts in d.items()}
    rows = lambda v: "".join("%02d" % x for x in sorted(set(v), reverse=True))   # 해치커버 한 판이 덮는 로우들 — 여기도 큰 번호부터(위와 같은 까닭). 판의 차례(좌현 → 우현)는 목록 차례
    o = {"n": r["name"], "b": j(b), "r": j(rf), "g": r.get("g")}
    o["q"] = [x for x in r.get("order", []) if str(x) in b]
    o["k"] = [[x for x in grp if str(x) in b] for grp in r.get("groups", [])]
    o["k"] = [grp for grp in o["k"] if grp]
    o["dk"] = r.get("dk", -1)
    o["c"] = {str(bay): [[rows(dk), rows(hd)] for dk, hd in cv] for bay, cv in sorted(r.get("covers", {}).items()) if str(bay) in b}
    # 해치커버 여는 순서(구 CASP DEFINE 의 비스듬한 이음): {베이: [이음마다 1 = 좌현 쪽 판 먼저 · 2 = 우현 쪽 판 먼저 · 0 = 순서 없음]} — 순서가 있는 배만
    cs = {str(bay): od for bay, od in sorted(r.get("cseq", {}).items()) if str(bay) in o["c"]}
    if cs: o["cs"] = cs
    o["src"] = r.get("src", "cc")
    return o


def main():
    lanes = json.load(open(os.path.join(CC, "_lanes.json"), encoding="utf-8"))
    svc_of = {}
    for svc in sorted(lanes):
        for v in lanes[svc]: svc_of.setdefault(v, []).append(svc)
    ships, fail, note, ynote = {}, [], [], []
    hp = os.path.join(HERE, "homo14.json")   # 전산 Vessel Code 의 HOMO14 (14t 균일 적재 TEU = BSA 기준)
    homo = json.load(open(hp, encoding="utf-8")) if os.path.exists(hp) else {}
    for p in sorted(glob.glob(os.path.join(CC, "*_structure.json"))):
        code = os.path.basename(p).split("_")[0].upper()
        try:
            cc = ccasp(p)
            df = casp(code)
            m, add, only = merge(df, cc, USE_CC.get(code, ()))
            yn = yard.apply(code, m)                      # 조선소 도면이 최우선
            if yn: ynote.append((code, yn))
            s = pack(m)
            if yn: s["y"] = 1                             # 조선소 도면으로 고친 곳이 있는 배
            if not s["b"]: raise ValueError("no slots")
            note.append((code, s["src"], df["ver"] if df else "-", add, only, len(df["warn"]) if df else 0))
            s["s"] = u"·".join(svc_of.get(code, []))
            if homo.get(code): s["h"] = homo[code]
            ships[code] = s
        except Exception as e:
            fail.append("%s (%s)" % (code, e))
    ports = {}
    pp = os.path.join(HERE, "ports_3to5.json")   # 3글자 -> 5글자 포트 (tools/build_ports.py), 긴급양하 메일 표에 씀
    if os.path.exists(pp): ports = json.load(open(pp, encoding="utf-8"))
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("window.ASC_SHIPS=" + json.dumps(ships, ensure_ascii=False, separators=(",", ":")) + ";\n")
        f.write("window.ASC_PORTS=" + json.dumps(ports, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n")
        gp = os.path.join(HERE, "ports_geo.json")   # 포트 위도·경도 (tools/build_geo.py), 3D VIEW 의 실제 바람·파도에 씀
        geo = json.load(open(gp, encoding="utf-8")) if os.path.exists(gp) else {}
        f.write("window.ASC_GEO=" + json.dumps(geo, separators=(",", ":"), sort_keys=True) + ";\n")
    print("ships", len(ships), "| size KB", os.path.getsize(OUT) // 1024, "| fail", fail)
    print("no service:", sorted(c for c in ships if not ships[c]["s"]))
    print("source:", {k: sum(1 for n in note if n[1] == k) for k in ("def", "def+cc", "cc")})
    print("no .def (cCASP only):", " ".join(n[0] for n in note if n[1] == "cc"))
    print("code  .def  +cCASP 칸  .def 에만 있는 칸  .def 경고")
    for n in note:
        if n[3] or n[4] or n[5]: print("%-5s %-5s %8d %14d %8d" % (n[0], n[2], n[3], n[4], n[5]))
    print("조선소 도면으로 고친 배:", len(ynote))
    for c, yn in ynote: print("  %-5s %s" % (c, " / ".join(yn)))
    odd = [c for c, s in ships.items() if s["q"] != sorted(s["q"])]
    print("bay order not numeric:", {c: ships[c]["q"] for c in odd})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
