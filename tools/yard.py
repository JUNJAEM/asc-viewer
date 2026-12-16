# -*- coding: utf-8 -*-
"""조선소 도면으로 고치는 곳 — 우선순위: 조선소 도면 > 구 CASP DEFINE > cCASP  (2026-12-09 사용자 지시 "조선소 도면을 최우선으로")

build_ships.py 가 구 CASP · cCASP 를 합친 뒤 apply() 를 불러 여기 적힌 곳만 덮어쓴다.
- 도면(조선소 GA · 컨테이너 적부도 · 중앙단면, 선급 승인 CSM, 조선소 설명서)에 그려지거나 적힌 것만 고친다.
  도면으로 알 수 없는 것(판 수, 이음 자리, 판이 나뉘는 방향)은 구 CASP 그대로 둔다.
- "반 걸침": 맨 바깥 줄 컨테이너가 안쪽 발만 커버에 얹힌 것. 커버를 열려면 들어내야 하므로 커버 위로 적는다.
- 근거 도면은 팀 서버 \\\\Pusserver\\부산운영팀 (운항\\STOWAGE MANUAL, SHIP'S PARTICULAR, SINOKOR 모선 정보).
  판독 기록 = 2026-12-09 해치커버 전면조사(A1~A6). 아래 줄마다 근거를 적는다.
- 자매선: 그 배 이름의 도면이 없어도, 도면의 호선 범위에 들거나 구 CASP 자료(칸 · 커버 · 베이 차례)가 도면 선박과 같은 배에는 같이 적용했다(«자매»로 표시).

고치는 일
    house(bay)                 거주구 = 그 베이가 든 해치 바로 뒤
    move(bay, after)           그 베이(와 그 해치 묶음)를 after 베이 뒤로
    add_bay(bay, rows, tiers, after)   갑판 전용 베이를 보탬
    drop(bays, rows)           그 로우는 커버 위가 아님
    add(bays, port, stbd)      그 로우도 커버 위 (좌현 쪽 판 / 우현 쪽 판에)
    merge1(bays)               여러 판 → 한 판
    split(bays)                한 판 → 좌현 판(짝수 로우) · 우현 판(00 + 홀수 로우)
    nocover(bays)              그 베이에는 해치커버가 없음
    zero_port(bays)            두 판 커버의 이음을 00 과 01 사이로 (00 로우는 좌현 판)

도면이 아니라 사용자가 정해 준 것도 여기 적는다(«사용자 지시»로 표시) — 도면과 같은 자리에서 덮어쓴다.
"""


def B(a, b):
    """a ~ b 사이에 있는 베이 번호 전부 (20' 홀수 · 40' 짝수)"""
    return list(range(a, b + 1))


def _key(d, bay):
    for k in d:
        if int(k) == bay:
            return k
    return None


def house(m, bay):
    for i, g in enumerate(m["groups"]):
        if bay in g:
            m["dk"] = i + 1
            if m.get("g"):
                m["g"] = list(m["g"]); m["g"][3] = max(g)
            return
    raise ValueError("house: no group with bay %s" % bay)


def move(m, bay, after):
    o = [x for x in m["order"] if x != bay]
    o.insert(o.index(after) + 1, bay); m["order"] = o
    gs = [g for g in m["groups"] if bay not in g]
    mine = [g for g in m["groups"] if bay in g]
    if mine:
        i = next(i for i, g in enumerate(gs) if after in g)
        gs[i + 1:i + 1] = mine; m["groups"] = gs


def add_bay(m, bay, rows, tiers, after):
    if str(bay) in m["slots"]:
        return
    m["slots"][str(bay)] = [[r, t, 1] for t in tiers for r in rows]
    o = list(m["order"]); o.insert(o.index(after) + 1, bay); m["order"] = o


def _each(m, bays):
    for bay in bays:
        k = _key(m["covers"], bay)
        if k is not None:
            yield k, [(list(d), list(h)) for d, h in m["covers"][k]]


def drop(m, bays, rows):
    for k, cv in _each(m, bays):
        m["covers"][k] = [([r for r in d if r not in rows], h) for d, h in cv]


