#!/usr/bin/env python3
"""
build_yupa_table.py — references/41_yupa_table.md(유파 대조)와 43_iron_table.md(이론 조각)를 references/jogak의 조각에서 생성한다.

정본은 조각(JSON)이고 41·43번 표는 손으로 고치지 않는다. 조각을 고쳤으면 이 스크립트를 다시 돌린다.

  python3 scripts/build_yupa_table.py          # 문서 갱신
  python3 scripts/build_yupa_table.py --check  # 문서가 최신인지 검사 (check_consistency.py에도 들어 있다)
"""

import os, sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import saju_calc as S  # noqa: E402

DOC = os.path.join(HERE, "..", "references", "41_yupa_table.md")
IRON_DOC = os.path.join(HERE, "..", "references", "43_iron_table.md")

LONG = {"조후": "궁통보감의 조건문은 `references/jogak/johu.json`에 있고, 명조에서 성립한 것만 `조후`의 「성립한 조건문」으로 나온다. 달마다의 원문과 풀이는 01~10번이다."}


def _cell(text):
    return text.replace("|", "/").replace("\n", " ")


def _say(p):
    """조각 하나의 요지·따로 볼 것·출처."""
    src = "·".join(dict.fromkeys(S._jg_source(b) for b in p["근거"]))
    more = f" [따로 볼 것: {' / '.join(p['미정'])}]" if p.get("미정") else ""
    grade = f" ({p['등급']})" if p["등급"] in ("후보", "가설") and not p["유파"].startswith("맹파") else ""
    return _cell(f"{p['결과']}{grade} — {src}{more}")


def _iron(p):
    """삼명통회·연해자평에서 이론 편을 통째로 옮긴 조각 — 수가 많아 43번에 따로 싣는다."""
    return p["유파"].endswith("(이론)")


def yupa_table():
    data = S.jogak_table()
    out = ["# 유파별 규칙 대조표 — 자동 생성", "",
           "> `python3 scripts/build_yupa_table.py`가 `references/jogak/`의 조각에서 만든다. 손으로 고치지 않는다.",
           "> 읽는 법은 `references/40_yupa_jogak.md`. 맹파는 2차 정리 글을 근거로 한 후보이고, 선운은 서술 층위다. 「가설」은 선운 자료에서 영상 한두 편에만 나온 말이다.", "",
           "## 1. 주제별 대조", ""]
    ids = {t["id"] for t in data["주제"]}
    paired = {i for c in data["대조"] for i in c["조각"]}
    for t in data["주제"]:
        out += [f"### {t['제목']}", "", f"{t['물음']}" + (f" (23번 이견 항목 {t['이견']})" if "이견" in t else ""), ""]
        if t.get("원리"): out += ["원리: " + " / ".join(S.wolli_path(w) for w in t["원리"]), ""]
        rows = [p for p in data["조각"] if p["주제"] == t["id"]]
        if t["id"] in LONG:                                   # 수백 개라 표로 펴지 않는다
            n = Counter(p["조건"][0]["일간"][0] for p in rows)
            out += [f"{LONG[t['id']]} 일간별 조각 수: " + ", ".join(f"{g} {n[g]}" for g in S.GAN) + ".", ""]
            continue
        rest = [p for p in rows if _iron(p) and p["id"] not in paired]
        rows = [p for p in rows if p not in rest]
        if rows: out += ["| 유파 | 층 | 요지와 출처 |", "|---|---|---|"]
        out += [f"| {p['유파']} | {p['층']} | {_say(p)} |" for p in rows]
        if rest: out += ["", f"견줄 짝이 없는 이론 조각 {len(rest)}개는 43번 표에 있다."]
        out += [""] + [f"- **{c['종류']}** — {c['말']}" for c in data["대조"] if c["주제"] == t["id"]] + [""]
    out += ["## 2. 삼명통회 신살 조각", "",
            "신살마다 책이 길흉을 어떻게 가르는지 적은 것이다. 같은 신살의 길·흉 조각이 함께 걸리면 「따로 볼 것」으로 가른다.",
            "「참고」는 조건을 계산할 수 없어 출력에 내지 않는 조각이다.", "", "| 신살 | 방향 | 요지와 출처 |", "|---|---|---|"]
    out += [f"| {p['주제']} | {p['방향']} | {_say(p)}{' [참고]' if p.get('참고') else ''} |" for p in data["조각"] if p["주제"] not in ids]
    return "\n".join(out) + "\n"


def iron_table():
    data = S.jogak_table()
    out = ["# 삼명통회·연해자평 이론 조각표 — 자동 생성", "",
           "> `python3 scripts/build_yupa_table.py`가 `references/jogak/samyeong_iron.json`과 `yeonhae_iron.json`에서 만든다. 손으로 고치지 않는다.",
           "> 조건은 JSON에 있고 여기에는 요지·방향·출처·원리만 적는다. 읽는 법은 `references/40_yupa_jogak.md`, 원리는 `references/42_wolli.md`.",
           "> 「참고」는 조건을 계산하지 않거나 거의 모든 명조에 서는 일반론이라 출력에 내지 않는 조각이다.", ""]
    for t in data["주제"]:
        rows = [p for p in data["조각"] if p["주제"] == t["id"] and _iron(p)]
        if not rows: continue
        out += [f"## {t['제목']} ({len(rows)})", "", "| 책 | 방향 | 요지와 출처 | 원리 |", "|---|---|---|---|"]
        out += [f"| {p['유파'].split('(')[0]} | {p['방향']} | {_say(p)}{' [참고]' if p.get('참고') else ''} | {'·'.join(p['원리'])} |" for p in rows] + [""]
    return "\n".join(out)


def main():
    stale = []
    for path, text in ((DOC, yupa_table()), (IRON_DOC, iron_table())):
        name = os.path.relpath(path, os.path.join(HERE, ".."))
        if "--check" in sys.argv:
            old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
            if old != text: stale.append(name)
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"{name} 갱신")
    if "--check" in sys.argv:
        print(f"{'·'.join(stale)}가 조각과 다르다 — scripts/build_yupa_table.py를 다시 돌린다" if stale else "최신")
        sys.exit(1 if stale else 0)


if __name__ == "__main__":
    main()
