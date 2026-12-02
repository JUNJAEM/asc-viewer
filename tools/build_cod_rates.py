# -*- coding: utf-8 -*-
"""리핸들링 비용 엑셀(요율표) -> cod-rates.json  (뷰어의 'COD 리핸들링 계산' 창이 읽는 파일)

    python tools/build_cod_rates.py "C:\\...\\리핸들링 비용.xlsx"

요율(터미널 계약 단가)은 공개하면 안 되므로 cod-rates.json 은 깃허브에 올리지 않고(.gitignore), 회사 PC · 팀 배포 zip 에만 둔다.
이 스크립트에는 숫자가 없다 — 엑셀의 정해진 칸을 읽을 뿐이다. 엑셀 양식이 바뀌어 칸이 어긋나면 멈추고 알려 준다.

읽는 것 (엑셀의 '리핸들링 계산' 시트가 쓰는 칸과 같다)
  하역비(장금) · 하역비 (흥아)   : SHIFTING 1 TIME (ON-BOARD) / 2 TIMES (VIA QUAY) 의 20'·40' x Full·Empty, HATCH COVER  (터미널별)
  검수,검량,CFS(장금,흥아)       : 검수료 — 신양 / 국보 / 그 밖(범아 등)
  결속료(장금) · 결속료 (흥아)   : 풍생 요율 (장금 / 흥아), 타선사 요율
"""
import io, json, os, re, sys

import openpyxl


def num(v):
    if isinstance(v, (int, float)):
        return int(round(v))
    s = str(v or "").replace(",", "").strip()
    return int(s) if re.match(r"^\d+$", s) else None


def need(cond, msg):
    if not cond:
        sys.exit("요율표 양식이 예상과 달라요: " + msg)


def tariff(ws):
    """터미널 이름(3행) 아래의 SHIFTING 8줄(19~26행)과 HATCH COVER(27행)"""
    need(str(ws["A19"].value or "").strip().upper() == "SHIFTING", ws.title + " A19 가 SHIFTING 이 아님")
    need(str(ws["B19"].value or "").upper().startswith("1 TIME"), ws.title + " B19 가 1 TIME 이 아님")
    need(str(ws["B23"].value or "").upper().startswith("2 TIMES"), ws.title + " B23 이 2 TIMES 가 아님")
    need(str(ws["A27"].value or "").strip().upper().startswith("HATCH COVER"), ws.title + " A27 이 HATCH COVER 가 아님")
    for r, sz in ((19, "20"), (20, "40"), (21, "20"), (22, "40"), (23, "20"), (24, "40"), (25, "20"), (26, "40")):
        need(str(ws.cell(r, 3).value or "").startswith(sz), "%s C%d 가 %s' 이 아님" % (ws.title, r, sz))
    out = {}
    for c in range(5, ws.max_column + 1):
        name = str(ws.cell(3, c).value or "").strip().upper()
        if not re.match(r"^[A-Z]{2,10}$", name):
            continue
        keys = ["20F", "40F", "20E", "40E"]
        one = {k: num(ws.cell(19 + i, c).value) for i, k in enumerate(keys)}
        two = {k: num(ws.cell(23 + i, c).value) for i, k in enumerate(keys)}
        if all(v is None for v in list(one.values()) + list(two.values())):
            continue            # 그 터미널은 쉬프팅 요율이 비어 있음
        hc = ws.cell(27, c).value
        out[name] = {"1": one, "2": two, "hc": 0 if str(hc or "").strip().upper() == "INCLUDED" else num(hc)}
    need("BPT" in out, ws.title + " 에서 BPT 요율을 못 찾음")
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = sys.argv[1]
    wb = openpyxl.load_workbook(src, data_only=True)
    names = {re.sub(r"\s+", "", n): n for n in wb.sheetnames}
    def sheet(key):
        need(key in names, "시트 '%s' 가 없음 (있는 시트: %s)" % (key, ", ".join(wb.sheetnames)))
        return wb[names[key]]
    skr, has = sheet("하역비(장금)"), sheet("하역비(흥아)")
    tal, l1, l2 = sheet("검수,검량,CFS(장금,흥아)"), sheet("결속료(장금)"), sheet("결속료(흥아)")
    need("신양" in str(tal["A6"].value) and "국보" in str(tal["A9"].value), "검수 시트의 신양(A6) · 국보(A9) 자리")
    need("풍생" in str(l1["A4"].value) and "풍생" in str(l2["A4"].value), "결속료 시트의 풍생(A4) 자리")
    other = num(l1["B6"].value)
    asof = ""
    for ws in (skr, has):
        for row in ws.iter_rows(min_row=1, max_row=2):
            for c in row:
                if c.value and re.match(r"^\d{4}\.\d{1,2}\.\d{1,2}", str(c.value)):
                    asof = asof or str(c.value).strip().rstrip(".")
    d = {"ok": True, "src": os.path.basename(src), "asof": asof,
         "shift": {"SKR": tariff(skr), "HAS": tariff(has)},
         "tally": {"국보": [num(tal["C9"].value), num(tal["D9"].value)], "신양": [num(tal["C6"].value), num(tal["D6"].value)], "기타": [num(tal["C15"].value), num(tal["D15"].value)]},
         "lash": {"SKR": num(l1["B4"].value), "HAS": num(l2["B4"].value), "기타": other}}
    need(all(isinstance(v, int) for v in d["tally"]["국보"] + d["tally"]["신양"] + d["tally"]["기타"]), "검수료 숫자")
    need(all(isinstance(v, int) for v in d["lash"].values()), "결속료 숫자")
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cod-rates.json")
    io.open(out, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=1))
    print("wrote", out)
    print("기준일:", asof, "| 터미널(장금):", ", ".join(d["shift"]["SKR"]), "| 터미널(흥아):", ", ".join(d["shift"]["HAS"]))


if __name__ == "__main__":
    main()