def add(m, bays, port=(), stbd=()):
    for k, cv in _each(m, bays):
        have = {r for r, t, v in m["slots"].get(str(int(k)), []) if t >= 50}
        if int(k) % 2 == 0:                               # 40' 베이의 칸은 앞뒤 20' 베이 칸으로도 본다
            for nb in (int(k) - 1, int(k) + 1):
                have |= {r for r, t, v in m["slots"].get(str(nb), []) if t >= 50}
        for r in port:
            if r in have and all(r not in d for d, h in cv): cv[0][0].append(r)
        for r in stbd:
            if r in have and all(r not in d for d, h in cv): cv[-1][0].append(r)
        m["covers"][k] = cv


def merge1(m, bays):
    for k, cv in _each(m, bays):
        m["covers"][k] = [(sorted({r for d, h in cv for r in d}), sorted({r for d, h in cv for r in h}))]
        m.get("cseq", {}).pop(_key(m.get("cseq", {}), int(k)), None)


def split(m, bays):
    for k, cv in _each(m, bays):
        if len(cv) != 1:
            continue
        d, h = cv[0]
        p = lambda v: [r for r in v if r and r % 2 == 0]
        s = lambda v: [r for r in v if r == 0 or r % 2 == 1]
        m["covers"][k] = [(p(d), p(h)), (s(d), s(h))]


def zero_port(m, bays):
    for k, cv in _each(m, bays):
        if len(cv) != 2:
            continue
        for i in (0, 1):                                  # 갑판 로우 · 홀드 로우 둘 다
            if 0 in cv[1][i]:
                cv[1][i].remove(0)
                if 0 not in cv[0][i]: cv[0][i].append(0)
        m["covers"][k] = cv


def nocover(m, bays):
    for bay in bays:
        k = _key(m["covers"], bay)
        if k is not None:
            del m["covers"][k]


SW = "SWAL SWAT SWBT SWCG SWCP SWDN SWIC SWMM SWPC SWRG SWSH SWSI SWSP SWSR SWVG SWXM".split()

