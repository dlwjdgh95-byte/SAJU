"""saju_calc.py 회귀 테스트 — references/00_errata.md의 교정 항목마다 하나 이상.

  python3 -m pytest -q
"""

import io, json, os, re, sys
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, HERE)
import saju_calc as S  # noqa: E402
import build_fixtures as F  # noqa: E402


def natal(wall, **kw):
    zasi = kw.pop("zasi", "next")
    t = S.resolve_time(datetime.strptime(wall, "%Y-%m-%d %H:%M"), **kw)
    pillars, minfo = S.four_pillars(t["utc"], t["local"], zasi)
    return pillars, minfo, t


def load(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return json.load(f)


# ── 일주·시주 경계 ─────────────────────────────────────────────

def test_day_anchor():
    assert S.day_pillar(datetime(1900, 1, 1, 12)) == "甲戌"
    assert S.day_pillar(datetime(2000, 1, 1, 12)) == "戊午"


def test_on_the_hour_belongs_to_previous_branch():     # errata #6
    assert S.hour_pillar("甲", datetime(2000, 1, 1, 23, 0))[0][1] == "亥"
    assert S.hour_pillar("甲", datetime(2000, 1, 1, 23, 1))[0][1] == "子"
    assert S.hour_pillar("甲", datetime(2000, 1, 1, 7, 0))[0][1] == "卯"
    assert S.hour_pillar("甲", datetime(2000, 1, 1, 7, 1))[0][1] == "辰"
    assert S.day_pillar(datetime(2000, 1, 1, 23, 0)) == "戊午"      # 23:00 정각은 일주를 넘기지 않는다
    assert S.day_pillar(datetime(2000, 1, 1, 23, 1)) == "己未"


def test_yajasi_hour_stem_uses_next_day():              # errata #17
    p, _, _ = natal("2000-01-07 23:50", solar="none", zasi="same")
    assert p[2] == "甲子" and p[3] == "丙子"
    p, _, _ = natal("2000-01-07 23:50", solar="none", zasi="next")
    assert p[2] == "乙丑" and p[3] == "丙子"


def test_yajasi_midnight_stays_with_previous_day():     # errata #30
    # 야자시설: 23:01~00:00이 야자시 구간. 00:00 정각은 아직 전날 일주·익일 일간 시두법 子시다
    for wall, day in [("2000-01-07 23:59", "甲子"), ("2000-01-08 00:00", "甲子"), ("2000-01-08 00:01", "乙丑")]:
        p, _, _ = natal(wall, solar="none", zasi="same")
        assert (p[2], p[3]) == (day, "丙子"), wall


# ── 절입 비교는 출생 순간으로 ──────────────────────────────────

def test_jie_compare_uses_birth_instant():              # errata #18
    assert natal("2026-02-04 05:30")[0][0] == "丙午"    # 입춘 05:02 — 보정 시각(04:58)으로 비교하면 乙巳
    assert natal("2026-02-04 04:50")[0][0] == "乙巳"
    assert natal("2026-09-07 23:50")[0][1][1] == "酉"   # 백로 23:41
    assert natal("2026-09-07 23:40")[0][1][1] == "申"


def test_daewoon_counts_from_birth_instant():
    p, minfo, t = natal("2026-02-04 05:30")
    dw = S.daewoon(p, "F", t["utc"], minfo)
    assert dw["direction"] == "역행"
    assert dw["days_to_jie"] == pytest.approx((t["utc"] - minfo["prev_jie_utc"]).total_seconds() / 86400, abs=0.01)
    assert dw["days_to_jie"] < 0.03                      # 입춘 28분 후


# ── 대운 ──────────────────────────────────────────────────────

def test_daewoon_direction_uses_year_stem():            # errata #1
    base = datetime(2024, 2, 20)
    minfo = {"next_jie_utc": base + timedelta(days=30), "next_jie_name": "경칩",
             "prev_jie_utc": base - timedelta(days=10), "prev_jie_name": "입춘"}
    p = ["甲辰", "丙寅", "乙丑", "丙子"]                  # 연간 양 · 일간 음
    m, f = S.daewoon(p, "M", base, minfo), S.daewoon(p, "F", base, minfo)
    assert m["direction"] == "순행" and m["start_age"] == 10
    assert f["direction"] == "역행" and f["start_age"] == 3
    assert m["list"][0]["ganzhi"] == "丁卯" and f["list"][0]["ganzhi"] == "乙丑"


def test_round_half_up():                               # errata #7
    assert S._round_half_up(4.5) == 5
    assert S._round_half_up(3.49) == 3
    assert S._round_half_up(-2.09) == -2


# ── 시간대·보정 ───────────────────────────────────────────────

@pytest.mark.parametrize("wall,off,dst", [
    ("1905-03-01 12:00", 507 + 52 / 60, 0),     # 지방평균시
    ("1910-06-01 08:00", 510, 0),               # UTC+8:30
    ("1950-07-20 09:10", 600, 60),              # 서머타임
    ("1958-01-15 12:00", 510, 0),               # UTC+8:30
    ("1960-06-15 12:00", 570, 60),              # UTC+8:30 + 서머타임
    ("1988-07-01 10:00", 600, 60),
    ("2026-01-01 12:00", 540, 0),
])
def test_seoul_history(wall, off, dst):                 # errata #23
    t = S.resolve_time(datetime.strptime(wall, "%Y-%m-%d %H:%M"))
    assert t["offset_min"] == pytest.approx(off)
    assert t["dst_min"] == dst


def test_ambiguous_wall_time_flagged():
    t = S.resolve_time(datetime(1987, 10, 11, 2, 30))
    assert t["ambiguous"] and t["dst_min"] == 60        # fold=0 → 서머타임 쪽


def test_longitude_and_eot():
    t = S.resolve_time(datetime(2026, 1, 1, 12, 0))
    assert t["corr_min"] == -32 and t["local"] == datetime(2026, 1, 1, 11, 28)
    assert S.resolve_time(datetime(1958, 1, 15, 12, 0))["corr_min"] == -2
    assert S.resolve_time(datetime(2026, 1, 1, 12, 0), solar="none")["corr_min"] == 0
    assert S.resolve_time(datetime(2026, 1, 1, 12, 0), longitude=S.PLACES["부산"][0])["corr_min"] == -24
    assert S.equation_of_time(datetime(2026, 11, 3, 3)) == pytest.approx(16.4, abs=0.3)
    assert S.equation_of_time(datetime(2026, 2, 11, 3)) == pytest.approx(-14.2, abs=0.3)
    lat = S.resolve_time(datetime(2026, 11, 3, 12, 0), solar="lat")
    assert lat["corr_min"] == S._round_half_up(lat["lon_corr_min"] + lat["eot_min"])


def test_fixed_offset_skips_history():
    t = S.resolve_time(datetime(1958, 1, 15, 12, 0), tz=9)
    assert t["offset_min"] == 540


# ── 절기 ──────────────────────────────────────────────────────

def test_apparent_longitude_of_date():                  # errata #14
    import ephem
    for y in (1950, 2000, 2026, 2045):
        e = ephem.next_solstice(f"{y}/6/1").datetime()
        assert abs((S.find_term_crossing(90, datetime(y, 6, 21)) - e).total_seconds()) < 2
        e = ephem.next_equinox(f"{y}/3/1").datetime()
        assert abs((S.find_term_crossing(0, datetime(y, 3, 20)) - e).total_seconds()) < 10


def test_jie_matches_kasi():                            # errata #22
    exact = 0
    terms = load("jie_golden.json")["terms"]
    for r in terms:
        got = S.jie_datetime_utc(r["year"], r["k"]) + timedelta(hours=9)
        want = datetime.strptime(r["kst"], "%Y-%m-%d %H:%M")
        shown = S.jie_display(got).replace(second=0, microsecond=0)      # 분 단위 반올림 표시
        assert abs((shown - want).total_seconds()) <= 60, r               # ±1분
        exact += shown == want
    assert len(terms) >= 51 and exact >= 47


# ── 음력 ──────────────────────────────────────────────────────

def test_lunar_input():
    pytest.importorskip("korean_lunar_calendar")
    assert S.lunar_to_solar(1999, 10, 18) == date(1999, 11, 25)
    assert S.lunar_to_solar(2023, 2, 1, leap=True) == date(2023, 3, 22)
    with pytest.raises(ValueError):
        S.lunar_to_solar(2024, 2, 1, leap=True)


# ── 장간·격 ───────────────────────────────────────────────────

def test_janggan_school_switch():                       # errata #19
    assert S.JANGGAN["子"] == "癸" and S.JANGGAN["辰"] == "乙癸戊"
    try:
        S.set_janggan_school("wolryul")
        assert S.JANGGAN["子"] == "壬癸" and S.JANGGAN["亥"] == "戊甲壬"
        assert all(S.BONGI[z] == S.JANGGAN[z][-1] for z in S.ZHI)
    finally:
        S.set_janggan_school("jangan_ga")
    assert S.JANGGAN == S.JANGGAN_SCHOOLS["jangan_ga"]


def test_gyeok_bongi_first():                           # errata #20
    c = S.gyeok_candidates(["甲子", "丙子", "戊午", "丙辰"])["후보"]
    assert c[0]["격"] == "정재격"                          # 子 본기 癸 — 천간 丙(편인)이 아니다
    c = S.gyeok_candidates(["甲寅", "丙寅", "甲子", "丙寅"])["후보"]
    assert c[0]["격"] == "건록격"
    c = S.gyeok_candidates(["己酉", "丙子", "壬寅", "丙午"])["후보"]
    assert c[0]["격"] == "양인격"
    c = S.gyeok_candidates(["甲子", "辛未", "辛酉", "壬辰"])["후보"]
    assert c[0]["격"] == "잡기 정재격(같은 오행 투간)"      # 「甲透未库」
    c = S.gyeok_candidates(["壬寅", "丁未", "丙寅", "壬辰"])["후보"]
    assert [x["격"] for x in c] == ["잡기 상관격(본기·미투출)", "잡기 비겁 투출(월겁 절차)"]
    # 같은 오행 투간은 고의 오행만 — 여기(丑 중 癸)와 같은 오행 壬, 본기 戊와 같은 土 己는 넣지 않는다 (errata #30)
    c = S.gyeok_candidates(["壬申", "癸丑", "己丑", "甲戌"])["후보"]
    assert [x["격"] for x in c] == ["잡기 편재격"]
    c = S.gyeok_candidates(["己未", "甲戌", "辛未", "癸巳"])["후보"]
    assert [x["격"] for x in c] == ["잡기 정인격(본기·미투출)"]
    c = S.gyeok_candidates(["己卯", "甲戌", "癸酉", "乙卯"])["후보"]
    assert c[0]["격"] == "잡기 정관격(본기·미투출)"


def test_gyeok_hoeguk_change():                         # errata #30 — 「丁生亥月…支全卯未，则化为印」
    c = S.gyeok_candidates(["癸卯", "癸亥", "丁未", "庚子"])["후보"]
    assert [x["격"] for x in c] == ["정관격", "인수격(회국 변화 후보)"]       # 「化为印」— 투간이 없으면 정·편을 가리지 않는다
    c = S.gyeok_candidates(["癸卯", "癸亥", "丁丑", "庚子"])["후보"]       # 未가 없으면 회국이 아니다
    assert [x["격"] for x in c] == ["정관격"]
    c = S.gyeok_candidates(["乙丑", "甲申", "丙辰", "戊子"])["후보"]       # 「丙生申月…干不透庚…或会子会辰…财化为煞」
    assert [x["격"] for x in c] == ["편재격", "식신격(변화 후보)", "관살격(회국 변화 후보)"]
    for ps, top in [(["庚子", "甲申", "丙辰", "己丑"], "편재격"),            # 본기 庚 투출 → 변하지 않는다
                    (["甲午", "丙寅", "癸卯", "甲戌"], "상관격"),            # 「丙生寅月，午戌会劫，而又或透甲…则仍为印」
                    (["甲寅", "丙寅", "辛卯", "庚寅"], "정재격")]:           # 「辛生寅月，透丙化官，而又透甲，格成正财」
        assert [x["격"] for x in S.gyeok_candidates(ps)["후보"]] == [top], ps


def test_gyeok_japgi_hoeji():                           # 35번 ③ 「如甲生辰月，逢申与子会局，则用水印」
    c = S.gyeok_candidates(["庚申", "庚辰", "甲子", "丙寅"])["후보"]
    assert [x["격"] for x in c] == ["잡기 인수격(회지 후보)", "잡기 편재격(본기·미투출)"]


CHAPTER = {"论正官": "정관", "论财": "재", "论印绶": "인수", "论食神": "식신", "论偏官": "칠살",
           "论伤官": "상관", "论阳刃": "양인", "论建禄月劫": "건록월겁"}


def _chapter_of(name):
    if name.startswith(("건록", "월겁")): return "건록월겁"
    if name.startswith("양인"): return "양인"
    for k, v in [("정관", "정관"), ("칠살", "칠살"), ("정재", "재"), ("편재", "재"), ("정인", "인수"),
                 ("편인", "인수"), ("식신", "식신"), ("상관", "상관")]:
        if k in name: return v
    return "?"


@pytest.mark.parametrize("school", ["jangan_ga", "wolryul"])
def test_corpus_top1_matches_chapter(school):          # errata #20 — 24번 원전 명조
    total, hit, miss = 0, 0, []
    try:
        S.set_janggan_school(school)
        for title, name, ps in F.corpus_cases():
            chap = CHAPTER.get(title)
            if chap:
                top = S.gyeok_candidates(ps)["후보"][0]["격"]
                total += 1
                if _chapter_of(top) == chap: hit += 1
                else: miss.append((name, top))
    finally:
        S.set_janggan_school("jangan_ga")
    assert total == 71 and hit == 71, miss


# ── 관계 ──────────────────────────────────────────────────────

def test_stem_relations():
    assert S.cheongan_relations("甲", "己") == ["천간합(土)"]
    assert S.cheongan_relations("甲", "庚") == ["천간충"]
    assert S.cheongan_relations("戊", "己") == []
    assert S.cheongan_relations("戊", "甲") == []
    r = S.stem_relations([("년간", "甲"), ("월간", "丙"), ("일간", "乙"), ("시간", "庚")])
    assert r["년간甲—시간庚"] == ["천간충", "격위(사이에 다른 천간이 있다)"]
    assert r["일간乙—시간庚"] == ["천간합(金)"]


def test_samhyeong_names():                             # errata #12
    assert S.SAMHYEONG["寅巳申"].startswith("무은지형")
    assert S.SAMHYEONG["丑戌未"].startswith("지세지형")
    assert frozenset("子卯") in S.HYEONG_PAIRS


def test_combo_up_to_14_chars():
    r = S.combo_report(["己卯", "乙亥", "辛巳", "戊戌"], "대운:辛未,세운:丙午,월운:庚寅")
    done = {d["조합"]: d["성립"] for d in r["지지 3자 조합"]["완성"]}
    assert done == {"삼합 亥卯未(木국)": "운에서 완성", "삼합 寅午戌(火국)": "운에서 완성", "방합 巳午未(火)": "운에서 완성"}
    assert "월간乙—월운 천간庚" in r["천간 합충(운 개입분)"]


def test_combo_origin_only():
    r = S.combo_relations([("년지", "寅"), ("월지", "午"), ("일지", "戌"), ("시지", "子")])
    assert r["완성"][0]["성립"] == "원국 자체"
    r = S.combo_relations([("년지", "亥"), ("시지", "卯"), ("월운", "子")])
    assert r["대기(원국 2자)"] == ["삼합 亥卯未(木국): 원국 亥卯 — 未가 오면 완성"]
    # 원국이 이미 완성한 조합에 운이 같은 글자를 얹어도 '운에서 완성'이 아니다
    r = S.combo_relations([("년지", "寅"), ("월지", "午"), ("일지", "戌"), ("시지", "子"), ("대운", "甲午")])
    assert r["완성"][0]["성립"] == "원국 자체" and r["완성"][0]["구성"]["午"] == "월지·대운"
    assert S.relate_to_unse(["甲寅", "庚午", "丙戌", "戊子"], "甲午")["3자 조합 완성"] == ["없음"]


def test_combo_labels():
    p = ["甲寅", "庚午", "丙戌", "戊子"]
    assert S.combo_report(p, "癸未,세운:丙午,庚寅")["대상"].endswith("운1 癸未 / 세운 丙午 / 운2 庚寅")
    assert S.combo_report(p, "운1:癸未,丙午")["대상"].endswith("운1 癸未 / 운2 丙午")   # 자동 라벨은 준 라벨을 피한다
    for spec in ["년지:丁未", "월주:丁未", "세운:丙午,세운:丁未"]:
        with pytest.raises(ValueError):
            S.combo_report(p, spec)


# ── 인연 층위 土 역할 ─────────────────────────────────────────

def test_inyeon_earth_role():                           # errata #24
    p = ["己卯", "乙亥", "辛巳", "戊戌"]
    g = S.inyeon_fit(p, ["水", "土"], "생금")
    assert g["辰"]["용신 방향"] == "◎" and g["戌"]["용신 방향"].startswith("△")
    j = S.inyeon_fit(p, ["水", "土"], "제수")
    assert j["戌"]["용신 방향"] == "◎" and j["丑"]["용신 방향"].startswith("△")
    n = S.inyeon_fit(p, ["水", "土"])
    assert n["未"]["용신 방향"].startswith("판정 보류")
    assert n["子"]["용신 방향"] == "◎" and n["午"]["용신 방향"] == "—"


# ── 픽스처 회귀 ───────────────────────────────────────────────

def test_fixtures_unchanged():
    fx = load("natal_cases.json")
    assert [(c["date"], c["time"], c["gender"]) for c in fx["cases"]] == [c[:3] for c in F.CASES]   # 케이스가 빠지면 실패
    for c in fx["cases"]:
        assert F.compute(c["date"], c["time"], c["gender"]) == c["expect"], (c["date"], c["time"], c["memo"])
    assert F.corpus() == fx["corpus"]
    assert F.injong_cases() == fx["injong"]
    assert [(c["date"], c["gender"]) for c in fx["unknown"]] == [c[:2] for c in F.UNKNOWN_CASES]
    for c in fx["unknown"]:
        assert F.compute_unknown(c["date"], c["gender"]) == c["expect"], (c["date"], c["memo"])


# ── 출력·CLI ──────────────────────────────────────────────────

def run_cli(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        S.main(list(argv))
    return buf.getvalue()


def test_cli_birth_json():
    d = json.loads(run_cli("--birth", "1999-11-25 20:00", "--gender", "M", "--json"))
    assert d["pillars"] == ["己卯", "乙亥", "辛巳", "戊戌"]
    assert d["대운"]["direction"] == "역행"
    assert "격 후보" in d and "천간 관계" in d and "지지 3자 조합" in d


def test_cli_lunar_and_place():
    pytest.importorskip("korean_lunar_calendar")
    d = json.loads(run_cli("--birth", "1999-10-18 20:00", "--lunar", "--gender", "M", "--place", "부산", "--json"))
    assert d["pillars"] == ["己卯", "乙亥", "辛巳", "戊戌"]
    assert d["입력"]["시각 보정(분)"] == -24


def test_cli_lunar_day_missing_in_solar():
    pytest.importorskip("korean_lunar_calendar")
    d = json.loads(run_cli("--birth", "2023-02-30 12:00", "--lunar", "--gender", "M", "--json"))
    assert "양력 2023-03-21" in d["입력"]["입력 시각"]
    with pytest.raises(SystemExit):
        run_cli("--birth", "2023-02-30 12:00", "--gender", "M")


def test_cli_foreign_zone_needs_longitude():
    with pytest.raises(SystemExit):
        run_cli("--birth", "1990-06-15 12:00", "--gender", "M", "--zone", "America/New_York")
    with pytest.raises(SystemExit):
        run_cli("--birth", "1990-06-15 12:00", "--gender", "M", "--tz", "-4")
    with pytest.raises(SystemExit):                    # 보정량이 작아도 한국 밖 시간대면 경도를 요구한다
        run_cli("--birth", "1990-06-15 12:00", "--gender", "M", "--zone", "Asia/Tokyo")
    d = json.loads(run_cli("--birth", "1990-06-15 12:00", "--gender", "M", "--zone", "America/New_York",
                           "--longitude", "-74.006", "--json"))
    assert d["입력"]["시각 보정(분)"] == 4 and d["입력"]["출생지"].endswith("74.006°W")
    d = json.loads(run_cli("--birth", "1999-11-25 20:00", "--gender", "M", "--tz", "9", "--json"))
    assert d["pillars"] == ["己卯", "乙亥", "辛巳", "戊戌"]


@pytest.mark.parametrize("argv", [
    ["--year-fortune", "2026", "--place", "뉴욕"],
    ["--birth", "1990-06-15 12:00", "--gender", "M", "--zone", "Asia/Nowhere"],
    ["--pillars", "己卯 乙亥 辛巳 戊戌", "--inyeon-scan", "2026-2030"],
    ["--birth", "1999-11-25 24:30", "--gender", "M"],
])
def test_cli_clean_errors(argv):
    with pytest.raises(SystemExit) as e:
        run_cli(*argv)
    assert isinstance(e.value.code, str)          # 메시지로 끝난다 (traceback 아님)


def test_cli_time_unknown():                              # errata #38 — 시주 없이 분석해야 웹과 같다
    d = json.loads(run_cli("--birth", "1980-02-07", "--gender", "M", "--json"))
    assert d["pillars"] == ["庚申", "戊寅", "庚戌"] and "시간" not in d["sipsin_gan"]
    assert [c["격"] for c in d["격 후보"]["후보"]] == ["편재격", "편인격(변화 후보)"]       # 12:00(壬午시)를 넣으면 寅午戌 회국이 생긴다
    assert any("23:33 이후 출생이면 辛亥일" in w for w in d["경고"])
    assert any(w.startswith("ℹ️ 시주 없이 3기둥으로 분석했다") and "오행 분포·통근·천간 관계·원국 지지 관계" in w
               for w in d["경고"])                                          # 날짜만 준 --birth도 3기둥 안내 (errata #41)
    d = json.loads(run_cli("--birth", "1955-09-08", "--gender", "M", "--json"))
    w = " ".join(d["경고"])
    assert "절입일 출생" in w and "00:00~00:02 출생이면 辛未일" in w and "23:00~23:59의 벽시계 시각이 두 번 있다" in w
    assert "전환 뒤 시계로 읽으면 23:03~23:59 출생은 癸酉일" in w          # 두 번째 23시대(UTC+8:30)는 익일 일주 — errata #40
    w = " ".join(json.loads(run_cli("--birth", "1948-06-01", "--gender", "M", "--json"))["경고"])
    assert "00:00~00:59의 벽시계 시각이 없다" in w and "전환 뒤 시계로 읽으면 00:00~00:32 출생은" in w
    w = " ".join(json.loads(run_cli("--birth", "1961-08-10", "--gender", "M", "--json"))["경고"])
    assert "00:00~00:29의 벽시계 시각이 없다" in w and "전환 뒤 시계로 읽어도 일주는 같다" in w
    # 자정을 넘는 시계 앞당김(1919-03-30 토론토 23:30 → 00:30)도 '없다'로 가린다
    w = " ".join(json.loads(run_cli("--birth", "1919-03-30", "--gender", "M", "--zone", "America/Toronto", "--longitude", "-79.38", "--json"))["경고"])
    assert "23:30~23:59의 벽시계 시각이 없다" in w
    w = " ".join(json.loads(run_cli("--birth", "1955-09-08 23:30", "--gender", "M", "--json"))["경고"])
    assert "이 벽시계 시각이 두 번 있다" in w and "전환 뒤 시계로 읽으면 乙未 乙酉 癸酉 壬子" in w
    w = " ".join(json.loads(run_cli("--birth", "1905-03-03", "--gender", "M", "--zasi", "same", "--json"))["경고"])
    assert "00:00 출생이면" in w and "00:00~00:00" not in w
    d = json.loads(run_cli("--birth", "1990-01-09", "--gender", "M", "--json"))
    assert d["tonggn"]["일간甲"] == ["연·월·일지에 뿌리 없음(시지 미상)"]
    p3 = json.loads(run_cli("--pillars", "庚申 戊寅 庚戌", "--relate", "丙午", "--inyeon", "--json"))
    assert p3["pillars"] == ["庚申", "戊寅", "庚戌"] and "시지" not in str(p3["신살"]["원국 지지 관계"]) and "시지" not in p3["운 대입"]["영역"]
    assert any(w.startswith("ℹ️ 시주 없이 3기둥으로 분석했다") for w in p3["경고"])
    assert "(시지 미상 — 일지 옆 시지와의 관계는 빠졌다)" in p3["배우자궁"]["간섭 강도"]
    # 시주에 따라 달라지는 판정은 3기둥이면 '시지 미상'을 붙인다 (errata #40·#41) — 4기둥에는 붙지 않는다
    q3 = json.loads(run_cli("--pillars", "己巳 丁丑 甲戌", "--injong", "丑", "--json"))
    assert q3["신살"]["개별 신살"]["양인(A)"] == ["연·월·일지에 없음(시지 미상)"]
    assert q3["신살"]["개별 신살"]["공망(A~B)"] == ["공망지 申酉", "연·월·일지에 해당 없음(시지 미상)"]
    assert q3["십성 인종"]["개폐 판정"]["시지 미상"] == "시지가 未(충)이면 충개고로 바뀐다"          # 합국 — 시지 충만 판정을 바꾼다
    q = json.loads(run_cli("--pillars", "己巳 丁丑 甲戌", "--injong", "辰", "--json"))["십성 인종"]["개폐 판정"]
    assert q["판정"].startswith("충개고") and "시지 미상" not in q                                   # 충개고는 시지와 상관없다 (errata #42)
    q = json.loads(run_cli("--pillars", "庚午 戊寅 甲午", "--injong", "辰", "--json"))["십성 인종"]["개폐 판정"]
    assert q["판정"].startswith("폐고") and q["시지 미상"] == "시지가 戌(충)이면 충개고, 申·子(삼합 짝)이면 합국으로 바뀐다"
    quad = q3["십성 인종"]["원국 교차(4분면)"]
    assert any("(연·월·일주 기준, 시주 미상)" in v and v.endswith(" (시주에 있으면 달라진다)") for v in quad.values())
    q4 = run_cli("--pillars", "己巳 丁丑 甲戌 丙寅", "--injong", "丑", "--inyeon", "--json")
    assert "시지 미상" not in q4 and "시주 미상" not in q4 and "3기둥" not in q4
    # --injong-year도 달마다 같은 규칙 — 합국 달(戊戌, 세운 午)은 시지 충만, 충개고 달은 표시하지 않는다 (errata #43)
    y = json.loads(run_cli("--pillars", "己巳 丁丑 甲戌", "--injong-year", "2026", "--json"))["연간 인종"]
    goji = {r["월"]: r["사고지"] for r in y["월운 12"] if "사고지" in r}
    assert goji["戊戌"]["개폐"].startswith("합국") and goji["戊戌"]["시지 미상"] == "시지가 辰(충)이면 충개고로 바뀐다"
    assert all("시지 미상" not in g for g in goji.values() if g["개폐"].startswith("충개고"))
    assert "'시지 미상' 항목" in y["⚠️ 개폐 판정 범위"]
    assert "시지 미상" not in run_cli("--pillars", "己巳 丁丑 甲戌 丙寅", "--injong-year", "2026", "--json")


@pytest.mark.parametrize("argv", [
    ["--birth", "1999-11-25 20:00", "--gender", "M", "--pillars", "甲子 丙寅 甲子 甲子"],
    ["--pillars", "己卯 乙亥 辛巳 戊戌", "--relate", "丙午", "--year-fortune", "2026"],
    ["--year-fortune", "2026", "--inyeon"],
    ["--pillars", "己卯 乙亥"],
    ["--pillars", "己卯 乙亥 辛巳 戊戌", "--gender", "M", "--day", "2026-12-25"],   # --pillars의 성별은 육친 조각에만 쓴다(대운은 내지 않는다)
    ["--pillars", "己卯 乙亥 辛巳 戊戌", "--zasi", "same"],
    ["--pillars", "己卯 乙亥 辛巳 戊戌", "--place", "부산"],               # --injong-year 없이
    ["--year-fortune", "2026", "--yongsin", "水"],
    ["--year-fortune", "2026", "--gender", "F", "--lunar"],
    ["--export-tables", "--birth", "1990-01-01 10:00"],
    ["--export-tables", "--janggan", "wolryul"],                       # 표 묶음은 학파와 상관없이 같다
    ["--export-tables", "--json"],
    ["--data-files", "--export-tables"],
    ["--data-files", "--birth", "1990-01-01 10:00"],
    ["--export-tables", "--birth", ""],
    ["--year-fortune", "2026", "--janggan", "wolryul"],
    ["--birth", "1990-06-15 12:50", "--gender", "M", "--zone", "Asia/Tokyo", "--tz", "9"],   # --tz 9여도 한국 밖 시간대면 경도가 필요하다
])
def test_cli_conflicting_modes(argv):                     # 한쪽 옵션을 말없이 버리지 않는다
    with pytest.raises(SystemExit) as e:
        run_cli(*argv)
    assert isinstance(e.value.code, str)


def test_pillars_with_gender_only_adds_kin():
    a, b = (json.loads(run_cli("--pillars", "己卯 乙亥 辛巳 戊戌", *g, "--json")) for g in ([], ["--gender", "F"]))
    assert "안내" in a["육친"] and "안내" not in b["육친"] and "대운" not in b
    assert {k: v for k, v in a.items() if k != "육친"} == {k: v for k, v in b.items() if k != "육친"}


def test_daewoon_age_display_matches_start_age():
    d = json.loads(run_cli("--birth", "2023-08-12 15:23", "--gender", "M", "--json"))["대운"]
    assert d["start_age"] == 1 and d["age_exact"] == 1.49 and "만 1년 5개월" in d["나이 기준"] and "반올림한 관례 정수" in d["나이 기준"]
    d = json.loads(run_cli("--birth", "2026-02-04 05:30", "--gender", "F", "--json"))["대운"]     # 0으로 반올림되면 최소 1세 관례
    assert d["start_age"] == 1 and d["나이 기준"].startswith("대운수 1은 출생 후 경과 연수(만 0년 0개월)를 반올림하면 0이라 최소 1세 관례")


def test_daewoon_age_particle():                           # 대운수 N은/는 — 숫자 읽기(일·삼·육·칠·팔·십은, 이·사·오·구는)
    want = dict(zip(range(1, 11), "은는은는는은은은는은"))
    seen = set()
    for m in range(1, 13):
        for dd, g in [(1, "M"), (11, "F"), (21, "M")]:
            d = json.loads(run_cli("--birth", f"1990-{m:02d}-{dd:02d} 12:00", "--gender", g, "--json"))["대운"]
            seen.add(d["start_age"])
            assert d["나이 기준"].startswith(f"대운수 {d['start_age']}{want[d['start_age']]} "), d["나이 기준"]
    assert len(seen) >= 6, seen


def test_shared_outputs():                                  # web_parity.test.mjs '신살·원국 지지 관계·일간 뿌리'와 같은 명조·같은 값
    d = json.loads(run_cli("--birth", "2001-07-10 22:00", "--gender", "M", "--json"))
    assert d["pillars"] == ["辛巳", "乙未", "甲戌", "乙亥"]
    assert d["신살"]["원국 지지 관계"] == {"년지巳—월지未": ["방합 일부(2자)"], "년지巳—일지戌": ["원진", "귀문"], "년지巳—시지亥": ["충"],
                                     "월지未—일지戌": ["형", "파"], "월지未—시지亥": ["반합(왕지 미포함)"]}
    ind = d["신살"]["개별 신살"]
    assert ind["천을귀인(B)"][0] == "월지未" and ind["천라(C)"] == ["戌亥 동시 존재"] and ind["백호대살(B)"] == ["월주 乙未"]
    assert ind["문창귀인(B)"] == ["巳 @ 년지"] and ind["학당귀인(B)"] == ["亥 @ 시지"] and d["tonggn"]["일간甲"] == ["월지未(묘고)", "시지亥(생지)"]
    d = json.loads(run_cli("--birth", "1960-01-19 19:30", "--gender", "M", "--json"))
    assert d["pillars"] == ["己亥", "丁丑", "丙午", "戊戌"]
    assert d["신살"]["개별 신살"]["양인(A)"] == ["일지"] and d["신살"]["개별 신살"]["천을귀인(B)"][0] == "년지亥"
    assert d["신살"]["원국 지지 관계"]["월지丑—일지午"] == ["지지육해", "원진", "귀문"] and d["신살"]["원국 지지 관계"]["월지丑—시지戌"] == ["형"]
    assert d["tonggn"]["일간丙"] == ["일지午(록왕)", "시지戌(묘고)"]


def test_shinsal_individual_entries():                    # 금여·홍염·지망·괴강(시주·포함 견해)·고신·과숙·삼재(년지 기준) — web_parity '개별 신살'과 같은 명조
    d = json.loads(run_cli("--birth", "1977-07-07 08:30", "--gender", "M", "--json"))
    assert d["pillars"] == ["丁巳", "丙午", "乙丑", "庚辰"]
    ind = d["신살"]["개별 신살"]
    assert (ind["금여(C)"], ind["홍염살(C~D)"], ind["지망(C)"], ind["괴강(B)"], ind["고신·과숙(C)"]) == \
           (["巳 @ 년지"], ["午 @ 월지"], ["辰巳 동시 존재"], ["시주 庚辰"], ["과숙 辰"])
    assert d["신살"]["삼재(B~C)"] == "巳酉丑생 → 삼재 해당 년지: 亥子丑"
    d = json.loads(run_cli("--birth", "1980-11-14 20:30", "--gender", "F", "--json"))
    assert d["pillars"] == ["庚申", "丁亥", "辛卯", "戊戌"]
    ind = d["신살"]["개별 신살"]
    assert (ind["금여(C)"], ind["괴강(B)"], ind["고신·과숙(C)"], ind["천라(C)"]) == (["亥 @ 월지"], ["시주 戊戌(포함 견해)"], ["고신 亥"], ["戌亥 동시 존재"])
    assert d["신살"]["삼재(B~C)"] == "申子辰생 → 삼재 해당 년지: 寅卯辰"          # 일지 卯(亥卯未)가 아니라 년지 申 기준


def test_small_outputs():                                  # 이중 입묘·격위·학파 차이·윤달 안내 — 다른 테스트가 지나가지 않는 출력
    assert {g: [S.ijung_ipmyo(g, z) for z in "辰戌丑未"] for g in "甲丙庚"} == \
           {"甲": [[], ["편재"], ["정재"], []], "丙": [[], ["식신"], ["상관"], []], "庚": [[], ["편인"], ["정인"], []]}   # 墓이면서 그 지지 장간인 십성만
    assert S.stem_relations([("년간", "甲"), ("월간", "丙"), ("일간", "己")]) == {"년간甲—일간己": ["천간합(土)", "격위(사이에 다른 천간 — 합력 약화, 22 §1-3)"]}
    g = json.loads(run_cli("--pillars", "甲子 丁卯 丙寅 甲午", "--json"))["격 후보"]
    assert g["학파 차이"].startswith("월률분야 기준이면 卯 여기 甲(편인)도 투출로 본다")
    d = json.loads(run_cli("--birth", "2023-02-10 12:00", "--gender", "M", "--lunar", "--json"))
    assert "그해 2월은 윤달이 있다 — 윤2월 출생이면 --leap: 양력 2023-03-31" in d["입력"]["입력 시각"]


def test_quadrant_matches_doc():                           # 32번 §5-2 4분면 표 = saju_calc.QUADRANT
    sec = F.read_ref("32_injong.md").split("### 5-2.")[1].split("\n\n```")[0]
    rows = [[c.strip().replace("**", "") for c in l.strip().strip("|").split("|")] for l in sec.splitlines() if l.startswith("| **")]
    got = {(r[0], st): cell for r in rows for st, cell in zip(("활", "전", "장"), r[1:])}
    assert got == S.QUADRANT


def test_gongmang_same_branch_twice():                     # 같은 공망 지지가 두 자리에 있으면 둘 다 (웹과 같다)
    d = json.loads(run_cli("--birth", "1971-06-15 23:10", "--gender", "F", "--json"))
    assert d["pillars"] == ["辛亥", "甲午", "辛未", "己亥"] and d["신살"]["개별 신살"]["공망(A~B)"] == ["공망지 戌亥", "년지亥", "시지亥"]


def test_cli_warnings():
    d = json.loads(run_cli("--birth", "1960-06-15 12:00", "--gender", "M", "--json"))
    w = " ".join(d["경고"])
    assert "서머타임" in w and "UTC+8:30" in w
    d = json.loads(run_cli("--birth", "2026-02-04 05:03", "--gender", "M", "--json"))
    assert any("2분 이내" in x and "연주·월주를 재확인" in x for x in d["경고"])          # 입춘은 연주·대운 순역까지 가른다
    for b, pz in [("2026-02-04 05:30", "연주·월주를 가른다"), ("2026-02-03 12:00", "연주·월주를 가른다"),
                  ("2026-03-05 12:00", "정확도가 월주를 가른다")]:
        w = " ".join(json.loads(run_cli("--birth", b, "--gender", "M", "--json"))["경고"])
        assert "±24시간 이내" in w and pz in w, (b, w)


def test_cli_korean_dst_offset_as_tz():                   # 한국 서머타임 기간의 --tz 10·9.5는 서머타임으로 받는다 (errata #43·#44)
    same = lambda d: (d["pillars"], d["입력"]["시각 보정(분)"], d["절기"]["월 구간"], d["대운"]["start_date"], d["대운"]["ref"],
                      [x["start"] for x in d["대운"]["list"]])
    for b, tz, g in [("1987-07-01 12:00", "10", "M"), ("1958-07-01 12:00", "9.5", "M"), ("1987-07-01 07:28", "10", "F"),
                     ("1987-05-16 12:35", "10", "F"), ("1958-06-30 12:37", "9.5", "M")]:   # 절입·대운 날짜도 그날의 한국 시계로 적는다
        auto = json.loads(run_cli("--birth", b, "--gender", g, "--json"))
        fixed = json.loads(run_cli("--birth", b, "--gender", g, "--tz", tz, "--json"))
        assert same(fixed) == same(auto), b
        assert fixed["입력"]["시간대"].startswith(f"UTC+{tz}(고정, 서머타임)")
        std = "9" if tz == "10" else "8.5"
        assert all(any(f"이미 표준시라면 --tz {std}로 다시 계산" in w for w in r["경고"]) for r in (auto, fixed))
        assert any("UTC+8:30" in w for w in auto["경고"]) == (tz == "9.5") and not any("UTC+8:30" in w for w in fixed["경고"])
    gap = " ".join(json.loads(run_cli("--birth", "1987-05-10 02:30", "--gender", "M", "--json"))["경고"])
    assert "전환 뒤 시계로 읽으면 丁卯 乙巳 己未 甲子" in gap
    d = json.loads(run_cli("--birth", "1987-05-10 02:30", "--gender", "M", "--tz", "10", "--json"))    # 경고가 알려 준 '전환 뒤' 값을 그대로 다시 낸다
    assert d["pillars"] == ["丁卯", "乙巳", "己未", "甲子"]


def test_cli_dst_offset_outside_korean_dst():              # 한국 서머타임 기간이 아니거나 경도가 한국 밖이면 --tz 10·9.5는 그 지역 표준시 (errata #44)
    with pytest.raises(SystemExit) as e:
        run_cli("--birth", "2000-07-01 14:00", "--gender", "M", "--tz", "10")
    assert "한국 밖 시간대(UTC+10)에는 출생지 경도가 필요하다" in str(e.value.code) and "서머타임 기간" in str(e.value.code)
    key = lambda d: (d["pillars"], d["입력"]["표준시"], d["입력"]["보정 후"], d.get("경고", []), d["대운"]["start_date"])
    for b, tz, lon, zone, extra, hour in [("2000-07-01 12:50", "10", "151.21", "Australia/Sydney", [], "壬午"),
                                          ("2000-07-01 14:00", "10", "151.21", "Australia/Sydney", [], "癸未"),
                                          ("2000-07-01 13:10", "9.5", "130.84", "Australia/Darwin", ["--no-solar-correction"], "癸未"),
                                          ("2000-07-01 13:10", "9.5", "130.84", "Australia/Darwin", [], "壬午"),
                                          ("1958-07-01 12:00", "9.5", "138.6", "Australia/Adelaide", [], "庚午")]:   # 1958 한국 서머타임 기간이지만 경도가 한국 밖
        fixed = json.loads(run_cli("--birth", b, "--gender", "M", "--tz", tz, "--longitude", lon, *extra, "--json"))
        auto = json.loads(run_cli("--birth", b, "--gender", "M", "--zone", zone, "--longitude", lon, *extra, "--json"))
        assert key(fixed) == key(auto) and fixed["pillars"][3] == hour, (b, zone)
        assert fixed["입력"]["시간대"] == f"UTC+{tz}(고정) " + auto["입력"]["시간대"].split(" ", 1)[1]


def test_dst_advice_particle():                            # 「--tz N으로/로」 — 영·삼·육·십은 으로 (errata #44)
    for b, zone, lon, want in [("2000-07-15 12:00", "Europe/London", "-0.12", "--tz 0으로"), ("2000-07-15 12:00", "Europe/Moscow", "37.62", "--tz 3으로"),
                               ("2000-01-15 12:00", "Australia/Sydney", "151.21", "--tz 10으로"), ("2000-01-15 12:00", "America/Sao_Paulo", "-46.63", "--tz -3으로"),
                               ("1987-07-01 12:00", "Asia/Seoul", "126.98", "--tz 9로")]:
        d = json.loads(run_cli("--birth", b, "--gender", "M", "--zone", zone, "--longitude", lon, "--json"))
        assert any(f"이미 표준시라면 {want} 다시 계산" in w for w in d["경고"]), (zone, d["경고"])


def test_cli_correction_boundary_warning():              # errata #30
    d = json.loads(run_cli("--birth", "2000-01-07 23:20", "--gender", "M", "--json"))
    assert d["pillars"][2:] == ["甲子", "乙亥"]
    assert any("乙丑일 丙子시" in w and "일주·시주가 갈린다" in w for w in d["경고"])
    d = json.loads(run_cli("--birth", "2000-01-07 12:00", "--gender", "M", "--json"))
    assert not any("경계 출생" in w for w in d.get("경고", []))


def test_cli_year_range():
    for argv in [["--birth", "1500-01-01 12:00", "--gender", "M"], ["--year-fortune", "2200"],
                 ["--pillars", "己卯 乙亥 辛巳 戊戌", "--injong-year", "1200"],
                 ["--pillars", "己卯 乙亥 辛巳 戊戌", "--inyeon-scan", "2090:2110"]]:
        with pytest.raises(SystemExit) as e:
            run_cli(*argv)
        assert "년" in str(e.value.code), argv


def test_cli_numeric_ranges():
    b = ["--birth", "2000-01-01 12:00", "--gender", "M"]
    for argv, word in [(b + ["--tz", "99"], "--tz"), (b + ["--longitude", "nan"], "--longitude"),
                       (b + ["--longitude", "200"], "--longitude"),
                       (["--birth", "2060-01-01 12:00", "--gender", "M", "--lunar"], "변환표 범위"),
                       (b + ["--eot", "--no-solar-correction"], "함께 쓸 수 없다"),
                       (["--pillars", "己卯 乙亥 辛巳 戊戌", "--combo", ""], "--combo"),
                       (["--pillars", "己卯 乙亥 辛巳 戊戌", "--relate", ""], "--relate"),
                       (["--pillars", "己卯 乙亥 辛巳 戊戌", "--injong", " "], "--injong"),
                       (["--pillars", "己卯 乙亥 辛巳 戊戌", "--inyeon", "--yongsin", ""], "--yongsin"),
                       (["--pillars", "己卯 乙亥 辛巳 戊戌", "--inyeon-scan", ""], "--inyeon-scan")]:
        with pytest.raises(SystemExit) as e:
            run_cli(*argv)
        assert word in str(e.value.code), argv


def test_cli_yongsin_options():
    ps = ["--pillars", "己卯 乙亥 辛巳 戊戌"]
    d = json.loads(run_cli(*ps, "--inyeon", "--yongsin", "수,토", "--yongsin-role", "생금", "--json"))
    assert d["상대 지지 정합도"]["辰"]["용신 방향"] == "◎"
    for extra in [["--yongsin", "水,土"], ["--inyeon-activity"], ["--inyeon", "--yongsin", "물"],
                  ["--inyeon", "--yongsin", "水,火", "--yongsin-role", "생금"]]:
        with pytest.raises(SystemExit) as e:
            run_cli(*ps, *extra)
        assert isinstance(e.value.code, str), extra


def test_pillars_input_checked_against_month_and_hour_rules():
    assert S._pillars_warnings(["己卯", "乙亥", "辛巳", "戊戌"]) == []
    assert S._pillars_warnings(["甲子", "丙寅", "甲子", "丙子"]) == []    # 야자시설 익일 일간 시두
    w = S._pillars_warnings(["乙亥", "戊戌", "癸巳", "丁卯"])
    assert len(w) == 2 and "월두법" in w[0] and "시두법" in w[1]
    d = json.loads(run_cli("--pillars", "乙亥 戊戌 癸巳 乙卯", "--json"))
    assert any("월두법" in x for x in d["경고"])


def test_cli_rejects_invalid_ganzhi():
    with pytest.raises(SystemExit):
        run_cli("--pillars", "戊未 丙戌 癸巳 乙卯")
    with pytest.raises(SystemExit):
        run_cli("--pillars", "己卯 乙亥 辛巳 戊戌", "--relate", "甲丑")


def test_brief_drops_norms():
    assert S.brief({"⚠️ 규범": 1, "a": {"⚠️ x": 2, "b": [{"⚠️ y": 3, "c": 4}]}}) == {"a": {"b": [{"c": 4}]}}
    full = json.loads(run_cli("--pillars", "己卯 乙亥 辛巳 戊戌", "--injong", "酉", "--json"))
    short = json.loads(run_cli("--pillars", "己卯 乙亥 辛巳 戊戌", "--injong", "酉", "--brief", "--json"))
    assert len(json.dumps(short, ensure_ascii=False)) < len(json.dumps(full, ensure_ascii=False))
    assert "※" in short


def test_export_tables():
    t = json.loads(run_cli("--export-tables"))
    assert t["JANGGAN"] == S.JANGGAN_SCHOOLS["jangan_ga"]
    assert set(t["CHEONGAN_CHUNG"]) == {"甲庚", "乙辛", "丙壬", "丁癸"}
    assert t["YANGIN"] == S.YANGIN and t["ROK"]["戊"] == "巳"


# ── 궁통보감 json — 이미 고친 달이 옛 오류로 돌아가지 않도록 ───────────
@pytest.mark.parametrize("g,z,order,quote", [
    ("戊", "寅", "丙甲癸", "正二月先丙后甲，癸又次之"),       # errata #29 ①
    ("戊", "卯", "丙甲癸", "正二月先丙后甲，癸又次之"),
    ("壬", "亥", "戊丙庚", "十月壬水、专用戊丙，次取庚金"),     # #29 ②
    ("甲", "卯", "庚戊丙丁", "二月甲木，庚金得所"),            # #29 ③ — 正二月 공통 단락을 卯 단독처럼 자르지 않는다
    ("庚", "寅", "丙甲丁", "丙甲为上，丁火次之"),             # #32 ①
    ("癸", "寅", "辛丙庚", "先用辛金"),                       # #32 ②
    ("丁", "申", "甲庚丙", "七月丁火"),                       # #32 ③ — 三秋 공통 문장이 아니라 七月 단락
    ("丁", "酉", "甲庚丙", "三秋丁火，退气柔弱，耑用甲木"),
])
def test_johu_fixed_months(g, z, order, quote):
    e = F.johu_table()[g][z]
    assert "".join(e["order"]) == order
    assert quote in e["quote"]


# 6차 검수(errata #38)에서 원문과 120개월을 모두 대조한 취용 순서 — 寅월부터 丑월까지.
# 원문이 순위 말을 두지 않은 글자 쌍(「庚辛壬参酌并用」 등)은 check_consistency가 원문에서 순서를 읽어 낼 수 없으므로, 여기서 고정한다.
# 바꾸려면 원문 근거와 함께 이 표·johu_wonmun.json·01~10번 문서·00_errata.md를 같이 고친다.
JOHU_PINNED = {
    "甲": "丙癸 庚戊丙丁 庚壬 癸丁庚 癸丁庚 丁庚 丁庚 丁丙庚 丁壬癸庚 庚丁丙戊 丁庚丙 庚丁",
    "乙": "丙癸 丙癸 癸丙 癸辛庚 癸丙 丙癸 丙己癸 癸丙丁 癸辛 丙戊 丙 丙",
    "丙": "壬庚 壬己 壬甲 壬庚癸 壬庚 壬庚 壬戊 壬癸 甲壬 甲戊庚壬 壬戊 壬甲",
    "丁": "庚甲 庚甲 甲庚 甲庚 壬庚癸 甲壬 甲庚丙 甲庚丙 甲庚 甲庚 甲庚 甲庚",
    "戊": "丙甲癸 丙甲癸 甲丙癸 甲丙癸 壬甲丙 癸丙甲 丙癸甲 丙癸 甲癸丙 甲丙 丙甲 丙甲",
    "己": "丙戊 甲癸丙 丙癸甲 癸丙 癸丙 癸丙 癸丙辛 癸丙辛 甲癸丙辛 丙甲戊 丙甲 丙甲",
    "庚": "丙甲丁 丁甲庚丙 甲丁 壬戊丙 壬癸 丁甲 丁甲 丁甲丙 甲壬 丁丙甲 丁甲丙 丙丁甲",
    "辛": "己壬庚 壬甲 壬甲 壬甲癸 己壬癸 壬庚 壬甲戊 壬甲 壬甲 壬丙 壬丙 丙壬戊己",
    "壬": "庚丙戊 戊辛庚 甲庚 壬辛庚癸 癸庚辛 辛甲癸 戊丁 甲庚 甲丙 戊丙庚 戊丙 丙丁甲",
    "癸": "辛丙庚 庚辛 丙辛甲 辛庚壬 庚辛壬癸 庚辛壬癸 丁甲 辛丙 辛甲壬癸 庚辛 丙辛 丙丁",
}


def test_johu_orders_pinned():
    table = F.johu_table()
    got = {g: " ".join("".join(table[g][z]["order"]) for z in S.MONTH_ZHI) for g in S.GAN}
    assert got == JOHU_PINNED


def test_johu_docs_pinned():
    """01~10번 본문을 절마다 고정한다 — 산문의 순서·순위·달 수 표기는 검사기가 다 읽지 못해 되돌림을 이 고정이 잡는다(errata #40).
    일부러 고쳤으면 python3 tests/build_fixtures.py --johu 로 다시 고정하고, 원문 근거를 errata에 적고, 바뀐 줄을 리뷰한다."""
    with open(F.DOCS, encoding="utf-8") as f:
        pinned = json.load(f)
    got = F.johu_docs()
    diff = [f"{name} {t}" for name in sorted(set(got) | set(pinned))
            for t in sorted(set(got.get(name, {})) | set(pinned.get(name, {})))
            if got.get(name, {}).get(t) != pinned.get(name, {}).get(t)]
    assert not diff, "고정 값과 다른 절(일부러 고쳤으면 --johu로 다시 고정): " + " / ".join(diff[:12])


def test_johu_quotes_pinned():
    """json 인용과 01~10번 '원문' 줄 인용을 고정한다 — 원문 문장을 빼거나 옛 인용으로 되돌리면 검사기가 못 잡는 경우가 있다(errata #39).
    인용을 일부러 바꿨으면 python3 tests/build_fixtures.py --johu 로 다시 고정하고 바뀐 줄을 리뷰한다."""
    with open(F.QUOTES, encoding="utf-8") as f:
        pinned = json.load(f)
    got = F.johu_quotes()
    diff = [f"{g}{z}" for g in S.GAN for z in S.MONTH_ZHI if got[g][z] != pinned[g][z]]
    assert not diff, f"인용이 고정 파일과 다른 달: {' '.join(diff)}"


def test_root_grade_earth():                               # 土는 화토동법 — 巳·午 록왕(건록격과 같다), 寅 장생 (errata #45)
    d = json.loads(run_cli("--pillars", "甲子 己巳 戊寅 壬子", "--json"))
    assert d["tonggn"]["일간戊"] == ["월지巳(록왕)", "일지寅(생지)"]
    assert d["격 후보"]["후보"][0]["격"].startswith("건록")
    assert json.loads(run_cli("--pillars", "甲子 庚午 己丑 甲子", "--json"))["tonggn"]["일간己"] == ["월지午(록왕)", "일지丑(록왕)"]


def test_place_zone_38th_parallel():                       # 개성·속초 — 1948~50년 남한 서머타임은 그때의 관할로 (errata #45)
    kae = json.loads(run_cli("--birth", "1949-07-01 10:10", "--place", "개성", "--gender", "M", "--json"))
    ref = json.loads(run_cli("--birth", "1949-07-01 10:10", "--longitude", "126.555", "--zone", "Asia/Seoul", "--gender", "M", "--json"))
    assert kae["pillars"] == ref["pillars"] and kae["입력"]["시간대"].startswith("KDT")
    sok = json.loads(run_cli("--birth", "1949-07-01 10:10", "--place", "속초", "--gender", "M", "--json"))
    assert sok["pillars"][3] == "乙巳" and not any("서머타임" in w for w in sok.get("경고", []))
    war = json.loads(run_cli("--birth", "1950-07-01 10:10", "--place", "개성", "--gender", "M", "--json"))
    assert any("개성은 6·25 전쟁 중 관할이 오간 곳" in w for w in war["경고"])
    for z, tzname in [("Asia/Seoul", "KDT"), ("Asia/Pyongyang", "KST")]:       # 경고가 권하는 재계산이 실제로 돈다
        re_ = json.loads(run_cli("--birth", "1950-07-01 10:10", "--place", "개성", "--zone", z, "--gender", "M", "--json"))
        assert re_["입력"]["시간대"].startswith(tzname) and not any("관할이 오간" in w for w in re_.get("경고", []))
    assert json.loads(run_cli("--birth", "1900-03-01 11:00", "--place", "개성", "--gender", "M", "--json"))["pillars"][3] == "戊午"   # 분할 전은 그대로
    assert not json.loads(run_cli("--birth", "1960-07-01 10:10", "--place", "개성", "--gender", "M", "--json")).get("경고")


def test_injong_year_tz_is_birth_only():                   # 출생 시각용 --tz(한국 오프셋)를 그해 월운 절입에 쓰지 않는다 (errata #45)
    def jie(*extra):
        d = json.loads(run_cli(*extra, "--gender", "M", "--injong-year", "2026", "--json"))
        return [r["절입"] for r in d["연간 인종"]["월운 12"]]
    auto = jie("--birth", "1987-07-15 10:00")
    assert auto[0] == "입춘 2026-02-04 05:02" and auto[7] == "백로 2026-09-07 23:41"
    for b, tz in [("1987-07-15 10:00", "10"), ("1957-07-01 10:00", "8.5"), ("1958-07-01 12:00", "9.5"), ("1970-07-01 12:00", "9")]:
        assert jie("--birth", b, "--tz", tz) == auto, (b, tz)
    sydney = json.loads(run_cli("--birth", "1987-07-15 10:00", "--gender", "M", "--tz", "10", "--longitude", "151.21", "--injong-year", "2026", "--json"))
    assert sydney["대운"]["start_date"] == "1989-12-26" and sydney["연간 인종"]["월운 12"][0]["절입"] == "입춘 2026-02-04 06:02"   # 한국 밖이면 그 고정 오프셋
    for b, tz, same_instant in [("1965-01-01 12:00", "8.5", "1965-01-01 12:30"), ("1958-01-15 12:00", "9", "1958-01-15 11:30")]:
        fixed = json.loads(run_cli("--birth", b, "--tz", tz, "--gender", "M", "--json"))["대운"]      # 대운 날짜도 그날의 한국 시계로
        auto = json.loads(run_cli("--birth", same_instant, "--gender", "M", "--json"))["대운"]
        assert (fixed["ref"], fixed["start_date"]) == (auto["ref"], auto["start_date"]), b


def test_inyeon_counts_by_doc():                            # 33번 §4-1·§5-4 — 세 가지를 하나씩, 격각·복음 제외, 활동은 식상 최고조 + 도화/일간 활 (errata #45)
    scan = lambda p, y, *x: json.loads(run_cli("--pillars", p, "--inyeon-scan", f"{y}:{y}", *x, "--json"))["인연 스캔"]["연도"][0]
    r = scan("庚午 辛巳 庚午 丙子", 2033)
    assert r["발동"] == "약" and r["신호"] == ["배우자궁 지지육해·원진·귀문"]
    assert scan("庚子 戊寅 庚子 丙子", 2032)["발동"] == "무"                    # 복음만
    assert scan("甲子 丙寅 丁巳 甲辰", 2035)["발동"] == "무"                     # 격각만
    assert scan("甲子 丙寅 甲子 丙寅", 2033, "--inyeon-activity")["활동"]["활동"] == "중"   # 일간 관대(활)만
    assert scan("庚子 戊寅 庚子 丙子", 2030, "--inyeon-activity")["활동"]["활동"] == "약"   # 홍염만
    assert S.baeuja_gung([("甲","午"), ("甲","子"), ("甲","丑"), ("甲","子")])["간섭 강도"].startswith("부정 관계 2건")   # 丑午 해·원진·귀문 = 2


def test_johu_lookup_points_to_month_section():
    """조후 출력은 json 취용 순서와, 01~10번에서 그 달 절·요약 매트릭스만 읽을 줄 범위를 낸다 — 120개월 전부."""
    table = F.johu_table()
    for g in S.GAN:
        path = os.path.join(ROOT, "references", S.GUNGBOK_FILE[g])
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
        for z in S.MONTH_ZHI:
            j = S.johu_lookup(g, z)
            assert j["취용 순서"].split(" → ")[0].startswith(table[g][z]["order"][0])
            mon, mat = j["읽을 곳"]
            a, b = map(int, re.search(r"(\d+)~(\d+)줄", mon).groups())
            assert f"({z}月生)" in lines[a - 1] and lines[a - 1].startswith("###")
            assert not any(ln.startswith("#") and "月生" in ln for ln in lines[a:b])   # 다음 달로 넘치지 않는다
            a, _ = map(int, re.search(r"(\d+)~(\d+)줄", mat).groups())
            assert "조후 요약 매트릭스" in lines[a - 1]


# ── 물상 쌍 (references/38_mulsang.md, errata #50) ──
def test_mulsang_relation_both_sides():
    assert S.mulsang_relation("己", "壬") == "己克壬 · 己 일간에게 壬 = 정재 · 壬 일간에게 己 = 정관"
    assert S.mulsang_relation("丁", "壬").endswith("천간합(木)")
    assert S.mulsang_relation("丙", "壬").startswith("壬克丙") and S.mulsang_relation("丙", "壬").endswith("천간충")
    assert S.mulsang_relation("甲", "甲") == "같은 글자 · 서로 비견"
    assert S.mulsang_key("壬", "己") == "己·壬"


def test_mulsang_pairs_point_to_doc_headings():
    """원국 출력의 '물상 쌍'은 일간이 낀 쌍이 먼저이고, 줄 범위의 첫 줄이 38번 §3 항목 머리다."""
    d = S.analyze_pillars(["己亥", "丙寅", "己巳", "壬申"])
    mp = d["물상 쌍"]
    keys = list(mp)
    assert len(keys) == 6 and all("일간" in k for k in keys[:3]) and not any("일간" in k for k in keys[3:])
    lines = F.read_ref(S.MULSANG_DOC).split("\n")
    for k, v in mp.items():
        m = re.match(r"38_mulsang\.md (\d+)~(\d+)줄 \((.·.)\)$", v)
        assert m, v
        assert lines[int(m.group(1)) - 1] == f"### {m.group(3)}"
        assert lines[int(m.group(2)) - 1].startswith("- **등급**")
    # 55항목 전부 문서에서 찾는다(포인터가 '§3 X·Y'로 떨어지지 않는다)
    for i, a in enumerate(S.GAN):
        for b in S.GAN[i:]:
            v = S.mulsang_pairs([("일간", a), ("운", b)])
            assert "줄" in next(iter(v.values()))


def test_relate_has_mulsang_pair():
    r = S.relate_to_unse(["己亥", "丙寅", "己巳", "壬申"], "壬午", label="세운")
    assert list(r["물상 쌍"]) == ["일간己—세운壬"] and "(己·壬)" in r["물상 쌍"]["일간己—세운壬"]


def test_combo_year_matches_monthly_combo():               # --combo-year 요약표는 달마다 --combo를 돌린 것과 같다 (errata #51)
    P = "己卯 乙亥 辛巳 戊戌"
    d = json.loads(run_cli("--pillars", P, "--combo-year", "2026", "--combo-daewoon", "辛未", "--json"))
    assert set(d) == {"pillars", "연간 조합"}                 # 원국 분석을 되풀이해 싣지 않는다
    y = d["연간 조합"]
    assert y["세운"]["간지"] == "丙午" and y["세운"]["천간 합충"]["일간辛—세운 천간丙"] == ["천간합(水)"]
    assert [r["간지"] for r in y["월운 12"]] == [r["ganzhi"] for r in S.wolwoon_table(2026)]
    for r in y["월운 12"]:
        full = json.loads(run_cli("--pillars", P, "--combo", f"대운:辛未,세운:丙午,월운:{r['간지']}", "--json"))["조합 판정"]
        want = sorted(c["조합"] for c in full["지지 3자 조합"]["완성"]
                      if isinstance(c, dict) and c["성립"] == "운에서 완성" and any("월운" in v for v in c["구성"].values()))
        got = sorted(s.split(" — ")[0] for s in r["3자 완성"]) if r["3자 완성"] != "없음" else []
        assert got == want, r["간지"]
    aug = next(r for r in y["월운 12"] if r["간지"] == "丙申")
    assert aug["천간 합충"]["일간辛—월운 천간丙"] == ["천간합(水)"] and "육합" in aug["지지 관계"]["일지 巳"]
    for bad in (["--combo-daewoon", "辛未"], ["--combo-year", "2027", "--relate", "丙午"], ["--combo-year", "1200"]):
        with pytest.raises(SystemExit):
            run_cli("--pillars", P, *bad)


# ── --day 일진 표 (errata #56) ──
DAY_P = "己卯 乙亥 辛巳 戊戌"

def _day(*args):
    return json.loads(run_cli("--pillars", DAY_P, *args, "--json"))["일진 표"]


def test_day_layers_match_combo_and_known_ganzhi():
    t = _day("--combo-daewoon", "辛未", "--day", "2026-12-24:2027-02-05")
    rows = {r["날짜"][:10]: r for r in t["일진"]}
    assert len(rows) == 44
    assert rows["2026-12-24"]["날짜"].endswith("(목)") and rows["2026-12-24"]["간지"] == "壬申"
    assert rows["2027-01-01"]["간지"] == "庚辰"
    for iso, r in rows.items():                             # 요일·60갑자가 하루씩 이어진다
        d = date.fromisoformat(iso)
        assert r["날짜"][11] == "월화수목금토일"[d.weekday()]
        assert r["간지"] == S.day_pillar(datetime(d.year, d.month, d.day, 12))
    # 월운·세운 경계: 소한·입춘
    assert rows["2027-01-05"]["월운"] == "庚子" and "23:10 소한" in rows["2027-01-05"]["절입"]
    assert rows["2027-01-06"]["월운"] == "辛丑"
    assert rows["2027-02-04"]["월운"] == "壬寅" and "세운도" in rows["2027-02-04"]["절입"]
    assert t["배경"]["辛丑월"]["세운"] == "丙午" and t["배경"]["壬寅월"]["세운"] == "丁未"


def test_day_marks_already_standing_combo():               # 대운 未로 亥卯未가 이미 섰으면 亥·卯·未일은 '완성'이 아니라 겹침
    seen = set()
    for r in _day("--combo-daewoon", "辛未", "--day", "2026-12-24:2027-01-04")["일진"]:
        for c in r.get("3자 완성", []):
            if "亥卯未" in c:
                seen.add(r["간지"][1]); assert "이미 섬" in c, r
    assert seen == set("亥卯未")
    rows = _day("--day", "2026-12-24:2027-01-04")["일진"]      # 대운이 없으면 未일에 새로 선다
    c = [c for r in rows if r["간지"][1] == "未" for c in r.get("3자 완성", []) if "亥卯未" in c]
    assert c and all("이미 섬" not in x for x in c)


def test_day_signs_use_both_bases_and_yongsin():
    rows = {r["간지"][1]: r.get("신호", []) for r in _day("--day", "2026-12-24:2027-01-04", "--yongsin", "水")["일진"]}
    assert "도화(년지 기준)" in rows["子"] and "도화(일지 기준)" in rows["午"]       # 년지 卯→子, 일지 巳→午
    assert "월지 충" in rows["巳"] and "일지 충" in rows["亥"]
    assert any("용신 오행" in s and "지지 子" in s for s in rows["子"])
    assert "공망" in rows["申"] and "공망" in rows["酉"]


def test_day_single_has_hours_and_boundary():
    t = _day("--day", "2026-12-24")
    assert len(t["시진"]) == 12
    assert t["시진"][0].startswith("23:33~01:32 庚子") and t["시진"][6].startswith("11:33~13:32 丙午")
    assert t["일진 경계"].startswith("12-23 23:33 ~ 12-24 23:32")
    for s in t["시진"]:                                      # 구간 가운데 시각으로 뽑은 시주와 같다
        hh, mm = map(int, s[:5].split(":"))
        civil = datetime(2026, 12, 24, 12) if hh != 23 else datetime(2026, 12, 24, 0, 30)
        if hh != 23: civil = datetime(2026, 12, 24, hh, mm)
        loc = S.resolve_time(civil)["local"]
        assert S.hour_pillar("壬", loc)[0] == s.split()[1]


def test_day_daewoon_auto_from_birth():
    B = ["--birth", "1999-11-25 20:00", "--gender", "M"]
    dw = json.loads(run_cli(*B, "--json"))["대운"]
    second = dw["list"][1]
    y, m = map(int, second["start"].split("-"))
    after = f"{y + (m == 12)}-{m % 12 + 1:02d}-15"
    t = json.loads(run_cli(*B, "--day", after, "--json"))["일진 표"]
    assert [v["대운"] for v in t["배경"].values()] == [second["ganzhi"]]
    before = f"{y - (m == 1)}-{(m - 2) % 12 + 1:02d}-15"
    t = json.loads(run_cli(*B, "--day", before, "--json"))["일진 표"]
    assert [v["대운"] for v in t["배경"].values()] == [dw["list"][0]["ganzhi"]]


def test_day_spec_today_and_errors():
    d = date(2026, 12, 24)
    assert S.parse_day_spec("오늘", d) == (d, d)
    assert S.parse_day_spec("오늘:+13", d) == (d, date(2027, 1, 6))
    assert S.parse_day_spec("내일:2026-12-31", d) == (date(2026, 12, 25), date(2026, 12, 31))
    for bad in ("12-24", "2026-13-01", "2027-01-05:2027-01-01", "오늘:+62", "1200-01-01"):
        with pytest.raises(SystemExit):
            S.parse_day_spec(bad, d)
    for bad in (["--day", "오늘", "--combo-year", "2027"], ["--day", "오늘", "--relate", "丙午"], ["--day", " "]):
        with pytest.raises(SystemExit):
            run_cli("--pillars", DAY_P, *bad)


# ── 상신(相神) 고리 — references/39_sangsin.md ───────────────────────

def _corpus():
    return {name: ps for _, name, ps in F.corpus_cases()}


def _chain_ids(ps):
    gun = S.gyeok_gun(S.gyeok_candidates(ps)["후보"][0]["격"])
    return {c["조각"]["id"] for c in S.sangsin_chains(ps, gun)[0]}


def test_sangsin_matches_original_cases():
    """원문이 상신을 직접 말한 명조에서 그 고리가 나온다. 어긋남은 39번 §5에 적은 하나뿐이다."""
    cases = _corpus()
    want = [(m, r["id"]) for r in S.sangsin_table()["적용"] for m in r.get("명조", [])]
    miss = [(m, i) for m, i in want if i not in _chain_ids(cases[m])]
    assert miss == [("论偏官-03", "칠살격-인-재")]
    named = {m for m, _ in want}
    more = {m for m, ps in cases.items() if _chain_ids(ps) - {i for n, i in want if n == m}}
    assert (len(cases), len(named), len(want), len(more)) == (86, 41, 43, 14)      # 39번 §5의 숫자


@pytest.mark.parametrize("gans, i, j, hap, passes", [
    # 20장 — 기준을 뽑는 데 쓰지 않은 예
    ("癸甲丙戊", 3, 0, True, False), ("戊癸丙甲", 0, 1, True, True), ("甲癸丙戊", 3, 1, True, True),
    ("癸辛丙己", 3, 0, False, False), ("癸己丙辛", 1, 0, False, True),
    ("壬戊辛丙", 0, 3, False, False), ("丙壬辛戊", 1, 0, False, True), ("戊丙辛壬", 3, 1, False, True),
    # 5·13·31·33·41장
    ("甲庚丙己", 0, 3, True, False), ("丙戊辛壬", 3, 0, False, False), ("甲壬乙戊", 3, 1, False, False),
    ("庚戊戊丙", 3, 0, False, False), ("丁己戊壬", 3, 0, False, False),
])
def test_sangsin_gap(gans, i, j, hap, passes):
    act = [(a, k) for a, k in S._stem_acts(list(gans), i, j)]
    assert [a for a, _ in act] == ["합거" if hap or frozenset((gans[i], gans[j])) in S.CHEONGAN_HAP else "제복"]
    assert (act[0][1] is None) is passes


def test_sangsin_gap_known_conflict():
    """일간이 낀 간격은 원전 용례가 갈린다 — 막힘으로 내되 후보라고 밝힌다."""
    rep = S.sangsin_report("戊戌 甲子 丁未 庚戌".split())
    assert any("庚(정재) → 월간 甲(정인)" in x and "후보" in x for x in rep["간격에 막힘"])
    assert any("시간 庚의 제복(일간이 낀 후보)" in x for r in rep["고리"] for x in r.get("상신 손상", []))


def test_sangsin_unse_grades():
    ps = "乙亥 乙酉 乙卯 丁丑".split()                     # 论偏官-01, 상신은 시간 丁 하나
    hap, = S.sangsin_unse(ps, "壬", "세운")
    assert "합거" in hap and hap.endswith("[규칙]")
    assert S.sangsin_unse(ps, "壬", "월운")[0].endswith("[후보]")
    assert "제복" in S.sangsin_unse(ps, "癸", "대운")[0]
    assert all(S.sangsin_unse(ps, g, "세운") == [] for g in "甲乙丙丁戊己庚辛")
    # 상신이 둘이면 남은 상신을 적는다 (论正官-05)
    assert "남은 상신 년간 丁" in S.sangsin_unse("丁丑 壬寅 己巳 丙寅".split(), "辛", "세운")[0]
    # 운 천간이 일간과 같으면 합거가 아니라 쟁합 (5장 「本身十干合之，不为合去」)
    line, = S.sangsin_unse("辛丑 己亥 己丑 甲戌".split(), "己", "세운")
    assert ": 쟁합 —" in line and line.endswith("[후보]")


def test_sangsin_unse_vs_chwiun():
    """상신을 합·극하는 운과 취운 장의 말을 견준 수 — 39번 §5의 숫자."""
    tot = {"일치": 0, "반대": 0, "언급 없음": 0}
    for r in S.sangsin_table()["적용"]:
        un = r.get("취운", {})
        if not un.get("꺼림") and not un.get("반김"): continue
        seen = {(S.sipsin(d, x), frozenset((u, x)) in S.CHEONGAN_HAP, S.sipsin(d, u))
                for d in S.GAN for x in S.GAN for u in S.GAN
                if d not in (x, u) and S.sipsin(d, x) in r["상신"]["십성"]
                and (frozenset((u, x)) in S.CHEONGAN_HAP or S.KE[S.OHENG[u]] == S.OHENG[x])}
        for _, _, u in seen:
            tot["일치" if u in un["꺼림"] else "반대" if u in un["반김"] else "언급 없음"] += 1
    assert tot == {"일치": 58, "반대": 18, "언급 없음": 64}


def test_sangsin_without_data(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "REF_DIR", str(tmp_path))
    ps = "己卯 乙亥 辛巳 戊戌".split()
    assert "sangsin.json 없음" in S.sangsin_report(ps)["안내"]
    assert S.sangsin_unse(ps, "甲", "세운") == []


def test_sangsin_all_pillars_run():
    """어떤 월·일·시 조합이나 3기둥에서도 멈추지 않는다."""
    for m in range(60):
        for d in range(60):
            ps = [S.ganzhi((m * 7) % 60), S.ganzhi(m), S.ganzhi(d), S.ganzhi((m + d * 13) % 60)]
            for p in (ps, ps[:3]):
                S.sangsin_report(p)
                S.sangsin_unse(p, S.GAN[(m + d) % 10], "세운")


def test_sangsin_bigyeon_control_is_not_rivalry():
    """비견이 재를 제복하는 것은 쟁합이 아니다 (论印绶-12)."""
    row, = S.sangsin_report("丙午 庚寅 丙午 癸巳".split())["고리"]
    assert row["고리"].endswith("제복") and "쟁합" not in row


def test_sangsin_review_cases():
    """별도 검토에서 나온 자리 — 겹친 상신, 일간과 같은 상신, 기신까지 건드리는 운, 합하는 짝, 자리 조건, 먼 구응."""
    run = lambda ps, g: S.sangsin_unse(ps.split(), g, "세운")
    assert all("남은 상신" not in x for x in run("己未 庚午 辛未 己亥", "甲"))            # 두 己가 함께 합거된다
    line, = run("丙午 庚寅 丙午 癸巳", "辛")                                         # 상신 丙이 일간과 같은 글자
    assert ": 쟁합 —" in line and line.endswith("[후보]")
    line, = [x for x in run("壬寅 丁未 乙亥 辛巳", "丁") if "시간 辛" in x]             # 운 丁이 기신 壬까지 합한다
    assert "상쇄된다" in line and "커진다" not in line and line.endswith("[후보]")
    rows = S.sangsin_report("丁巳 辛亥 辛巳 壬辰".split())
    assert "시간 壬(상관) → 년간 丁(편관): 합거(년간과 시간이 멀어 반합)" in json.dumps(rows, ensure_ascii=False)
    assert "록겁격-재-정관" not in _chain_ids("丙寅 庚子 癸酉 戊午".split())             # 관이 재와 인 사이에 없다
    assert "왕지 없음" in json.dumps(S.sangsin_report("乙卯 甲申 己亥 戊辰".split()), ensure_ascii=False)
    assert "시간 壬의 합거(멀어 약함)" in json.dumps(S.sangsin_report("丁卯 庚戌 丁卯 壬寅".split()), ensure_ascii=False)


def test_sangsin_broken_data(monkeypatch, tmp_path):
    (tmp_path / "sangsin.json").write_text("404: Not Found", encoding="utf-8")
    monkeypatch.setattr(S, "REF_DIR", str(tmp_path))
    assert "안내" in S.sangsin_report("己卯 乙亥 辛巳 戊戌".split())


# ── 유파별 조각과 대조 — references/40_yupa_jogak.md ─────────────────

EX = "己卯 乙亥 辛巳 戊戌"


def _hit(ps, unse=None):
    return {p["id"]: hits for p, hits in S.jogak_match(ps.split(), unse)}


def test_yupa_original_examples():
    """자평진전 7장의 예 — 甲生酉月, 逢卯则冲, 或支中有戌. 충 맞은 글자에 합이 걸려야 해충 조각이 선다."""
    assert "월지 酉—시지 卯" in " ".join(_hit("壬戌 己酉 甲子 丁卯")["자평-합충병존"])
    assert "자평-합충병존" not in _hit("壬午 己酉 甲子 丁卯")
    # 세 글자가 다 차야 국이라는 삼명통회와, 왕지를 낀 두 글자를 회국으로 읽는 자평진전이 함께 걸린다
    hit = _hit(EX)
    assert {"자평-반합", "삼명-반합"} <= set(hit) and "자평-반합" not in _hit(EX, "丁未")


def test_yupa_unse_only_reports_what_unse_does():
    """운을 주면 운이 낀 자리만 낸다 — 원국에 이미 선 반합·충은 되풀이하지 않는다."""
    rows = _hit(EX, "丁未")
    assert rows and all(any("운" in h for h in hs) for hs in rows.values())
    assert "신살-역마-운" in _hit(EX, "癸巳") and "신살-역마-운" not in _hit(EX) and "신살-역마-운" not in rows


def test_yupa_same_seat():
    """겹자리 — 두 조건이 같은 기둥에서 만나야 선다. 기준 이름(년지 기준)은 자리로 세지 않는다."""
    ctx = S._jg_ctx("庚申 戊寅 甲子 庚午".split())
    rok, chung, pa = {"운성": ["건록"]}, {"관계": "충"}, {"신살": "역마살", "기준": "년지"}
    assert S._jg_test(ctx, {"겹자리": [rok, chung]}) and S._jg_test(ctx, {"겹자리": [rok, pa]})
    assert not S._jg_test(ctx, {"겹자리": [rok, {"관계": "공망"}]})
    ctx = S._jg_ctx(EX.split())                                   # 역마는 일지, 편인은 년간·시간
    assert not S._jg_test(ctx, {"겹자리": [pa, {"십성": ["편인", "정인"], "자리": "투출"}]})


def test_yupa_gongmang_by_year():
    """삼명통회가 생년의 순으로 말한 공망은 년주 기준이라 일지도 걸린다. 기본(일주 기준)은 일지를 세지 않는다."""
    ctx = S._jg_ctx("甲子 丙寅 甲戌 乙亥".split())                 # 甲子순 — 戌亥 공망
    assert S._jg_shinsal(ctx, "공망", "년주") == ["일지 戌", "시지 亥"]
    assert all(not h.startswith("일지") for h in S._jg_shinsal(ctx, "공망"))


def test_yupa_marks_what_natal_already_has():
    """운이 이미 선 조건에 글자만 더하면 겹침으로 적고, 새 관계를 만들면 적지 않는다. 운이 채운 반합은 자리와 함께 나온다."""
    assert "월지 亥—운지 卯 반합" in _hit("庚申 丁亥 辛巳 丙申", "癸卯")["자평-반합"]
    assert "자평-반합" not in _hit(EX, "丁亥")                       # 亥卯는 원국에 이미 서 있다
    new = _hit("壬子 癸丑 庚子 庚辰", "丁亥")                         # 상관 癸는 원국에, 정관 丁은 운에
    assert S.JOGAK_DUP not in new["자평-상관견관-금수병투"]
    again = _hit("丁亥 癸丑 庚辰 癸未", "癸亥")
    assert again["자평-상관견관-금수병투"][-1] == S.JOGAK_DUP
    assert all(S.JOGAK_DUP not in hs for hs in _hit("丁亥 癸丑 庚辰 癸未").values())
    # 운에서 또 만나는 것을 따로 말한 조각(제복하는 운을 또 만나면)과 새로 온 다른 십성은 겹침이 아니다
    assert S.JOGAK_DUP not in _hit("丙申 丙申 甲子 庚午", "丙午")["삼명-제살-과"]
    assert S.JOGAK_DUP not in _hit("己亥 乙亥 癸亥 癸亥", "丁亥")["자평-허투"]
    # 원국에서 이미 찬 개수에 운이 하나 더한 것은 겹침이다. 개수를 운이 채우면 겹침이 아니다
    assert _hit("壬申 辛亥 辛卯 戊戌", "甲子")["적천수-辛-낙수"][-1] == S.JOGAK_DUP
    assert S.JOGAK_DUP not in _hit("壬戌 己酉 辛卯 戊戌", "壬子")["적천수-辛-낙수"]


def test_yupa_original_conditions():
    """원문이 붙인 한정 — 금수상관의 병투, 제살의 재·인, 여름 목의 도식, 재관이 지지에 없는 허투."""
    book = _hit("戊申 甲子 庚午 丁丑")                                # 41장의 승상 명조 — 藏癸露丁, 戊甲爲輔
    assert "자평-상관견관-금수" in book and "자평-상관견관-금수병투" not in book
    assert any("겨울 금수상관" in x for x in S.yupa_contrast("戊申 甲子 庚午 丁丑".split())["상관과 정관이 함께 투출할 때"]["견줌"])
    assert "자평-상관견관-금수" not in _hit("甲戌 丙子 辛巳 戊子")     # 癸는 辛의 식신 — 상관이 없으면 금수상관이 아니다
    assert "자평-상관견관-추금" in _hit("己卯 甲申 庚子 丁亥")         # 14장 秋金遇水 — 壬癸가 투출하지 않아야 한다
    assert "자평-상관견관-추금" not in _hit("癸卯 庚申 庚子 丁亥")
    both = _hit("丁亥 癸丑 庚辰 癸未")
    assert "자평-상관견관-금수병투" in both and not {"자평-상관견관-금수", "자평-상관견관"} & set(both)
    byid = {p["id"]: p for p in S.jogak_table()["조각"]}
    ctx = lambda s: S._jg_ctx(s.split())
    no = lambda i, s: any(S._jg_test(ctx(s), c) for c in byid[i]["없어야"])
    assert no("자평-제살", "丁卯 己酉 丁未 癸卯") is False and no("자평-제살", "甲子 己酉 丁未 癸卯")      # 정인 투출
    assert no("자평-도식", "壬午 丙午 甲子 壬申") and not no("자평-도식", "壬午 丙子 甲子 壬申")
    assert no("삼명-허투", "戊子 甲寅 甲午 己丑") and not no("삼명-허투", "戊子 甲寅 甲午 己亥")
    assert "삼명-허투" in _hit("甲申 丙子 庚子 丙子", "甲午")          # 왕운이 와도 원국 지지에 재관이 없는 것은 그대로다
    rok = "신살-건록-역마동향"                                       # 고상녹마 — 甲子년이 丙寅을 보면 동향이라도 길하지 않다
    assert rok not in _hit("甲子 丙寅 甲午 己巳") and rok in _hit("甲申 丙寅 甲午 己巳")


def test_yupa_full_shows_counter_and_grade():
    out = S.yupa_full("甲申 丙寅 甲午 己巳".split())
    rows = {r["조각"]: r for rs in out.values() for r in rs}
    assert "같은 책의 다른 말" in rows["신살-건록-역마동향"] and "교정" in rows["신살-건록-역마동향"]
    sun = {p["id"]: p["등급"] for p in S.jogak_table()["조각"] if p["유파"] == "선운"}
    assert sun["선운-먼합"] == "가설" and sun["선운-합거"] == "서술" and "선운-양인-무토" not in sun


def test_yupa_contrast_shape():
    out = S.yupa_contrast(EX.split())
    row = out["두 글자만 모인 삼합"]
    assert any(x.startswith("[반박]") for x in row["견줌"]) and len(row["유파"]) == 5
    general = {"자평-신살", "서락오-신살", "선운-신살", "신살-총론-경계"}
    ps = "甲子 丁卯 甲午 甲子"                                     # 역마도 공망도 없어 신살 일반론만 남는다
    assert general <= set(_hit(ps)) and "신살의 자리" not in S.yupa_contrast(ps.split())


def test_samyeong_ilju_gives_both_branches():
    """삼명통회 시단의 길·흉 갈래는 늘 함께, 가르는 조건과 함께 나온다."""
    out = S.samyeong_ilju(EX.split())
    assert set(out) == {"일주 辛巳", "시단 辛일 戊戌시"}
    assert len(out["시단 辛일 戊戌시"]) == 2 and all(r["가르는 것"] for r in out["시단 辛일 戊戌시"])
    assert set(S.samyeong_ilju(EX.split()[:3])) == {"일주 辛巳"}
    assert "원문" in S.samyeong_ilju("己卯 乙亥 辛巳 戊子".split())["일주 辛巳 × 戊子시"][0]
    for d in range(60):                                          # 60일주, 일간마다 열두 시가 빠짐없이 있다
        for h in range(12):                                      # 乙酉는 책의 시결에 빠져 있어 乙酉시와 만난 구절만 있다
            gz = S.ganzhi(d)
            hour = S.GAN[(S.GAN.index(gz[0]) % 5 * 2 + h) % 10] + S.ZHI[h]
            out = S.samyeong_ilju(["甲子", "丙寅", gz, hour])
            assert (f"일주 {gz}" in out or gz == "乙酉") and f"시단 {gz[0]}일 {hour}시" in out


def test_yupa_all_pillars_run():
    """어떤 명조·3기둥·운에서도 멈추지 않고, 운 조각은 운 자리만 가리킨다."""
    for m in range(0, 60, 3):
        for d in range(0, 60, 5):
            ps = [S.ganzhi((m * 7) % 60), S.ganzhi(m), S.ganzhi(d), S.ganzhi((m + d * 13) % 60)]
            for p in (ps, ps[:3]):
                S.yupa_contrast(p)
                S.yupa_full(p, S.ganzhi((m * d) % 60))


def test_yupa_without_or_broken_data(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "REF_DIR", str(tmp_path))
    ps = EX.split()
    assert "topics.json 없음" in S.yupa_contrast(ps)["안내"] and "안내" in S.yupa_full(ps) and "안내" in S.samyeong_ilju(ps)
    other = tmp_path / "part"
    (other / "jogak").mkdir(parents=True)
    for n in ("topics.json", "japyeong.json", "seorak.json", "sunwoon.json"):
        (other / "jogak" / n).write_text(F.read_ref(f"jogak/{n}"), encoding="utf-8")
    (other / "jogak" / "maengpa.json").write_text("404: Not Found", encoding="utf-8")
    monkeypatch.setattr(S, "REF_DIR", str(other))
    out = S.yupa_contrast("壬戌 己酉 甲子 丁卯".split())
    assert "maengpa.json" in out["안내"] and "samyeong.json" in out["안내"] and len(out) > 1


def test_broken_data_file_keeps_calculating(monkeypatch, tmp_path):
    """내려받다 깨진 자료(404 글 등)가 있어도 그 항목만 안내로 바뀌고 나머지 계산은 돈다."""
    for n in S.DATA_FILES:
        (tmp_path / n).parent.mkdir(exist_ok=True)
        (tmp_path / n).write_text("404: Not Found", encoding="utf-8")
    monkeypatch.setattr(S, "REF_DIR", str(tmp_path))
    d = S.analyze_pillars(EX.split())
    assert "johu_wonmun.json 없음" in d["조후"]["취용 순서"] and d["격 후보"]["후보"]


def test_data_files_cover_what_is_read(monkeypatch):
    """--data-files 목록이 계산기가 실제로 여는 자료와 같다 — 로더가 이 목록만 받는다. 01~10번은 필요한 것만 따로 받는다."""
    assert run_cli("--data-files").split() == list(S.DATA_FILES)
    assert all(os.path.exists(os.path.join(S.REF_DIR, n)) for n in S.DATA_FILES)
    seen, real = set(), open
    def spy(path, *a, **k):
        rel = os.path.relpath(str(path), S.REF_DIR)
        if not rel.startswith(".."): seen.add(rel.replace(os.sep, "/"))
        return real(path, *a, **k)
    monkeypatch.setattr(S, "_REF_JSON", {}); monkeypatch.setattr(S, "_JOGAK", {})
    monkeypatch.setattr(S, "open", spy, raising=False)
    S.analyze_pillars(EX.split(), "F")
    assert seen - set(S.GUNGBOK_FILE.values()) == set(S.DATA_FILES)


def test_yupa_cli():
    res = json.loads(run_cli("--pillars", EX, "--yupa", "--json"))
    rows = [r for rs in res["유파 조각"].values() for r in rs]
    assert {"근거", "걸린 자리", "결과", "층"} <= set(rows[0]) and "유파 대조" in res and "삼명통회 일주·시" in res
    assert "유파 조각" in json.loads(run_cli("--pillars", EX, "--relate", "丁未", "--yupa", "--json"))["운 대입"]
    with pytest.raises(SystemExit):
        run_cli("--pillars", EX, "--yupa", "--day", "오늘")


def test_jogak_condition_vocabulary():
    """40번 §5의 조건 어휘 — 辛日 亥月 명조 하나를 손으로 센 값."""
    t = lambda c, ps=EX, unse=None, gender=None: S._jg_test(S._jg_ctx(ps.split(), unse, gender), c)
    assert t({"월령상태": ["휴"]}) and not t({"월령상태": ["왕", "상"]})                 # 금이 수를 낳는 달
    assert t({"별": ["편재"], "월령": ["상"]}) and not t({"별": ["편재"], "월령": ["사"]})  # 乙은 水가 낳아 준다
    assert t({"별": ["편재"], "자리": "월", "운성": ["사"]}) == ["월지 亥(편재 乙의 사)"]
    assert t({"별": ["정재"], "숨음": True}) == ["월지 亥 속 甲"]
    assert not t({"별": ["정재"], "숨음": True, "자리": ["일"]})                           # 자리를 준 숨음은 그 지지만 본다
    assert t({"장간": ["丁"]}) == ["시지 戌 속 丁"] and not t({"장간": ["丁"], "밖": ["戌"]})
    assert len(t({"오행": ["土"]})) == 3 and len(t({"오행": ["土"], "층": "간"})) == 2
    assert not t({"오행": ["金"]})                                                       # 일간은 세지 않는다
    full = "己未 乙亥 辛卯 戊戌"
    assert t({"국": ["편재"]}, full) and t({"국": ["木"], "종류": "삼합"}, full)
    assert not t({"국": ["木"], "종류": "방합"}, full) and not t({"국": ["편재"]})
    assert t({"글자뿌리": ["乙"]}) and not t({"글자뿌리": ["乙", "丙"]})                   # 적은 글자가 모두 드러나 뿌리를 두어야 한다
    assert not t({"글자뿌리": ["丙"]}, "己亥 丙子 辛亥 戊子")
    assert t({"성별": "F"}, gender="F") and not t({"성별": "F"}, gender="M") and not t({"성별": "F"})


def test_jogak_relation_with_letters_and_seat():               # errata #60 — 관계 조건이 글자 조건으로 읽혔다
    ctx = lambda s: S._jg_ctx(s.split())
    c = {"관계": "충", "글자": ["巳", "亥"], "자리": ["월", "일"]}
    assert S._jg_test(ctx(EX), c) == ["월지 亥—일지 巳"]
    assert not S._jg_test(ctx("己巳 乙亥 辛卯 戊戌"), c)           # 충은 있으나 년월이다
    assert not S._jg_test(ctx("己卯 乙亥 辛亥 戊戌"), c)           # 글자는 있으나 충이 없다


def test_jogak_guk_already_full():
    """원국에서 이미 찬 삼합에 운이 같은 글자를 더해도 새 국으로 적지 않는다. 운이 채운 국은 자리와 함께 적는다."""
    t = lambda ps, unse: S._jg_test(S._jg_ctx(ps.split(), unse), {"국": ["水"], "종류": "삼합"})
    assert t("壬申 辛亥 甲子 戊辰", "甲子") == ["년지 申—일지 子—시지 辰 水국"]
    assert t("壬申 辛亥 甲午 戊辰", "甲子") == ["년지 申—시지 辰—운지 子 水국"]


def test_wolli_reaches_root():
    """모든 원리가 근본까지 이어지고, 조각이 가리키는 원리는 모두 있다. 추론은 표시된다."""
    table = S.wolli_table()
    assert all(S.wolli_path(n).endswith("음양") for n in table)
    assert S.wolli_path("왕상휴수사") == "왕상휴수사 ← 사시 ← 오행 ← 음양"
    assert "기후와 생극(추론)" in S.wolli_path("기후와 생극")
    assert {w for p in S.jogak_table()["조각"] for w in p.get("원리", [])} <= set(table)


def test_johu_reason_and_clauses():
    why = S.johu_reason("辛", "亥", ["壬", "丙"])
    assert any("한난" in x for x in why["丙(정관)"]) and any("씻는다" in x for x in why["壬(상관)"])
    assert "풀리지 않는다" in S.johu_reason("辛", "亥", ["乙"])["乙(편재)"][0]
    rows = S.johu_clauses("甲子 丙子 丁巳 己酉".split())
    assert rows and all("「" in r for r in rows)
    assert not any("己多合甲" in r for r in rows)                   # 己 하나는 「己多」가 아니다
    assert not S.johu_clauses(EX.split())                          # 「己多有戊」도 마찬가지다
    assert any("己多有戊" in r for r in S.johu_clauses("己丑 乙亥 辛未 戊戌".split()))      # 丑·未에 든 己까지 센다
    assert not any("一派壬水" in r for r in S.johu_clauses("壬子 甲辰 乙卯 壬午".split()))     # 물 셋
    assert any("一派壬水" in r for r in S.johu_clauses("壬子 甲辰 乙亥 壬子".split()) + S.johu_clauses("壬子 甲辰 乙亥 丙子".split()))
    far = S.johu_clauses("甲子 乙亥 甲寅 丙寅".split())              # 「甲多制戊，庚金无根」 — 庚이 드러나 있어야 한다
    assert not any("庚金无根" in r for r in far)
    assert any("庚金无根" in r for r in S.johu_clauses("庚子 丁亥 甲寅 甲子".split()))


def test_mulsang_split_and_groups():
    assert any(x.startswith("乙·戊") for x in S.mulsang_split(EX.split()))
    kin = S.jogak_group("육친", EX.split())
    assert "안내" in kin and "배우자와 인연" in kin
    m, f = S.jogak_group("육친", EX.split(), None, "M"), S.jogak_group("육친", EX.split(), None, "F")
    assert "안내" not in m and m != f
    assert "여명" not in " ".join(m) and set(S.jogak_group("사람", EX.split())) <= {"성정과 용모", "질병", "부귀빈천과 수요", "수요"}
    wife = lambda sex: "아내를 두기 어렵다" in str(S.jogak_group("육친", "己卯 乙亥 庚申 庚辰".split(), None, sex))
    assert wife("M") and not wife("F")                             # 처를 말하는 조각은 여명에 내지 않는다
    natal = {p["id"] for p, _ in S.jogak_match(EX.split())}          # 운에서는 새로 선 것만
    assert not natal & {p["id"] for p, _ in S.jogak_new(EX.split(), "丁未")}


def test_yupa_contrast_is_between_books():
    """대조는 서로 다른 책을 맞대고, 가리키는 조각이 모두 있다."""
    data = S.jogak_table()
    book = {p["id"]: p["유파"].split("(")[0] for p in data["조각"]}
    assert all(len({book[i] for i in c["조각"]}) > 1 for c in data["대조"])


def test_jogak_iron_original_conditions():
    """이론 조각의 전제 — 四柱에 없으면 서지 않고, 조각마다 원문이 있다."""
    rows = [p for p in S.jogak_table()["조각"] if p["유파"] in ("삼명통회(이론)", "연해자평(이론)")]
    assert len(rows) == 1446 and all(any(b.get("글") for b in p["근거"]) for p in rows)
    assert all(p["조건"] or p.get("참고") for p in rows)
    assert "부모" in {p["주제"] for p in rows}