# (선박들, 근거, [(일, 인자 …)])
FIXES = [
    # ── 대선 1,003 TEU (HAJN 578 · HAHP 579 · HAXM 580, HAKT) ─ TEC 라싱 단면(KR 승인 CSM, "DAESUN 578,579,580,581") + KR 위험물 적합증의 구획도
    (["HAHP", "HAJN"], "거주구는 베이 25 와 27 사이 (27/29 는 거주구 뒤 갑판)", [(house, 25)]),
    (["HAJN"], "베이 03/05 는 02 와 00 사이에서, 11~25 는 중심선에서 두 판 (07/09 는 도면에 이음이 안 그려짐 → 아래 줄에서 자매선대로)", [(split, [3, 4, 5] + B(11, 25))]),
    # HAJN 베이 07/09: 도면에는 이음이 안 그려져 구 CASP(한 판)로 두었으나, HAJN 의 .def 는 모든 해치가 한 판으로 적힌 옛 파일이고(다른 해치는 도면으로 두 판임이 확인됨),
    #    자매 HAHP · HAKT · HAXM 의 구 CASP 와 HAJN 의 cCASP 는 07/09 도 두 판. 실제 플랜도 HAHP · HAKT 는 이 해치를 좌우로 갈라 실음(2026-12-16 전수조사). 도면 근거는 아님.
    (["HAJN"], "자매 HAHP · HAKT · HAXM 과 같게: 베이 07/09 도 중심선에서 두 판", [(split, [7, 8, 9])]),
    (["HAHP", "HAJN", "HAKT", "HAXM"], "베이 03 의 08 · 07 은 반 걸침", [(add, [3], [8], [7])]),
    # ── 교쿠요 1,103 TEU (HAYN 516, 자매 HASR 513) ─ 조선소 완성도 F-7 ARRANGEMENT OF CONTAINERS (HEUNG-A YOUNG)
    (["HAYN", "HASR"], "맨 바깥 줄은 반 걸침: 베이 01 의 04 · 03, 베이 03 · 05 의 06 · 05, 베이 07~27 의 08 · 07 (베이 05 의 08 · 07 과 베이 01 의 06 · 05 는 커버 밖)",
     [(add, [1], [4], [3]), (add, [2, 3, 5], [6], [5]), (add, B(6, 27), [8], [7])]),
    # ── 황푸원충 SC4875 (KBTR H5581, 자매 YKTD · QDTR · YTTR) ─ 조선소 I-13 CONTAINER STORAGE PLAN + GA
    (["KBTR", "YKTD", "QDTR"], "NO.2 해치(05/07)의 08 · 07 은 커버 밖 기둥 위", [(drop, [5, 6, 7], [8, 7])]),
    (["QDTR"], "NO.1 해치(01/03)의 06 · 05 는 커버 밖", [(drop, [1, 2, 3], [6, 5])]),
    # ── 양저우 다양 CV1100 Plus (NBTD DY202, 같은 배치 PCBJ · SDTR · PCSZ) ─ 조선소 O20 CONTAINER STOWAGE PLAN · GA · Vessel Description, PCBJ 는 CSM 용량도
    (["NBTD", "PCSZ"], "N°1 해치는 중심선 한 판 (\"Hold No.1 (C.L)\", 2~5 번만 P&S 2 panels)", [(merge1, [1, 2, 3])]),
    (["NBTD", "PCBJ"], "크레인 옆 갑판 전용 20' 베이 09 (5 단) · 27 (6 단), 로우 02 · 01, 해치 없음",
     [(add_bay, 9, (2, 1), (82, 84, 86, 88, 90), 7), (add_bay, 27, (2, 1), (82, 84, 86, 88, 90, 92), 25)]),
    # ── 현대미포 (SWSI 호선 4173~4177, 같은 자료의 SW급) ─ 조선소 GA 1A000B001
    (["SWSI", "SWSH", "SWXM", "SWCG"], "거주구는 베이 31 과 33 사이 (33/35 · 38 은 거주구 뒤)", [(house, 31)]),
    (SW, "No.1F 해치는 좁음: 베이 01 의 06 · 05, 베이 03 의 08 · 07 은 해치 옆 기둥 위", [(drop, [1], [6, 5]), (drop, [3], [8, 7])]),
    # ── 교쿠요 482 (NGTR) ─ BV 승인 CARGO SECURING MANUAL (GA · 베이별 단면)
    (["NGTR"], "거주구는 베이 27 과 29 사이 (29/31 · 33 은 거주구 뒤 A 갑판)", [(house, 27)]),
    (["NGTR"], "No.1 해치의 06 · 05 는 커버 밖, No.3~7 의 08 · 07 은 반 걸침", [(drop, [1, 2, 3], [6, 5]), (add, B(9, 27), [8], [7])]),
    # ── 마웨이 700 TEU (SDC 1618; GA 가 PCTJ · HTVY · PCNB 폴더에 있음, OSVY · PCSG 는 같은 자료) ─ 조선소 GA + MW437I CONTAINER STOWAGE PLAN
    (["HTVY", "OSVY", "PCSG", "PCNB"], "베이 17 은 15 와 19 사이 크로스데크, 거주구는 맨 뒤(27/29 뒤)", [(move, 17, 15), (house, 29)]),
    (["PCTJ"], "베이 01(02) 은 선수루 위, 해치 없음 (No.1 해치는 베이 03 만)", [(nocover, [2])]),
    # ── 양판 700 TEU (ATSH 2040, PCBS 2039) ─ 조선소 G-05 CONTAINER STOWAGE PLAN + GA(호선 2038~2045)
    (["ATSH"], "베이 29/31 은 기관실 위 갑판, 해치 없음", [(nocover, [29, 30, 31])]),
    (["ATSH"], "해치 사이 가로 20' 베이 09 · 19 (로우 02 00 01, 해치 없음) — 단 수는 자매 PCBS 구 CASP 와 같게",
     [(add_bay, 9, (2, 0, 1), (82, 84, 86, 88), 7), (add_bay, 19, (2, 0, 1), (82, 84, 86, 88, 90), 17)]),
    (["ATSH", "PCBS"], "No.1 해치 앞쪽(베이 01/03)은 좁음: 06 · 05 는 커버 밖", [(drop, [1, 2, 3], [6, 5])]),
    # ── 카센스 CW700 (ATPR · PCMC) ─ 조선소 GA 010-01 + Capacity plan 013-02
    (["ATPR"], "No.1 해치(01~07)의 08 · 07 은 커버 밖 (06 · 05 는 반 걸침)", [(drop, [1, 2, 3, 5, 6, 7], [8, 7])]),
    # ── 사용자 지시 (2026-12-09 "SDTR는 AKTR TYTR 따라가고 PCSZ는 PCTJ 따라가" — 해치커버 나눔만; 베이 · 칸은 실제 플랜과 맞는 지금 것 그대로) ──
    (["SDTR"], "사용자 지시: 해치커버 나눔은 AKTR · TYTR 처럼 — 두 판의 이음이 00 과 01 사이(00 로우는 좌현 판)", [(zero_port, B(5, 31))]),
    (["PCSZ"], "사용자 지시: 해치커버 나눔은 PCTJ 처럼 — 해치마다 전폭 한 판", [(merge1, B(1, 31))]),
    # ── MJEP: .def 가 없어 cCASP 만 썼는데 cCASP 에는 해치마다 한 판으로 적혀 있었음. 자매선 HSWH(구 CASP) · HKEP 는 두 판이고 칸 구조가 MJEP 와 똑같다.
    #    2026-12-16 사용자: MJEP 2677W OIT 플랜(우현 줄 = PUS, 좌현 · 00 줄 = PNC 로 갈라 실음)은 리핸들 우려가 아님 → 한 판일 수 없다. 도면 근거는 아님(자매선 자료 + 사용자 말).
    (["MJEP"], "자매 HSWH · HKEP 와 같게: 베이 05~19 는 두 판, 이음은 00 과 01 사이(00 로우는 좌현 판)", [(split, B(5, 19)), (zero_port, B(5, 19))]),
    # ── HRON: 2026-12-09 사용자 지시 "HRON도 구CASP 따라가줘" 로 구 CASP(해치당 한 판) 그대로 두었으나,
    #    2026-12-16 전수조사에서 명세서(폰툰 12 개 = 해치 6 × 2) · cCASP(두 판) · 실제 플랜 6 개 항차(좌우로 갈라 실음 104 건, 같은 쪽 0 건)가 모두 두 판을 가리켰고
    #    사용자가 "hron 두판 맞다" 로 확인. 홀드 00 은 실제 플랜에서 좌현 판 아래처럼 실려 있음. 베이 25 는 홀드가 없어 구 CASP 그대로 둠.
    (["HRON"], "사용자 확인(2026-12-16): 해치마다 두 판 — 좌현 08 · 06 · 04 · 02 / 우현 01 · 03 · 05 · 07, 홀드 00 은 좌현 판 아래", [(split, B(1, 23)), (zero_port, B(1, 23))]),
]

# 도면에 있지만 넣지 못한 것 (까닭) — 보고용
OPEN = [
    ("HRON", "베이 25 는 구 CASP 그대로 커버 한 판으로 둠 (로딩 매뉴얼은 베이 25 가 선미루 갑판 — 홀드가 없어 판정에는 영향 없음)"),
    ("ATPR", "해치 사이 가로 20' 베이 17(3 줄 5 단)이 도면에 있으나 로우 번호가 적혀 있지 않음 → 넣지 않음"),
    ("SDTR PCSZ", "크레인 옆 베이 09 · 27 을 보여 주는 도면이 없음 → 넣지 않음. 해치커버 나눔은 사용자 지시대로(SDTR = AKTR · TYTR 식, PCSZ = PCTJ 식)"),
    ("KBTR YKTD QDTR YTTR", "GA 단면은 이음을 중심선(00 이 걸침)으로 그렸으나 간격 치수는 00 과 01 사이일 수도 있음 → 구 CASP(00 을 두 판이 나눠 덮음) 그대로"),
    ("ATSH PCBS ATPR PCTJ HTVY OSVY PCSG PCNB VTVY", "폴딩 커버: 가로 베이(09 · 19 / 17) 화물이 커버를 접는 자리를 막을 수 있음 — 도면 해석일 뿐이라 판정에는 안 넣음"),
]


def apply(code, m):
    """m = build_ships.merge() 가 돌려준 것. 고친 것의 설명 목록을 돌려준다."""
    done = []
    for ships, why, jobs in FIXES:
        if code in ships:
            for job in jobs:
                job[0](m, *job[1:])
            done.append(why)
    return done
