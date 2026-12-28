#!/usr/bin/env python3
"""
saju_calc.py — 사주팔자 결정론적 계산 스크립트 (saju-expert skill)

사주 산출의 모든 결정론적 계산을 담당한다. SKILL.md의 지시에 따라
생년월일시 분석 요청 시 반드시 이 스크립트를 실행하고, 산문 규칙으로
암산하지 않는다.

기능:
  1. 사주팔자 산출 (절기 기반 월주, JDN 기반 일주, 경도·균시차 보정 옵션)
  2. 시간대 이력 자동 적용 (IANA Asia/Seoul — 1908~1911·1954~1961 UTC+8:30, 서머타임 연도)
  3. 음력 입력 (--lunar, --leap — 한국천문연구원 기준 korean-lunar-calendar)
  4. 십신·장간·오행 분포·통근 분석 (등급: 록왕/생지/여기/묘고), 격 1차 후보
  5. 천간합·충, 지지 2자 관계, 3자 조합(삼합·방합·삼형)
  6. 대운 (방향: 연간 음양 × 성별 [양남음녀 순행], 대운수: 절기까지 일수/3, 시작일)
  7. 세운·월운 간지 산출 (절입 시각 포함), 십성 인종, 인연 층위
  8. 사주 직접 입력 모드 (--pillars): 계산 없이 분석만

사용 예:
  python3 saju_calc.py --birth "1999-11-25 20:00" --gender M
  python3 saju_calc.py --birth "1999-11-25 20:00" --gender M --place 부산 --eot
  python3 saju_calc.py --birth "1999-10-18 20:00" --lunar --gender M
  python3 saju_calc.py --pillars "己卯 乙亥 辛巳 戊戌" --combo "대운:辛未,세운:丁未"
  python3 saju_calc.py --birth "1999-11-25 20:00" --gender M --day 오늘:+13 --brief --json   # 오늘부터 2주 일진 표
  python3 saju_calc.py --year-fortune 2026          # 세운+월운 간지표
  python3 saju_calc.py --birth "..." --gender F --brief --json

정확도 근거 (references/00_errata.md 참조):
  - 일주: 1900-01-01=甲戌 기준, 2000-01-01=戊午로 교차검증됨.
  - 대운 방향: 연간(年干) 기준 양남음녀 순행 (errata #1).
  - 절기: ephem 태양 겉보기 황경(of-date)이 315°+30°k(12절)를 지나는 시각을 이분탐색 (errata #14).
  - 절입 비교·대운수는 출생 순간(UTC)으로 계산한다. 경도 보정은 시주·일주(자시)에만 쓴다 (errata #18).
  - 시각 보정: 기본은 경도 보정만 하는 지방평균시(LMT, 서울 −32분). --eot를 주면 균시차까지 더한 진태양시(LAT).
"""

import argparse, json, os, re, sys, math
from datetime import datetime, timedelta, timezone, date
from functools import lru_cache

try:
    import ephem
except ImportError:
    ephem = None
try:
    from zoneinfo import ZoneInfo
except ImportError:          # Python < 3.9
    ZoneInfo = None

# ═══════════════════════ 0. 데이터 표 ═══════════════════════
# 표는 전부 여기 모은다. web/unui-sigantable.html의 표는 scripts/build_web_tables.py가
# 이 구획에서 생성한다 — JS 쪽 표를 손으로 고치지 말 것.

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
OHENG = dict(zip(GAN, ["木","木","火","火","土","土","金","金","水","水"]))
OHENG_Z = dict(zip(ZHI, ["水","土","木","木","土","火","火","土","金","金","土","水"]))
YIN = {g: (i % 2 == 1) for i, g in enumerate(GAN)}  # 乙丁己辛癸 = 음간
SHENG = {"木":"火","火":"土","土":"金","金":"水","水":"木"}
KE    = {"木":"土","土":"水","水":"火","火":"金","金":"木"}

# 장간 — 학파별 표 (정본 설명: references/26_manual_calc.md §2-2)
# 문자열 순서: 여기→중기→본기 (본기 = 마지막 글자). 사고지(辰戌丑未)의 여기·중기 순서는 월률분야를 따른다.
# ⚠️ 학파를 섞지 말 것 — 투출·통근 판정이 갈린다 (errata #8, #19)
JANGGAN_SCHOOLS = {
    # 지장간가(地支藏干歌) — 자평진전·연해자평의 투출 판정 기준. 子·卯·酉는 한 글자, 午·亥는 두 글자
    "jangan_ga": {"子":"癸","丑":"癸辛己","寅":"戊丙甲","卯":"乙","辰":"乙癸戊","巳":"戊庚丙",
                  "午":"己丁","未":"丁乙己","申":"戊壬庚","酉":"辛","戌":"辛丁戊","亥":"甲壬"},
    # 월률분야(月律分野) — 사령 일수표. 왕지와 亥의 여기까지 넣는다
    "wolryul":   {"子":"壬癸","丑":"癸辛己","寅":"戊丙甲","卯":"甲乙","辰":"乙癸戊","巳":"戊庚丙",
                  "午":"丙己丁","未":"丁乙己","申":"戊壬庚","酉":"庚辛","戌":"辛丁戊","亥":"戊甲壬"},
}
JANGGAN_LABEL = {"jangan_ga": "지장간가(地支藏干歌) — 기본", "wolryul": "월률분야(月律分野)"}
JANGGAN_DEFAULT = "jangan_ga"
JANGGAN = dict(JANGGAN_SCHOOLS[JANGGAN_DEFAULT])      # 현재 학파 표 (set_janggan_school로 교체)
BONGI = {z: JANGGAN[z][-1] for z in ZHI}              # 본기는 두 학파가 같다

# 십이운성 기반 통근 등급용: 각 천간 오행의 록/왕/생지 (양포태 — 음간도 같은 오행 양간으로 본다)
# 土는 화토동법(戊=丙): 巳·午가 건록·제왕(ROK·자평진전 「建禄」과 같다), 寅이 장생. 辰戌丑未는 본기 土라 록왕으로 친다
ROOT_GRADE = {  # 오행 → {지지: 등급}
    "木": {"寅":"록왕","卯":"록왕","亥":"생지","辰":"여기","未":"묘고"},
    "火": {"巳":"록왕","午":"록왕","寅":"생지","未":"여기","戌":"묘고"},
    "土": {"辰":"록왕","戌":"록왕","丑":"록왕","未":"록왕","巳":"록왕","午":"록왕","寅":"생지"},
    "金": {"申":"록왕","酉":"록왕","巳":"생지","戌":"여기","丑":"묘고"},
    "水": {"亥":"록왕","子":"록왕","申":"생지","丑":"여기","辰":"묘고"},
}
# 월지 순서 (입춘 기준 절기월): 寅=0
MONTH_ZHI = "寅卯辰巳午未申酉戌亥子丑"
# 절(節) 경계: 입춘(315°)부터 30° 간격. index k → 月支 MONTH_ZHI[k]
JIE_NAMES = ["입춘","경칩","청명","입하","망종","소서","입추","백로","한로","입동","대설","소한"]

DAY_ANCHOR = datetime(1900, 1, 1)   # 甲戌일 = 60갑자 index 10 (2000-01-01=戊午 교차검증)
DAY_ANCHOR_IDX = 10

# 격 판정용 — 건록지·양인 (자평진전 「論建祿月劫」「論陽刃」)
ROK    = dict(zip(GAN, "寅卯巳午巳午申酉亥子"))
YANGIN = {"甲":"卯","丙":"午","戊":"午","庚":"酉","壬":"子"}
GYEOK_FILE = {"정관":"11_jeonggwan.md","편관":"12_chilsal.md","정인":"13_jeongin.md","편인":"14_pyeonin.md",
              "정재":"15_jeongjae.md","편재":"16_pyeonjae.md","식신":"17_sikshin.md","상관":"18_sanggwan.md"}
GYEOK_NAME = {"정관":"정관격","편관":"칠살격","정인":"정인격","편인":"편인격",
              "정재":"정재격","편재":"편재격","식신":"식신격","상관":"상관격"}
GYEOK_GROUP = {"정관":"관살","편관":"관살","정인":"인수","편인":"인수",
               "정재":"재","편재":"재","식신":"식상","상관":"식상"}

# 천간 관계 (references/22 §1)
CHEONGAN_HAP = {frozenset(p): oh for p, oh in [("甲己","土"),("乙庚","金"),("丙辛","水"),("丁壬","木"),("戊癸","火")]}
CHEONGAN_CHUNG = {frozenset(p) for p in ["甲庚","乙辛","丙壬","丁癸"]}   # 戊己는 충이 없다

# 지지 관계 (references/22 §2~6)
YUKHAP = {frozenset(p) for p in ["子丑","寅亥","卯戌","辰酉","巳申","午未"]}
CHUNG  = {frozenset(p) for p in ["子午","丑未","寅申","卯酉","辰戌","巳亥"]}
PA     = {frozenset(p) for p in ["子酉","丑辰","寅亥","卯午","巳申","未戌"]}
HAE    = {frozenset(p) for p in ["子未","丑午","寅巳","卯辰","申亥","酉戌"]}
WONJIN = {frozenset(p) for p in ["子未","丑午","寅酉","卯申","辰亥","巳戌"]}
GWIMUN = {frozenset(p) for p in ["子酉","丑午","寅未","卯申","辰亥","巳戌"]}
HYEONG_PAIRS = {frozenset(p) for p in ["寅巳","巳申","寅申",   # 寅巳申 = 무은지형
                                       "丑戌","戌未","丑未",   # 丑戌未 = 지세지형
                                       "子卯"]}                 # 子卯   = 무례지형 (누락 주의)
JAHYEONG = set("辰午酉亥")
SAMHAP = {"申子辰":"水","亥卯未":"木","寅午戌":"火","巳酉丑":"金"}
SAMHAP_OF = {z: k for k in SAMHAP for z in k}
BANGHAP = ["寅卯辰","巳午未","申酉戌","亥子丑"]
BANGHAP_OH = dict(zip(BANGHAP, ["木","火","金","水"]))
SAMHYEONG = {"寅巳申":"무은지형(無恩之刑)", "丑戌未":"지세지형(持勢之刑)"}
KU_OHENG = {"辰": "水", "戌": "火", "丑": "金", "未": "木"}   # 사고지가 묘고(庫)로 거두는 오행 (35_japgi.md §1)

# 12신살 순서 (지지 순환 방향). 겁살 = 기준국 묘지 다음 지지 (references/29)
SINSAL12 = ["겁살","재살","천살","지살","년살","월살","망신살","장성살","반안살","역마살","육해살","화개살"]
_MYO = {"申子辰":"辰","亥卯未":"未","寅午戌":"戌","巳酉丑":"丑"}

# 십이운성 (references/30 §2-2)
UNSEONG12 = ["장생","목욕","관대","건록","제왕","쇠","병","사","묘","절","태","양"]
_JANGSAENG = {"甲":"亥","乙":"午","丙":"寅","丁":"酉","戊":"寅",
              "己":"酉","庚":"巳","辛":"子","壬":"申","癸":"卯"}

# 개별 신살 조견표 (일간 기준, references/30)
MUNCHANG   = dict(zip(GAN, "巳午申酉申酉亥子寅卯"))
HAKDANG    = dict(_JANGSAENG)          # 학당귀인 = 일간의 장생지
GEUMYEO    = dict(zip(GAN, "辰巳未申未申戌亥丑寅"))
HONGYEOM   = dict(zip(GAN, "午午寅未辰辰戌酉子申"))
CHEONEUL   = {"甲":"丑未","戊":"丑未","庚":"丑未","乙":"子申","己":"子申",
              "丙":"亥酉","丁":"亥酉","壬":"巳卯","癸":"巳卯","辛":"午寅"}
BAEKHO     = {"甲辰","乙未","丙戌","丁丑","戊辰","壬戌","癸丑"}
GWAEGANG   = {"庚辰","庚戌","壬辰","壬戌"}
GWAEGANG_X = {"戊辰","戊戌"}          # 포함 견해
SAMJAE     = {"申子辰":"寅卯辰","亥卯未":"巳午未","寅午戌":"申酉戌","巳酉丑":"亥子丑"}
GOSIN_GWASUK = {"亥子丑":("寅","戌"),"寅卯辰":("巳","丑"),"巳午未":("申","辰"),"申酉戌":("亥","未")}

# 십성 인종 (references/32)
SIPSEONG_ORDER = ["비견","겁재","식신","상관","편재","정재","편관","정관","편인","정인"]
SIPSEONG_GROUP = {"비견":"비겁","겁재":"비겁","식신":"식상","상관":"식상",
                  "편재":"재성","정재":"재성","편관":"관성","정관":"관성",
                  "편인":"인성","정인":"인성"}
GROUP_ORDER = ["비겁","식상","재성","관성","인성"]
# 12운성 3상태 — 수치 등급이 아니라 '작동 방식'의 분류 (32_injong.md §3)
UNSEONG_STATE = {
    "장생":"활","관대":"활","건록":"활","제왕":"활",   # 그대로 작동
    "목욕":"전","쇠":"전","병":"전","사":"전",         # 작동하되 성격이 바뀜
    "묘":"장","절":"장","태":"장","양":"장",           # 형체 없음·잠복
}
# 음포태에서 같은 오행 음양 한 쌍이 반드시 함께 떨어지는 슬롯 쌍 (32_injong.md §3-2)
SLOT_PAIR = {
    frozenset(("건록","제왕")): "최고조",
    frozenset(("장생","사")):   "갈림",
    frozenset(("목욕","병")):   "전환",
    frozenset(("태","절")):     "최저",
    frozenset(("관대","쇠")):   "관리",
    frozenset(("묘","양")):     "창고",
}
# 사고지(四庫) — 삼합의 묘고. 개폐 상태를 갖는 유일한 지지군 (32_injong.md §4)
GOJI_KEY   = {"辰":("申","子"), "戌":("寅","午"), "丑":("巳","酉"), "未":("亥","卯")}
GOJI_CHUNG = {"辰":"戌", "戌":"辰", "丑":"未", "未":"丑"}

# 출생지 경도(동경, 시청·도청 소재지 기준)와 시간대. --place로 고른다
PLACES = {
    "서울": (126.978, "Asia/Seoul"), "인천": (126.705, "Asia/Seoul"), "수원": (127.029, "Asia/Seoul"),
    "성남": (127.127, "Asia/Seoul"), "고양": (126.832, "Asia/Seoul"), "의정부": (127.034, "Asia/Seoul"),
    "춘천": (127.730, "Asia/Seoul"), "원주": (127.920, "Asia/Seoul"), "강릉": (128.876, "Asia/Seoul"),
    "속초": (128.592, "Asia/Seoul"), "청주": (127.489, "Asia/Seoul"), "충주": (127.926, "Asia/Seoul"),
    "대전": (127.385, "Asia/Seoul"), "세종": (127.289, "Asia/Seoul"), "천안": (127.114, "Asia/Seoul"),
    "공주": (127.119, "Asia/Seoul"), "전주": (127.148, "Asia/Seoul"), "군산": (126.737, "Asia/Seoul"),
    "익산": (126.958, "Asia/Seoul"), "광주": (126.851, "Asia/Seoul"), "목포": (126.392, "Asia/Seoul"),
    "여수": (127.662, "Asia/Seoul"), "순천": (127.487, "Asia/Seoul"), "대구": (128.601, "Asia/Seoul"),
    "안동": (128.729, "Asia/Seoul"), "포항": (129.343, "Asia/Seoul"), "경주": (129.225, "Asia/Seoul"),
    "구미": (128.344, "Asia/Seoul"), "부산": (129.075, "Asia/Seoul"), "울산": (129.311, "Asia/Seoul"),
    "창원": (128.681, "Asia/Seoul"), "진주": (128.108, "Asia/Seoul"), "김해": (128.889, "Asia/Seoul"),
    "거제": (128.621, "Asia/Seoul"), "통영": (128.433, "Asia/Seoul"), "제주": (126.531, "Asia/Seoul"),
    "서귀포": (126.560, "Asia/Seoul"), "평양": (125.754, "Asia/Pyongyang"), "개성": (126.555, "Asia/Pyongyang"),
    "함흥": (127.536, "Asia/Pyongyang"), "청진": (129.776, "Asia/Pyongyang"), "신의주": (124.398, "Asia/Pyongyang"),
}
DEFAULT_PLACE = "서울"
# 38선 이남·이북이 바뀐 출생지 — zoneinfo는 지금의 나라로 나뉘어 1948~50년 남한 서머타임 적용이 거꾸로 나온다
PLACE_ZONE_BEFORE = {"개성": (datetime(1950, 6, 25), "Asia/Seoul"),        # 38선 분할(1945-08-15)부터 이때까지 이남(미군정·대한민국)
                     "속초": (datetime(1950, 10, 1), "Asia/Pyongyang")}    # 38선 분할부터 이때까지 이북
DIVISION = datetime(1945, 8, 15)                                           # 그 전(지방시·조선총독부 표준시)은 바꾸지 않는다
WAR_SPAN = (datetime(1950, 6, 25), datetime(1953, 7, 27))                  # 관할이 오간 기간 — 두 시간대가 갈리면 경고


def place_zone(place, wall):
    """출생지의 그 시각 시간대. 개성·속초는 1950년 관할 변경 전후로 다르다."""
    cut = PLACE_ZONE_BEFORE.get(place)
    return cut[1] if cut and DIVISION <= wall < cut[0] else PLACES[place][1]
YEAR_MIN, YEAR_MAX = 1583, 2100      # 그레고리력 이후 — ephem(율리우스력 입력)과 일주 계산의 달력이 같아지는 구간


def set_janggan_school(name):
    """장간 학파 교체. JANGGAN 사전을 제자리에서 바꿔 모든 함수가 같은 표를 보게 한다."""
    JANGGAN.clear()
    JANGGAN.update(JANGGAN_SCHOOLS[name])


def current_janggan_school():
    return next(k for k, v in JANGGAN_SCHOOLS.items() if v == JANGGAN)


def ganzhi(idx):
    return GAN[idx % 10] + ZHI[idx % 12]

def sipsin(day_gan, other_gan):
    d, o = OHENG[day_gan], OHENG[other_gan]
    same = YIN[day_gan] == YIN[other_gan]
    if d == o:        return "비견" if same else "겁재"
    if SHENG[d] == o: return "식신" if same else "상관"
    if KE[d] == o:    return "편재" if same else "정재"
    if KE[o] == d:    return "편관" if same else "정관"
    if SHENG[o] == d: return "편인" if same else "정인"

def _round_half_up(x):
    # 파이썬 round()는 banker's rounding이라 4.5→4가 된다. 전통 반올림은 0.5 올림 (errata #7)
    return math.floor(x + 0.5)

# ═══════════════════════ 1. 천문 (절기·균시차) ═══════════════════════

def sun_lon(dt_utc):
    """태양의 겉보기(apparent) 지심 황경 — 그 시점(of-date) 좌표계 기준.

    ⚠️ errata #14: 과거에는 ephem.Ecliptic(s)를 그대로 썼는데, 이는 J2000 황경을 돌려준다.
    세차(약 50.3"/년) 때문에 2000년에서 멀어질수록 오차가 커져 절입 시각이
    2026년 약 +9시간, 2045년 약 +14시간, 1950년 약 -14시간까지 어긋났다.
    절기는 '겉보기 황경'(세차·장동·광행차 포함)으로 정의되므로 아래가 정본이다.
    검증: ephem.next_solstice와 1초, ephem.next_equinox와 7초 이내(1950~2045). 절입 시각은 천문연 발표값과 ±1분."""
    d = ephem.Date(dt_utc)
    s = ephem.Sun(d)
    eq = ephem.Equatorial(s.g_ra, s.g_dec, epoch=d)      # 겉보기 적도좌표(of-date)
    return math.degrees(ephem.Ecliptic(eq, epoch=d).lon) % 360

def find_term_crossing(target_deg, approx_utc, span_days=20):
    """target_deg 황경 통과 시각을 이분탐색 (UTC). approx 주변 ±span_days."""
    lo = approx_utc - timedelta(days=span_days)
    hi = approx_utc + timedelta(days=span_days)
    def diff(dt):
        return (sun_lon(dt) - target_deg + 180) % 360 - 180
    # lo에서 음수, hi에서 양수가 되도록 보정
    if diff(lo) > 0: lo -= timedelta(days=20)
    if diff(hi) < 0: hi += timedelta(days=20)
    for _ in range(60):
        mid = lo + (hi - lo) / 2
        if diff(mid) < 0: lo = mid
        else: hi = mid
    return lo

# IERS 관측 ΔT(TT−UT1)는 2018년 이후 69초 안팎에서 거의 평탄하다. ephem은 포물선 외삽으로
# 2026년 74초, 2045년 99초를 쓰므로 그만큼 절입이 이르게 나온다. 2019년부터는 이 값으로 바로잡는다.
DELTA_T_RECENT = 69.2

def _delta_t_fix(utc):
    """ephem ΔT 외삽 보정(초). 2018년 이전은 ephem 표가 관측값과 맞으므로 0."""
    if utc.year < 2019:
        return 0.0
    return max(0.0, ephem.delta_t(ephem.Date(utc)) - DELTA_T_RECENT)

@lru_cache(maxsize=None)
def jie_datetime_utc(year, k):
    """year년의 k번째 절(節) 절입 시각 UTC. k=0 입춘(2월)…k=11 소한(이듬해 1월).
    정확도: 한국천문연구원 2024~2027 발표값(분 단위)과 ±1분 이내 (tests/fixtures/jie_golden.json)."""
    target = (315 + 30 * k) % 360
    approx_month = [2,3,4,5,6,7,8,9,10,11,12,1][k]
    approx_year = year if k < 11 else year + 1
    approx = datetime(approx_year, approx_month, 6)
    t = find_term_crossing(target, approx)
    return t + timedelta(seconds=_delta_t_fix(t))

def equation_of_time(dt_utc):
    """균시차(분) = 진태양시 − 평균태양시. 그리니치에서 태양의 시각(時角)으로 구한다.
    값은 연중 약 −14.2분(2월 중순) ~ +16.4분(11월 초)."""
    obs = ephem.Observer()
    obs.lon, obs.lat, obs.elevation, obs.pressure = "0", "0", 0, 0
    obs.date = ephem.Date(dt_utc)
    sun = ephem.Sun(obs)
    ha = (float(obs.sidereal_time()) - float(sun.ra)) % (2 * math.pi)
    lat_h = (ha / (2 * math.pi) * 24 + 12) % 24
    ut_h = dt_utc.hour + dt_utc.minute / 60 + dt_utc.second / 3600
    return ((lat_h - ut_h + 12) % 24 - 12) * 60

# ═══════════════════════ 2. 시간 처리 (시간대 이력·경도·음력) ═══════════════════════

def lunar_to_solar(y, m, d, leap=False):
    """음력 → 양력 (한국천문연구원 기준표, 음력 1000-01-01 ~ 2050-11-18)."""
    try:
        from korean_lunar_calendar import KoreanLunarCalendar
    except ImportError:
        sys.exit("음력 변환 라이브러리 미설치: pip install korean-lunar-calendar")
    c = KoreanLunarCalendar()
    if not c.setLunarDate(y, m, d, leap):
        why = ("변환표 범위(음력 1000-01-01 ~ 2050-11-18) 밖이다 — 양력으로 바꿔 --lunar 없이 줄 것"
               if (y, m, d) < (1000, 1, 1) or (y, m, d) > (2050, 11, 18) else "존재하지 않는 날짜다")
        raise ValueError(f"음력 {y}-{m:02d}-{d:02d}{' 윤달' if leap else ''}은 {why}")
    return date.fromisoformat(c.SolarIsoFormat())

def jie_display(dt):
    """절입 시각 표시용 — 분 단위 반올림(한국천문연구원 발표 관례). 비교에는 쓰지 않는다."""
    return dt + timedelta(seconds=30)

KOREA_ZONES = ("Asia/Seoul", "Asia/Pyongyang")
KOREA_DST_TZ = (9.5, 10)     # 한국 서머타임 오프셋(1948~51·1987~88 UTC+10, 1955~60 UTC+9:30) — 한국 표준시로 쓰인 적은 없지만 다른 나라의 표준시다
KOREA_LON = (124.0, 132.0)   # 한반도·부속 섬 경도 — 이 밖의 --longitude면 --tz 10·9.5를 그 지역 표준시로 본다

def korean_dst_tz(wall, zone, tz, longitude=None):
    """--tz 10·9.5를 한국 서머타임으로 읽을 것인가 — 한국 시간대이고, 경도가 한국이거나 없고,
    그 벽시계 시각에 시간대 이력이 같은 오프셋의 서머타임일 때만(전환 빈 시각·겹친 시각은 어느 쪽이든). 아니면 고정 표준시다."""
    if zone not in KOREA_ZONES or tz not in KOREA_DST_TZ or ZoneInfo is None:
        return False
    if longitude is not None and not KOREA_LON[0] <= longitude <= KOREA_LON[1]:
        return False
    zi = ZoneInfo(zone)
    for f in (0, 1):
        aa = wall.replace(tzinfo=zi, fold=f)
        if aa.dst() and aa.utcoffset() == timedelta(hours=tz):
            return True
    return False

def utc_to_wall(utc, zone="Asia/Seoul", tz=None):
    """UTC(naive) → 그 지역 벽시계(naive). tz를 주면 고정 오프셋."""
    if tz is not None:
        return utc + timedelta(hours=tz)
    return utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone)).replace(tzinfo=None)

def resolve_time(wall, zone="Asia/Seoul", tz=None, longitude=126.978, solar="lmt", fold=0):
    """출생 벽시계 → 출생 순간(UTC)과 시주용 보정 시각.

    wall     : 그 시각 그 지역 시계가 가리킨 시각 (서머타임 기간이면 서머타임 시각 그대로)
    zone     : IANA 시간대. 표준시 변경·서머타임 이력을 자동으로 적용한다
    tz       : 고정 UTC 오프셋(시간). 주면 zone 이력을 쓰지 않는다
    solar    : 'lmt' 경도 보정(지방평균시) / 'lat' 경도+균시차(진태양시) / 'none' 보정 없음(표준시)
    fold     : 같은 벽시계 시각이 두 번 있거나 없을 때 0이면 전환 전 오프셋(기본), 1이면 전환 뒤 오프셋

    ⚠️ 절입 비교·대운수는 반환값의 utc로, 시주·자시 판정은 local로 한다 (errata #18).
    보정량은 분 단위로 반올림한다 — JS 엔진과 같은 규칙."""
    if tz is not None:
        dst = timedelta(hours=1) if korean_dst_tz(wall, zone, tz, longitude) else timedelta(0)
        off, tzname, ambiguous = timedelta(hours=tz), f"UTC{tz:+g}(고정{', 서머타임' if dst else ''})", False
    else:
        if ZoneInfo is None:
            sys.exit("zoneinfo 미지원(Python 3.9 미만) — --tz로 오프셋을 직접 지정할 것")
        zi = ZoneInfo(zone)
        a0, a1 = wall.replace(tzinfo=zi, fold=0), wall.replace(tzinfo=zi, fold=1)
        aa = a1 if fold else a0
        off, dst, tzname = aa.utcoffset(), (aa.dst() or timedelta(0)), aa.tzname()
        ambiguous = a0.utcoffset() != a1.utcoffset()
    utc = wall - off
    civil_std = wall - dst
    std_min = (off - dst).total_seconds() / 60
    eot = 0.0
    if solar == "none":
        corr = 0
    else:
        if solar == "lat":
            eot = equation_of_time(utc)
        corr = _round_half_up(longitude * 4 + eot - std_min)
    return {"wall": wall, "utc": utc, "civil_std": civil_std,
            "local": civil_std + timedelta(minutes=corr), "corr_min": corr,
            "lon_corr_min": round(longitude * 4 - std_min, 2), "eot_min": round(eot, 2),
            "offset_min": off.total_seconds() / 60, "dst_min": dst.total_seconds() / 60,
            "tzname": tzname, "ambiguous": ambiguous, "solar": solar, "longitude": longitude}

def _fmt_offset(minutes):
    sec = round(minutes * 60)
    sign, sec = ("+" if sec >= 0 else "−"), abs(sec)
    h, rem = divmod(sec, 3600)
    m, ss = divmod(rem, 60)
    return f"UTC{sign}{h}:{m:02d}" + (f":{ss:02d}" if ss else "")

# ═══════════════════════ 3. 기둥 산출 ═══════════════════════

def month_pillar_info(utc):
    """출생 순간(UTC) → 절기 기준 월지·절기년(입춘 기준 연도)·전후 절입시각(UTC)."""
    terms = sorted((jie_datetime_utc(y, k), y, k)
                   for y in (utc.year - 1, utc.year, utc.year + 1) for k in range(12))
    prev = next_ = None
    for t in terms:
        if t[0] <= utc: prev = t
        else:
            next_ = t; break
    jie_year, k = prev[1], prev[2]
    return {
        "month_zhi": MONTH_ZHI[k], "jie_year": jie_year, "k": k,
        "prev_jie_utc": prev[0], "prev_jie_name": JIE_NAMES[k],
        "next_jie_utc": next_[0], "next_jie_name": JIE_NAMES[next_[2]],
    }

def year_pillar(jie_year):
    """입춘 기준 연도의 연주."""
    return GAN[(jie_year - 4) % 10] + ZHI[(jie_year - 4) % 12]

def month_gan(year_gan, month_zhi):
    """월두법: 甲己→丙寅 시작, 乙庚→戊寅, 丙辛→庚寅, 丁壬→壬寅, 戊癸→甲寅."""
    start = {"甲":"丙","己":"丙","乙":"戊","庚":"戊","丙":"庚","辛":"庚",
             "丁":"壬","壬":"壬","戊":"甲","癸":"甲"}[year_gan]
    offset = MONTH_ZHI.index(month_zhi)
    return GAN[(GAN.index(start) + offset) % 10]

def day_pillar(local_dt, zasi_rule="next"):
    """일주. zasi_rule: 'next'=23:01 이후 출생은 익일 일주(자시 정설, 기본) / 'same'=당일 유지(야자시설).
    정각 규칙과 일치: 23:00 정각은 亥시(이전 시지)이므로 일주를 넘기지 않는다 (errata #6)."""
    d = local_dt
    if zasi_rule == "next" and (d.hour * 60 + d.minute) > 23 * 60:
        d = d + timedelta(days=1)
    elif zasi_rule == "same" and d.hour == 0 and d.minute == 0:
        d = d - timedelta(days=1)          # 야자시설: 24:00(=00:00 정각)까지가 당일 — 정각은 이전 구간 (errata #6)
    days = (datetime(d.year, d.month, d.day) - DAY_ANCHOR).days
    return ganzhi((DAY_ANCHOR_IDX + days) % 60)

def hour_pillar(day_gan, local_dt, next_day_gan=None):
    """시주. 경계 원칙: 정각(xx:00)은 이전 시지 (errata #6). 子 = 23:01~01:00.
    next_day_gan: 야자시설에서 23:01~24:00(00:00 정각 포함) 출생이면 익일 일간 — 시두법은 익일 기준으로 건다 (errata #17)."""
    minutes = local_dt.hour * 60 + local_dt.minute
    adj = (minutes - 1) % 1440            # 정각을 이전 구간 끝으로
    zhi_idx = ((adj + 60) // 120) % 12    # 23:01부터 子(0)
    base = next_day_gan if (next_day_gan and (minutes > 23 * 60 or minutes == 0)) else day_gan
    start = {"甲":"甲","己":"甲","乙":"丙","庚":"丙","丙":"戊","辛":"戊",
             "丁":"庚","壬":"庚","戊":"壬","癸":"壬"}[base]
    return GAN[(GAN.index(start) + zhi_idx) % 10] + ZHI[zhi_idx], zhi_idx

def four_pillars(utc, local, zasi="next"):
    """출생 순간(UTC) + 보정 시각(local) → 4기둥과 절기 정보."""
    minfo = month_pillar_info(utc)
    yp = year_pillar(minfo["jie_year"])
    mp = month_gan(yp[0], minfo["month_zhi"]) + minfo["month_zhi"]
    dp = day_pillar(local, zasi)
    nxt = day_pillar(local + timedelta(days=1), "same")[0] if zasi == "same" else None
    hp, _ = hour_pillar(dp[0], local, nxt)
    return [yp, mp, dp, hp], minfo

# ═══════════════════════ 4. 관계 (천간·지지·3자 조합) ═══════════════════════

def cheongan_relations(a, b):
    """두 천간 사이의 합·충. (references/22 §1, 천간충 4종)"""
    if a == b: return []
    p, r = frozenset((a, b)), []
    if p in CHEONGAN_HAP: r.append(f"천간합({CHEONGAN_HAP[p]})")
    if p in CHEONGAN_CHUNG: r.append("천간충")
    return r

def zhi_relations(a, b):
    """두 지지 사이의 관계 전부. (references/22)"""
    r, pair = [], frozenset([a, b])
    if a == b:
        if a in JAHYEONG: r.append("자형")
        else: r.append("복음(같은 글자)")
        return r
    if pair in YUKHAP: r.append("육합")
    if pair in CHUNG:  r.append("충")
    if pair in HYEONG_PAIRS: r.append("형")
    if pair in PA:  r.append("파")
    if pair in HAE: r.append("지지육해")
    if pair in WONJIN: r.append("원진")
    if pair in GWIMUN: r.append("귀문")
    for guk in SAMHAP:
        if a in guk and b in guk:
            wang = guk[1]
            r.append("반합(왕지 포함)" if wang in (a, b) else "반합(왕지 미포함)")
            break
    for bh in BANGHAP:
        if a in bh and b in bh: r.append("방합 일부(2자)"); break
    if not r:
        d = (ZHI.index(a) - ZHI.index(b)) % 12
        if d in (2, 10): r.append("격각")
    return r

def stem_relations(items, only_with=None):
    """[(라벨, 천간)] → 천간합·충 쌍. 원국 안에서는 인접 여부(격위)도 붙인다.
    only_with: 라벨 집합을 주면 그 라벨이 한쪽에라도 낀 쌍만 남긴다 (운 개입분)."""
    out = {}
    pos = {"년간":0, "월간":1, "일간":2, "시간":3}
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            (la, a), (lb, b) = items[i], items[j]
            if only_with is not None and la not in only_with and lb not in only_with: continue
            r = cheongan_relations(a, b)
            if not r: continue
            if la in pos and lb in pos and abs(pos[la] - pos[lb]) > 1:
                r.append("격위(사이에 다른 천간 — 합력 약화, 22 §1-3)" if any("합" in x for x in r)
                         else "격위(사이에 다른 천간이 있다)")
            out[f"{la}{a}—{lb}{b}"] = r
    return out

ORIGIN_ZHI = ("년지", "월지", "일지", "시지")

def combo_relations(items, origin=ORIGIN_ZHI):
    """[(라벨, 간지 또는 지지)] → 3자 조합(삼합·방합·삼형) 완성 목록과, 원국만으로 2자가 있는 대기 목록.
    원국 글자만으로 세 자가 다 차지 않고 운 항목(라벨이 origin 밖)이 빈자리를 채울 때만 '운에서 완성'이다.
    원국이 이미 완성한 조합에 운이 같은 글자를 하나 더 얹는 것은 '원국 자체'로 둔다."""
    zs = [(lab, gz[-1]) for lab, gz in items]
    def members(chars):
        return {c: [lab for lab, z in zs if z == c] for c in chars}
    done, wait = [], []
    groups = ([(f"삼합 {g}({oh}국)", g) for g, oh in SAMHAP.items()] +
              [(f"방합 {g}({oh})", g) for g, oh in BANGHAP_OH.items()] +
              [(f"삼형 {g} {nm}", g) for g, nm in SAMHYEONG.items()])
    for name, chars in groups:
        m = members(chars)
        if all(m.values()):
            by_unse = not all(any(lab in origin for lab in m[c]) for c in chars)
            done.append({"조합": name, "구성": {c: "·".join(m[c]) for c in chars},
                         "성립": "운에서 완성" if by_unse else "원국 자체"})
        else:
            have = [c for c in chars if any(lab in origin for lab in m[c])]
            if len(have) == 2:
                miss = next(c for c in chars if c not in have)
                wait.append(f"{name}: 원국 {''.join(have)} — {miss}가 오면 완성")
    return {"완성": done or ["없음"], "대기(원국 2자)": wait or ["없음"]}

# ═══════════════════════ 5. 원국 분석 ═══════════════════════

def _guk_gyeok(day, oh, others):
    """회국(삼합)한 오행의 격 이름·참조. 그 오행의 천간이 한 가지만 투간했으면 그 십성(「藏庚透壬，会子会辰，则化为煞」),
    아니면 무리 이름(관살·재·인수·식상) — 원문 「化为印」, 徐注 「伤化为财」「劫化为食伤」처럼 국을 무리로 부른다 (논용신변화).
    정·편이 둘 다 투간해도 하나로 정할 수 없어 무리 이름이다"""
    t = {sipsin(day, g) for g in others if OHENG[g] == oh}
    if len(t) == 1:
        s = t.pop()
        return GYEOK_NAME[s], GYEOK_FILE[s]
    ss = [sipsin(day, g) for g in GAN if OHENG[g] == oh]
    return GYEOK_GROUP[ss[0]] + "격", " · ".join(sorted(GYEOK_FILE[x] for x in ss))

def gyeok_candidates(pillars):
    """월령 기준 격 1차 후보 (자평진전 순서). 성패·변격·종격 판정은 하지 않는다 — SKILL.md Step 4.
    순서: ① 辰戌丑未월 → 잡기(투출 장간 > 같은 오행 투간 > 회지(삼합) > 본기)
          ② 월지 = 일간 록지 → 건록  ③ 양간·월지 = 양인 → 양인  ④ 음간·월지 본기 겁재 → 월겁
          ⑤ 그 외 → 본기 격을 1순위로, 본기가 불투할 때의 중기·여기 투출과 월지가 낀 삼합 회국은 '변화 후보'로 병기 (errata #20·#30·#33)
    회국·회지의 십성은 _guk_gyeok — 정·편을 투간으로만 가리고, 아니면 무리(관살·재·인수·식상)로 부른다"""
    gans = [p[0] for p in pillars]                     # 시각 모름이면 3기둥 — 시간은 없다
    mz = pillars[1][1]
    day, others = gans[2], gans[:2] + gans[3:]
    jang = JANGGAN[mz]
    bongi = BONGI[mz]
    tou = [g for g in reversed(jang) if g in others]          # 본기→중기→여기 순
    desc = lambda g: f"{g}({sipsin(day, g)})"
    is_gyeok = lambda g: sipsin(day, g) in GYEOK_NAME           # 비겁은 격이 되지 않는다
    out = {"월령": f"{mz} — 장간 {'·'.join(desc(g) for g in jang)} (여기→중기→본기)",
           "투출": "·".join(desc(g) for g in tou) if tou else "없음"}
    cands = []
    def add(g, name, why, ref=None):
        s = sipsin(day, g)
        cands.append({"격": name or GYEOK_NAME[s], "근거": why, "참조": ref or GYEOK_FILE[s]})
    if mz in "辰戌丑未":
        useful = [g for g in tou if is_gyeok(g)]
        # 같은 오행 투간은 고(庫)의 오행만 — 「甲透未库」의 근거 범위. 본기 土·여기(지난 계절)는 넣지 않는다 (errata #30)
        ku = KU_OHENG[mz]
        same = [o for o in others if o not in useful and is_gyeok(o) and OHENG[o] == ku]
        for g in useful:
            add(g, f"잡기 {GYEOK_NAME[sipsin(day, g)]}", f"{mz} 중 {desc(g)} 투출", f"35_japgi.md · {GYEOK_FILE[sipsin(day, g)]}")
        for o in dict.fromkeys(same):
            j = next(j for j in jang if OHENG[j] == OHENG[o])
            why = f"{mz}는 {ku}庫 — 고의 오행 {desc(j)}와 같은 오행 {desc(o)} 투간. 「甲透未库」(24번 论财-07)처럼 투출로 본다"
            add(o, f"잡기 {GYEOK_NAME[sipsin(day, o)]}(같은 오행 투간)", why, f"35_japgi.md · {GYEOK_FILE[sipsin(day, o)]}")
        guk = SAMHAP_OF[mz]
        oh = SAMHAP[guk]                                        # 고의 오행 = 그 고가 낀 삼합의 오행
        hoeji = (all(z in [p[1] for p in pillars] for z in guk) and oh != OHENG[day]
                 and not any(OHENG[g] == oh for g in useful + same))       # 같은 오행이 이미 투출했으면 겹친다
        if hoeji:
            nm, ref = _guk_gyeok(day, oh, others)
            cands.append({"격": f"잡기 {nm}(회지 후보)",
                          "근거": f"지지에 {guk} {oh}국이 모두 있다 — 「如甲生辰月，逢申与子会局，则用水印」(35번 ③ 회지). "
                                  "국의 정·편은 투간이 없어 가리지 않는다",
                          "참조": f"35_japgi.md · {ref}"})
        if is_gyeok(bongi) and bongi not in useful:
            why = ("투출 장간이 합거·극제되면 → " if useful else "같은 오행 투간이 합거·극제되면 → " if same else
                   "회지한 국이 깨지면 → " if hoeji else "투출 없음 → " if not tou else "격이 될 투출 없음(비겁만 투출) → ")
            add(bongi, f"잡기 {GYEOK_NAME[sipsin(day, bongi)]}(본기·미투출)", why + f"본기 {desc(bongi)}",
                f"35_japgi.md · {GYEOK_FILE[sipsin(day, bongi)]}")
        bi = [g for g in tou if not is_gyeok(g)]
        if not cands:
            cands.append({"격": "잡기 — 본기 비겁", "근거": "투출된 재관인식 없음. 록겁은 용신이 아니므로 회지한 국이나 투간한 재관살식상을 따로 취한다",
                          "참조": "35_japgi.md · 34_geonrok_yangin.md"})
        elif bi:
            cands.append({"격": "잡기 비겁 투출(월겁 절차)", "근거": f"{mz} 중 {'·'.join(desc(g) for g in bi)} 투출 — 「透乙则用月劫」. 비겁은 용신이 아니므로 위 후보로 용신을 정한다",
                          "참조": "35_japgi.md · 34_geonrok_yangin.md"})
    elif mz == ROK[day]:
        cands.append({"격": "건록격", "근거": f"월지 {mz} = 일간 {day}의 록지. 록겁은 용신이 아니므로 투출·회지한 재·관·살·식상으로 용신을 따로 취한다(「别取财官煞食为用」)",
                      "참조": "34_geonrok_yangin.md"})
    elif YANGIN.get(day) == mz:
        cands.append({"격": "양인격", "근거": f"양간 {day}, 월지 {mz} = 양인(제왕). 관살로 제복함을 귀하게 본다",
                      "참조": "34_geonrok_yangin.md"})
    elif sipsin(day, bongi) == "겁재":
        cands.append({"격": "월겁격", "근거": f"음간 {day}, 월지 {mz} 본기 {desc(bongi)}. 건록과 같은 장에서 다룬다",
                      "참조": "34_geonrok_yangin.md"})
    else:
        add(bongi, None, f"월령 본기 {desc(bongi)} " + ("투출" if bongi in others else "미투출 — 그래도 본기가 격의 1순위"))
        # 본기도 투출했으면 변하지 않는다 — 「不透甲而透丙」, 「丙生寅月，午戌会劫，而又或透甲…则仍为印而格不破」
        chg = [g for g in tou if g != bongi and is_gyeok(g)] if bongi not in others else []
        for g in chg:
            add(g, GYEOK_NAME[sipsin(day, g)] + "(변화 후보)",
                f"중기·여기 {desc(g)} 투출 — 원문은 본기가 불투하고 중기가 투출하면 중기가 작주한다고 한다"
                "(「不透甲而透丙」, 논용신변화). 24번 71命이 본기 1순위로 맞으므로 변화 후보로 둔다")
        guk = SAMHAP_OF[mz]
        oh = SAMHAP[guk]
        if (bongi not in others and all(z in [p[1] for p in pillars] for z in guk)
                and oh not in (OHENG[day], OHENG[bongi]) and not any(OHENG[g] == oh for g in chg)):
            nm, ref = _guk_gyeok(day, oh, others)
            cands.append({"격": nm + "(회국 변화 후보)",
                          "근거": f"본기 불투, 지지에 {guk} {oh}국이 모두 있다 — 「丁生亥月，本为正官，支全卯未，则化为印」처럼 "
                                  "국의 오행으로 변할 수 있다(논용신변화). 국의 정·편은 투간으로만 가린다",
                          "참조": ref})
    out["후보"] = cands
    # 학파 차이 경고 — 월률분야에만 있는 여기가 투간했는가
    extra = [g for g in JANGGAN_SCHOOLS["wolryul"][mz] if g not in JANGGAN_SCHOOLS["jangan_ga"][mz]]
    hit = [g for g in extra if g in others]
    if hit and current_janggan_school() == "jangan_ga":
        out["학파 차이"] = (f"월률분야 기준이면 {mz} 여기 {'·'.join(desc(g) for g in hit)}도 투출로 본다 — "
                         "결과가 갈리면 두 견해를 병기한다 (--janggan wolryul)")
    out["⚠️"] = "격 '후보'까지다. 성패·구응·변격·종격은 SKILL.md Step 4~6과 19·21번으로 판정한다"
    return out

GUNGBOK_FILE = dict(zip("甲乙丙丁戊己庚辛壬癸",
    ["01_gungbok_gapmok.md", "02_gungbok_eulmok.md", "03_gungbok_byunghwa.md", "04_gungbok_junghwa.md",
     "05_gungbok_muto.md", "06_gungbok_gito.md", "07_gungbok_gyunggeum.md", "08_gungbok_singeum.md",
     "09_gungbok_imsu.md", "10_gungbok_gyesu.md"]))
JOHU_FILE = "johu_wonmun.json"
REF_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references")

_REF_JSON = {}

def ref_json(*names):
    """references 아래 JSON 자료. 파일이 없거나 깨졌으면 None — 설치본에 자료가 빠져도 나머지 계산은 돈다. 한 번 읽은 것은 다시 읽지 않는다."""
    path = os.path.join(REF_DIR, *names)
    if path not in _REF_JSON:
        try:
            with open(path, encoding="utf-8") as f:
                _REF_JSON[path] = json.load(f)
        except (OSError, ValueError):
            _REF_JSON[path] = None
    return _REF_JSON[path]

def _section_lines(path, start_pat):
    """문서에서 start_pat이 든 제목 줄부터 다음 같은·상위 제목 직전까지의 줄 범위(1부터). 없으면 None."""
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    for i, ln in enumerate(lines):
        if ln.startswith("#") and start_pat in ln:
            level = len(ln) - len(ln.lstrip("#"))
            j = next((k for k in range(i + 1, len(lines))
                      if lines[k].startswith("#") and len(lines[k]) - len(lines[k].lstrip("#")) <= level), len(lines))
            while j > i + 1 and not lines[j - 1].strip():
                j -= 1
            return i + 1, j
    return None

def johu_lookup(day, mz):
    """일간·월지의 궁통보감 취용 순서·원문(johu_wonmun.json)과 01~10번 문서에서 읽을 줄 범위.
    조후 문서는 파일마다 12달이 다 들어 있어 길다 — 그 달 절과 요약 매트릭스만 읽게 한다."""
    name = GUNGBOK_FILE[day]
    out = {"일간·월령": f"{day}일간 {mz}월"}
    data = ref_json(JOHU_FILE)
    if data is not None:
        e = data["table"][day][mz]
        out["취용 순서"] = " → ".join(f"{g}({sipsin(day, g)})" for g in e["order"])
        out["원문"] = e["quote"]
        out["취용의 까닭"] = johu_reason(day, mz, e["order"])
    else:
        out["취용 순서"] = f"references/{JOHU_FILE} 없음(또는 읽을 수 없음) — {name}의 그 달 절에서 읽는다"
    doc = os.path.join(REF_DIR, name)
    try:
        mon = _section_lines(doc, f"({mz}月生)")
        mat = _section_lines(doc, "조후 요약 매트릭스")
        out["읽을 곳"] = [f"{name} {mon[0]}~{mon[1]}줄 ({mz}月生 절)" if mon else f"{name}의 {mz}月生 절",
                       f"{name} {mat[0]}~{mat[1]}줄 (조후 요약 매트릭스)" if mat else f"{name}의 조후 요약 매트릭스"]
    except OSError:
        out["읽을 곳"] = [f"{name}의 {mz}月生 절", f"{name}의 조후 요약 매트릭스"]
    out["⚠️"] = "조후 파일은 이 두 범위만 읽는다. 격국 결과와의 겸용·불일치 판단은 SKILL.md Step 5"
    return out

def johu_reason(day, mz, order):
    """취용 글자마다 어느 원리로 풀리는지. 궁통보감이 고른 글자에 뒤에서 까닭을 붙이는 것이지, 원리로 글자를 고르는 것이 아니다(42번 §4)."""
    e, w, st, out = OHENG[day], OHENG_Z[mz], wolryeong_state(OHENG[day], mz), {}
    name, use = next(((x["id"], x["취용"]) for x in wolli_table().values() if x.get("일간") == day), ("", {}))
    for i, g in enumerate(order):
        x, why = OHENG[g], []
        if x == "火" and mz in "亥子丑寅": why.append("한난: 추위를 푼다")
        if x == "水" and mz in "巳午未": why.append("한난: 더위를 식힌다")
        if x == "水" and mz == "戌": why.append("조습: 마른 흙을 적신다")
        if g in use: why.append(f"{name}: {use[g]}")
        if st in "왕상" and x != e and (KE[x] == e or SHENG[e] == x): why.append(f"억부: {st}한 일간을 {'누른다' if KE[x] == e else '설한다'}")
        if st in "휴수사" and (SHENG[x] == e or x == e): why.append("억부: 약한 일간을 돕는다")
        if KE[x] == w and w != e: why.append(f"제화: 월령의 {w}을 다스린다")
        feeds = [o for o in order[:i] if SHENG[x] == OHENG[o]]
        if not why and feeds: why.append(f"상생: 먼저 쓰는 {'·'.join(feeds)}의 근원을 댄다")
        out[f"{g}({sipsin(day, g)})"] = why or ["원리만으로는 풀리지 않는다. 궁통보감이 그 달에 따로 세운 쓰임이다"]
    return out

def johu_clauses(pillars, unse=None):
    """궁통보감의 조건문 가운데 이 명조에서 성립한 것."""
    return [f"{p['결과']} [{p['방향']}] 「{' / '.join(b['글'] for b in p['근거'])}」" + (f" (따로 볼 것: {' / '.join(p['미정'])})" if p.get("미정") else "")
            for p, _ in jogak_new(pillars, unse) if p["유파"] == "궁통보감" and p["주제"] == "조후"]

MULSANG_DOC = "38_mulsang.md"

def mulsang_relation(a, b):
    """두 천간의 생극 방향·양쪽 일간 기준 십성·천간합충 — 38번 §3 '관계' 줄과 같은 식 (check_consistency가 대조)."""
    if a == b:
        return "같은 글자 · 서로 비견"
    oa, ob = OHENG[a], OHENG[b]
    if oa == ob: r = f"{a}{b} 같은 오행"
    elif SHENG[oa] == ob: r = f"{a}生{b}"
    elif SHENG[ob] == oa: r = f"{b}生{a}"
    elif KE[oa] == ob: r = f"{a}克{b}"
    else: r = f"{b}克{a}"
    r += f" · {a} 일간에게 {b} = {sipsin(a, b)} · {b} 일간에게 {a} = {sipsin(b, a)}"
    p = frozenset((a, b))
    if p in CHEONGAN_HAP: r += f" · 천간합({CHEONGAN_HAP[p]})"
    if p in CHEONGAN_CHUNG: r += " · 천간충"
    return r

def mulsang_key(a, b):
    """38번 §3 항목 이름 — 천간 순서로 '甲·乙'."""
    x, y = sorted((a, b), key=GAN.index)
    return f"{x}·{y}"

def mulsang_pairs(items, day_label="일간"):
    """[(라벨, 천간)] → 38번 §3에서 읽을 항목과 줄 범위. 일간이 낀 쌍을 먼저 둔다 (SKILL.md Step 6-0).
    판정이 아니라 서술용 포인터다 — 해석은 문서의 '일간 쪽에서'·'갈림 조건' 줄로 한다."""
    doc = os.path.join(REF_DIR, MULSANG_DOC)
    try:
        with open(doc, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except OSError:
        lines = None
    def where(key):
        if lines is None: return f"{MULSANG_DOC} §3 {key}"
        i = next((k for k, ln in enumerate(lines) if ln.strip() == f"### {key}"), None)
        if i is None: return f"{MULSANG_DOC} §3 {key}"
        j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("#")), len(lines))
        while j > i + 1 and not lines[j - 1].strip(): j -= 1
        return f"{MULSANG_DOC} {i + 1}~{j}줄 ({key})"
    pairs = [(items[i], items[j]) for i in range(len(items)) for j in range(i + 1, len(items))]
    pairs.sort(key=lambda p: 0 if day_label in (p[0][0], p[1][0]) else 1)
    return {f"{la}{a}—{lb}{b}": where(mulsang_key(a, b)) for (la, a), (lb, b) in pairs}

def mulsang_split(pillars, unse=None):
    """38번 §3 갈림 조건 가운데 이 명조에서 선 갈래. 서술용이며 판정 근거가 아니다."""
    return [f"{p['근거'][0]['장']}: {p['결과']} [{p['방향']}]" + (f" ({p['등급']})" if p["등급"] != "원문" else "")
            for p, _ in jogak_new(pillars, unse) if p["id"].startswith("물상-")]

# ── 상신(相神)의 인과 고리 (references/39_sangsin.md, sangsin.json) ──
SANGSIN_FILE = "sangsin.json"
SANGSIN_RULE_LAYERS = ("대운", "세운")                      # 이 층위의 합거·제복은 규칙, 그 아래는 후보 (19번 §10-1)
GYEOK_GUN = [("건록", "록겁"), ("월겁", "록겁"), ("비겁", "록겁"), ("양인", "양인"), ("정관격", "정관"), ("칠살격", "칠살"),
             ("재격", "재"), ("인격", "인"), ("인수격", "인"), ("식신격", "식신"), ("상관격", "상관")]

def sangsin_table():
    """sangsin.json. 없거나 깨졌으면 None."""
    return ref_json(SANGSIN_FILE)

def gyeok_gun(name):
    """격 이름 → 상신 조각의 격군. 국으로만 정한 「관살격」·「식상격」은 정·편을 가리지 못하므로 None."""
    return next((g for key, g in GYEOK_GUN if key in name), None)

def stem_block(gans, i, j):
    """i자리 천간이 j자리 천간에 작용하는 길을 막는 글자의 자리. 없으면 None.
    사이에 낀 글자가 ⓐ 작용하는 글자를 극하거나(일간 포함) ⓑ 일간이 아니면서 둘을 상생으로 이으면 막힌다."""
    a, b = OHENG[gans[i]], OHENG[gans[j]]
    for k in range(min(i, j) + 1, max(i, j)):
        x = OHENG[gans[k]]
        if KE[x] == a or (k != 2 and SHENG[a] == x and SHENG[x] == b):
            return k
    return None

def _sangsin_seats(pillars):
    """상신·기신이 앉을 수 있는 자리 [{자리, 이름, 십성, 오행, idx}]. 고요한 지지는 넣지 않는다(「支主地，静以待用」)."""
    day, labels = pillars[2][0], ["년간", "월간", "일간", "시간"]
    zhis = [p[1] for p in pillars]
    seats = [{"자리": "천간", "이름": f"{labels[i]} {p[0]}", "글자": p[0], "십성": [sipsin(day, p[0])], "오행": OHENG[p[0]], "idx": i}
             for i, p in enumerate(pillars) if i != 2]
    b = BONGI[zhis[1]]
    seats.append({"자리": "월령", "이름": f"월령 {zhis[1]}(본기 {b})", "글자": b, "십성": [sipsin(day, b)], "오행": OHENG[b], "idx": None})
    for guk, oh in SAMHAP.items():
        n = sum(z in zhis for z in guk)
        if n >= 2:
            seats.append({"자리": "회국" if n == 3 else "반회", "이름": "".join(z for z in guk if z in zhis) + f" {oh}국" + ("" if n == 3 else "(2자)" if guk[1] in zhis else "(2자·왕지 없음)"),
                          "글자": None, "십성": [sipsin(day, g) for g in GAN if OHENG[g] == oh], "오행": oh, "idx": None})
    return seats

def _sangsin_has(pillars, seats, cond):
    """있어야·없어야 조건 {십성, 자리} — 지지·월지 장간까지 살핀다."""
    day = pillars[2][0]
    pool = [t for s in seats if s["자리"] in cond["자리"] for t in s["십성"]]
    if "월지 장간" in cond["자리"]: pool += [sipsin(day, g) for g in JANGGAN[pillars[1][1]]]
    if "지지 장간" in cond["자리"]: pool += [sipsin(day, g) for p in pillars for g in JANGGAN[p[1]]]
    return any(t in pool for t in cond["십성"])

def _stem_acts(gans, i, j):
    """i자리 천간이 j자리 천간을 상하게 하는 작용 — [(작용, 막는 자리 또는 None)]. 합은 양쪽이 다 통해야 선다."""
    out = []
    if frozenset((gans[i], gans[j])) in CHEONGAN_HAP:
        k = stem_block(gans, i, j)
        out.append(("합거", stem_block(gans, j, i) if k is None else k))
    elif KE[OHENG[gans[i]]] == OHENG[gans[j]]:
        out.append(("제복", stem_block(gans, i, j)))
    return out

def _sangsin_act(pillars, act, gi, sang):
    """상신이 기신에 act를 하는가 → None(관계 없음) 또는 (실제 작용, 막는 자리 또는 None).
    극하는 두 천간이 합하는 짝이면 제복이 아니라 합거로 돌려준다."""
    if act == "전환": return (act, None)
    if act == "통관":
        return (act, None) if SHENG[gi["오행"]] == sang["오행"] else None
    if act == "제복" and KE[sang["오행"]] != gi["오행"]: return None
    if gi["idx"] is None or sang["idx"] is None:                               # 월령·회국은 자리 간격을 따지지 않는다
        return (act, None) if act == "제복" else None
    return next(((a, k) for a, k in _stem_acts([p[0] for p in pillars], sang["idx"], gi["idx"])
                 if a == act or act == "제복"), None)

def _sangsin_harm(gans, idx, skip=()):
    """idx자리 상신을 상하게 하는 다른 천간과, 그 천간을 다시 막는 글자(2차 구응)."""
    out = []
    labels = ["년간", "월간", "일간", "시간"]
    for i, g in enumerate(gans):
        if i in (2, idx) or i in skip: continue
        for act, k in _stem_acts(gans, i, idx):
            if k is not None: continue
            save = [f"{labels[m]} {gans[m]}의 {a}" + ("(일간이 낀 후보)" if kk == 2 else "(멀어 약함)" if abs(m - i) == 3 else "")
                    for m in range(len(gans)) if m not in (2, i, idx)
                    for a, kk in _stem_acts(gans, m, i) if kk in (None, 2)]
            out.append({"작용": act + ("(멀어 약함)" if abs(i - idx) == 3 else ""), "글자": f"{labels[i]} {g}", "구응": save})
    return out

def sangsin_chains(pillars, gun):
    """격군 하나에 대해 성립한 상신 고리와 간격에 막힌 고리."""
    data = sangsin_table()
    day, mz = pillars[2][0], pillars[1][1]
    gans, zhis = [p[0] for p in pillars], [p[1] for p in pillars]
    labels = ["년간", "월간", "일간", "시간"]
    seats = _sangsin_seats(pillars)
    found, blocked = [], []
    for r in data["적용"]:
        if gun not in r["격"]: continue
        if any(OHENG[day] in e["일간오행"] and mz in e["월지"] for e in r.get("예외", [])): continue
        if not all(_sangsin_has(pillars, seats, c) for c in r.get("있어야", [])): continue
        if any(_sangsin_has(pillars, seats, c) for c in r.get("없어야", [])): continue
        pick = lambda c: [s for s in seats if s["자리"] in c.get("자리", ["천간"]) and set(s["십성"]) & set(c["십성"])]
        gis = pick(r["기신"])
        if len(gis) < r.get("기신수", 1): continue
        if r["작용"] == ["충거"]:
            hit = [{"자리": "지지", "이름": f"{lab} {z}(본기 {BONGI[z]})", "글자": None, "idx": None}
                   for i, (lab, z) in enumerate(zip(ORIGIN_ZHI, zhis))
                   if i != 1 and frozenset((z, mz)) in CHUNG and sipsin(day, BONGI[z]) in r["상신"]["십성"]]
            found += [{"조각": r, "작용": "충거", "기신": g, "상신": s} for g in gis for s in hit]
            continue
        for g in gis:
            for s in pick(r["상신"]):
                if s is g: continue
                if "사이" in r and not any(min(g["idx"], i) < s["idx"] < max(g["idx"], i) for i, x in enumerate(gans)
                                          if i != 2 and sipsin(day, x) in r["사이"]): continue
                for act in r["작용"]:
                    res = _sangsin_act(pillars, act, g, s)
                    if res is None: continue
                    row = {"조각": r, "작용": res[0], "기신": g, "상신": s}
                    if res[1] is not None:
                        row.update(막은글자=f"{labels[res[1]]} {gans[res[1]]}", 일간=res[1] == 2)
                    to = found if res[1] is None else blocked
                    if row not in to: to.append(row)              # [제복, 합거] 조각에서 합하는 짝이 두 번 나오지 않게
    return found, blocked

def _chain_text(cs, day):
    """같은 조각·상신의 고리 묶음 → 「시간 辛(정인) → 월간 戊(편관): 통관」."""
    t = lambda x: x["이름"] + (f"({sipsin(day, x['글자'])})" if x["자리"] == "천간" else "")
    far = any(c["작용"] == "합거" and abs(c["상신"]["idx"] - c["기신"]["idx"]) == 3 for c in cs)
    return f"{t(cs[0]['상신'])} → {'·'.join(t(c['기신']) for c in cs)}: {cs[0]['작용']}" + ("(년간과 시간이 멀어 반합)" if far else "")

def _chain_groups(chains):
    out = {}
    for c in chains: out.setdefault((c["조각"]["id"], c["작용"], c["상신"]["이름"]), []).append(c)
    return list(out.values())

def sangsin_report(pillars, cands=None):
    """원국의 상신 고리 — 격 1순위 기준, 다른 격 후보는 이름만 따로. 조각마다 원문 근거를 붙인다."""
    data = sangsin_table()
    if data is None:
        return {"안내": f"references/{SANGSIN_FILE} 없음(또는 읽을 수 없음) — 19번 §10과 격별 문서(11~20번)로 직접 판정한다"}
    day, gans = pillars[2][0], [p[0] for p in pillars]
    cands = cands or gyeok_candidates(pillars)["후보"]
    out = {"읽는 법": "39_sangsin.md", "격": cands[0]["격"]}
    if gyeok_gun(cands[0]["격"]) is None:
        out["고리"] = ["국으로만 정한 격이라 정·편을 가릴 수 없다 — 격을 먼저 정한다"]
    done = set()
    for n, name in enumerate(c["격"] for c in cands):
        gun = gyeok_gun(name)
        if gun is None or gun in done: continue
        done.add(gun)
        found, blocked = sangsin_chains(pillars, gun)
        rows = []
        for cs in _chain_groups(found):
            c, r = cs[0], cs[0]["조각"]
            row = {"고리": _chain_text(cs, day), "결과": r["결과"] + ("" if c["작용"] in r["작용"] else " — 두 글자가 합하는 짝이라 극이 아니라 합으로 처리한다"),
                   "근거": " / ".join(f"「{b['글']}」({b['장']}장)" for b in r["근거"])}
            if c["상신"]["idx"] is not None:
                harm = _sangsin_harm(gans, c["상신"]["idx"], skip={x["기신"]["idx"] for x in cs})
                if harm:
                    row["상신 손상"] = [f"{h['글자']}의 {h['작용']}" + (f" — 구응: {'·'.join(h['구응'])}" if h["구응"] else " — 구응 없음")
                                     for h in harm]
                    rest = [x["상신"]["이름"] for x in found if x["조각"] is r and x["상신"]["이름"] != c["상신"]["이름"]]
                    if rest: row["남은 상신"] = "·".join(dict.fromkeys(rest))
                if c["작용"] == "합거" and c["상신"]["글자"] == day:
                    row["쟁합"] = f"상신이 일간과 같은 글자 {day}라 합거보다 쟁합으로 본다"
            if "미정" in r: row["따로 볼 것"] = r["미정"]
            if "취운" in r: row["취운"] = f"「{r['취운']['글']}」({r['취운']['장']}장)"
            rows.append(row)
        block = [f"{_chain_text([c], day)} — 사이에 낀 {c['막은글자']}에 막힘"
                 + (". 일간이 낀 간격은 원전 용례가 갈려(论正官-01은 막힘, 论偏官-03은 통함) 후보로 본다" if c["일간"] else "")
                 for c in blocked]
        order = []
        for o in data["선후"]:
            if gun not in o["격"]: continue
            pos = lambda kinds: [i for i, g in enumerate(gans) if i != 2 and sipsin(day, g) in kinds]
            a, b = pos(o["먼저"]), pos(o["나중"])
            if a and b and (max(a) < min(b) or max(b) < min(a)):
                order.append((o["결과"] if max(a) < min(b) else o["반대"]) + f" — 「{o['근거'][0]['글']}」({o['근거'][0]['장']}장)")
        sec = {"고리": rows or ["해당하는 상신 고리 없음"]}
        if block: sec["간격에 막힘"] = block
        if order: sec["선후"] = order
        if n == 0: out.update(sec)
        elif found: out.setdefault("다른 격 후보", {})[name] = sec
    if len(pillars) == 3: out["시주 미상"] = "시간에 오는 글자에 따라 고리가 더 서거나 깨질 수 있다"
    return out

def sangsin_unse(pillars, ug, label="운"):
    """운 천간 하나가 격 1순위의 상신을 건드리는가 → 걸린 것만 문장 목록. 없으면 []."""
    data = sangsin_table()
    if data is None: return []
    day = pillars[2][0]
    gun = gyeok_gun(gyeok_candidates(pillars)["후보"][0]["격"])
    if gun is None: return []
    found, _ = sangsin_chains(pillars, gun)
    live = [c for c in found if c["상신"]["idx"] is not None]
    ten = sipsin(day, ug)
    if label in SANGSIN_RULE_LAYERS: base = "규칙"
    elif label == "운": base = "대운·세운이면 규칙, 월운 이하는 후보"
    else: base = "후보"
    def hits(x):
        """운 천간이 원국 천간 x를 어떻게 하는가. 운이나 x가 일간과 같은 글자면 합은 쟁합이다."""
        if frozenset((ug, x)) in CHEONGAN_HAP: return "쟁합" if day in (ug, x) else "합거"
        return "제복" if KE[OHENG[ug]] == OHENG[x] else None
    out = {}
    for c in live:
        s, g, r = c["상신"], c["기신"], c["조각"]
        x, name = s["글자"], f"{s['이름']}({sipsin(day, s['글자'])})"
        act = hits(x)
        if act is None: continue
        mates = {o["상신"]["이름"]: o["상신"] for o in found if o["기신"]["이름"] == g["이름"] and o["상신"]["이름"] != s["이름"]}
        rest = [n for n, o in mates.items() if o["idx"] is None or hits(o["글자"]) in (None, "쟁합")]
        also = hits(g["글자"]) if g["자리"] == "천간" else None             # 운이 기신까지 함께 건드리는가
        un = r.get("취운", {})
        grade = base
        if act == "쟁합" or also in ("합거", "제복"): grade = "후보"
        elif ten in un.get("반김", []) or (act == "제복" and ten not in un.get("꺼림", [])): grade = "후보"
        line = f"운 {ug}({ten}) → 상신 {name}: {act} — " + {
            "합거": f"상신이 묶여 {g['이름']}의 작용이 되살아난다", "제복": f"상신이 눌려 {g['이름']}의 작용이 다시 커진다",
            "쟁합": "일간과 상신을 다투는 합이라 합거로 보지 않는다"}[act]
        if act != "쟁합" and also in ("합거", "제복"):
            line = f"운 {ug}({ten}) → 상신 {name}: {act} — 같은 운이 기신 {g['이름']}도 {also}해 상쇄된다"
        if rest and act != "쟁합": line += f". 남은 상신 {'·'.join(rest)}"
        if act != "쟁합" and ten in un.get("반김", []): line += f". 다만 원문은 {ten}운을 반긴다"
        out.setdefault(line, f"[{grade}]")
    return [f"{k} {v}" for k, v in out.items()]

def analyze_pillars(pillars, gender=None):
    """4기둥(시각 모름이면 연·월·일 3기둥) → 십신·장간·오행·통근·관계·격 후보 분석 dict."""
    gans, zhis = [p[0] for p in pillars], [p[1] for p in pillars]
    gl, zl = ["년간", "월간", "일간", "시간"][:len(pillars)], list(ORIGIN_ZHI[:len(pillars)])
    day, mz = gans[2], zhis[1]
    res = {"pillars": pillars, "ilgan": day, "ilgan_oheng": OHENG[day],
           "ilgan_yinyang": "음간" if YIN[day] else "양간"}
    res["sipsin_gan"] = {lab: f"{g}({sipsin(day,g)})" for lab, g in zip(gl, gans) if lab != "일간"}
    res["sipsin_zhi_bongi"] = {lab: f"{z}(본기 {BONGI[z]}→{sipsin(day,BONGI[z])})" for lab, z in zip(zl, zhis)}
    res["janggan"] = {z: "·".join(f"{g}({sipsin(day,g)})" for g in JANGGAN[z])
                      for z in dict.fromkeys(zhis)}
    res["장간 학파"] = JANGGAN_LABEL[current_janggan_school()]
    cnt = {}
    for g in gans: cnt[OHENG[g]] = cnt.get(OHENG[g],0)+1
    for z in zhis: cnt[OHENG_Z[z]] = cnt.get(OHENG_Z[z],0)+1
    res["oheng_count"] = {o: cnt.get(o,0) for o in "木火土金水"}
    # 통근: 각 천간이 지지 장간에 같은 오행을 갖는가 + 등급
    tonggn = {}
    for lab, g in zip(gl, gans):
        roots = []
        for pos, z in zip(zl, zhis):
            if any(OHENG[j]==OHENG[g] for j in JANGGAN[z]):
                grade = ROOT_GRADE[OHENG[g]].get(z, "장간")
                roots.append(f"{pos}{z}({grade})")
        tonggn[f"{lab}{g}"] = roots if roots else ["무근(無根)" if len(pillars) == 4 else "연·월·일지에 뿌리 없음(시지 미상)"]
    res["tonggn"] = tonggn
    # 월지 장간 투출 체크
    transparent = [g for g in JANGGAN[mz] if g in gans[:2] + gans[3:]]
    res["wolji_tuchul"] = ("·".join(f"{g}({sipsin(day,g)})" for g in transparent)
                          if transparent else "미투출 (격은 '격 후보' 참조)")
    res["격 후보"] = gyeok_candidates(pillars)
    res["상신 고리"] = sangsin_report(pillars, res["격 후보"]["후보"])
    res["조후"] = johu_lookup(day, mz)
    clauses = johu_clauses(pillars)
    if clauses: res["조후"]["성립한 조건문"] = clauses
    res["천간 관계"] = stem_relations(list(zip(gl, gans))) or {"—": ["없음"]}
    res["물상 쌍"] = mulsang_pairs(list(zip(gl, gans)))
    split = mulsang_split(pillars)
    if split: res["물상 갈림"] = split
    res["지지 3자 조합"] = combo_relations(list(zip(zl, zhis)))
    res["신살"] = analyze_shinsal(pillars)
    res["유파 대조"] = yupa_contrast(pillars, None, gender)
    for g, name in JOGAK_GROUPS.items():
        rows = jogak_group(g, pillars, None, gender)
        if rows: res[name] = rows
    res["삼명통회 일주·시"] = samyeong_ilju(pillars)
    return res

# ═══════════════════════ 6. 신살·십이운성 (references/29, 30) ═══════════════════════

def sibisinsal_table(gukja):
    """기준 삼합국 문자열 → {지지: 신살명}"""
    start = (ZHI.index(_MYO[gukja]) + 1) % 12      # 겁살 자리
    return {ZHI[(start + i) % 12]: SINSAL12[i] for i in range(12)}

def sibisinsal(base_zhi, target_zhi):
    """기준 지지(보통 년지)가 속한 삼합국 기준으로 target_zhi의 12신살."""
    return sibisinsal_table(SAMHAP_OF[base_zhi])[target_zhi]

def unseong(gan, zhi, mode="eum"):
    """일간(또는 임의 천간)이 지지에서 갖는 십이운성.
    mode='eum'  : 음포태 — 음간 역행 (서술·질감용, 본 저장소 기본 표기)
    mode='yang' : 양포태 — 음간도 같은 오행 양간과 동일 (통근·강약 계열)
    """
    if mode == "yang":
        g = {"乙":"甲","丁":"丙","己":"戊","辛":"庚","癸":"壬"}.get(gan, gan)
        step = 1
    else:
        g, step = gan, (-1 if YIN[gan] else 1)
    start = ZHI.index(_JANGSAENG[g])
    d = (ZHI.index(zhi) - start) * step % 12
    return UNSEONG12[d]

def gongmang(day_pillar_gz):
    """일주 기준 순중공망 2지지."""
    for i in range(60):
        if ganzhi(i) == day_pillar_gz:
            sun_start = i - (i % 10)          # 甲으로 시작하는 순의 첫 index
            return ZHI[(ZHI.index(ganzhi(sun_start)[1]) + 10) % 12] + \
                   ZHI[(ZHI.index(ganzhi(sun_start)[1]) + 11) % 12]
    return ""

def analyze_shinsal(pillars):
    """원국의 신살·십이운성 전개. references/29·30 규범에 맞춘 출력."""
    labels = ["년","월","일","시"]
    gans = [p[0] for p in pillars]
    zhis = [p[1] for p in pillars]
    day, yz, dz = gans[2], zhis[0], zhis[2]
    n = len(pillars)                                   # 시각 모름이면 3
    out = {}

    # 12신살 (년지 기준 + 일지 기준 병기)
    for base_lab, base in [("년지", yz), ("일지", dz)]:
        guk = SAMHAP_OF[base]
        out[f"12신살({base_lab} {base}·{guk}국)"] = {
            f"{labels[i]}지 {zhis[i]}": sibisinsal(base, zhis[i]) for i in range(n)}
    if SAMHAP_OF[yz] != SAMHAP_OF[dz]:
        out["12신살 기준 주의"] = "년지 기준과 일지 기준의 국이 달라 결과가 갈린다 — 병기 필수 (29_sibisinsal.md §1-1)"

    # 십이운성 (일간 기준, 두 방식 병기)
    out["십이운성(일간 기준)"] = {
        f"{labels[i]}지 {zhis[i]}": f"음포태 {unseong(day, zhis[i])} / 양포태 {unseong(day, zhis[i],'yang')}"
        for i in range(n)}
    # 십신 인종 (일간 제외 10천간)
    out["십신 인종(음포태)"] = {
        f"{labels[i]}지 {zhis[i]}": {sipsin(day, g): unseong(g, zhis[i]) for g in GAN}
        for i in range(n)}

    # 지지 상호 관계 (원국 내부)
    rel = {}
    for i in range(n):
        for j in range(i+1, n):
            r = zhi_relations(zhis[i], zhis[j])
            if r: rel[f"{labels[i]}지{zhis[i]}—{labels[j]}지{zhis[j]}"] = r
    out["원국 지지 관계"] = rel or {"—": ["없음"]}

    # 개별 신살
    ind = {}
    ya = YANGIN.get(day)
    if ya: ind["양인(A)"] = [f"{labels[i]}지" for i in range(n) if zhis[i] == ya] or ["없음" if n == 4 else "연·월·일지에 없음(시지 미상)"]
    else:  ind["양인(A)"] = ["음간 — 양인 없음이 주류 견해"]
    for nm, tb, gr in [("문창귀인", MUNCHANG, "B"), ("학당귀인", HAKDANG, "B"),
                       ("금여", GEUMYEO, "C"), ("홍염살", HONGYEOM, "C~D")]:
        t = tb[day]
        hit = [f"{labels[i]}지" for i in range(n) if zhis[i] == t]
        if hit: ind[f"{nm}({gr})"] = [f"{t} @ " + "·".join(hit)]
    ch = CHEONEUL[day]
    hit = [f"{labels[i]}지{zhis[i]}" for i in range(n) if zhis[i] in ch]
    if hit: ind["천을귀인(B)"] = hit + ["※ 귀인은 결과가 아니라 통로"]
    gm = gongmang(pillars[2])
    hit = [f"{labels[i]}지{zhis[i]}" for i in range(n) if zhis[i] in gm]
    ind["공망(A~B)"] = [f"공망지 {gm}"] + (hit if hit else ["원국에 해당 없음" if n == 4 else "연·월·일지에 해당 없음(시지 미상)"])
    bh = [f"{labels[i]}주 {pillars[i]}" for i in range(n) if pillars[i] in BAEKHO]
    if bh: ind["백호대살(B)"] = bh
    gg = [f"{labels[i]}주 {pillars[i]}" for i in range(n) if pillars[i] in GWAEGANG]
    gx = [f"{labels[i]}주 {pillars[i]}(포함 견해)" for i in range(n) if pillars[i] in GWAEGANG_X]
    if gg or gx: ind["괴강(B)"] = gg + gx
    tr = [z for z in zhis if z in "戌亥"]; jm = [z for z in zhis if z in "辰巳"]
    if len(set(tr)) == 2: ind["천라(C)"] = ["戌亥 동시 존재"]
    if len(set(jm)) == 2: ind["지망(C)"] = ["辰巳 동시 존재"]
    gs, gw = GOSIN_GWASUK[next(k for k in GOSIN_GWASUK if yz in k)]
    hit = [f"고신 {gs}" for z in zhis if z == gs] + [f"과숙 {gw}" for z in zhis if z == gw]
    if hit: ind["고신·과숙(C)"] = sorted(set(hit))
    out["개별 신살"] = ind
    out["삼재(B~C)"] = f"{SAMHAP_OF[yz]}생 → 삼재 해당 년지: {SAMJAE[SAMHAP_OF[yz]]}"
    out["⚠️ 사용 규범"] = ("신살은 격국·용신 판단의 보조다. 등급 C·D는 단독 서술 금지. "
                        "'지지육해'와 '12신살 육해살'은 다른 항목이다. (29·30번 참조)")
    return out

# ── 유파별 규칙 조각과 대조 (references/40_yupa_jogak.md, references/jogak/) ──
JOGAK_DIR = "jogak"
JOGAK_TOPICS = "topics.json"
JOGAK_FILES = ("japyeong.json", "seorak.json", "jeokcheon.json", "samyeong.json", "samyeong_sinsal.json", "sunwoon.json", "maengpa.json",
               "johu.json", "mulsang.json", "samyeong_yukchin.json", "samyeong_iron.json", "yeonhae.json", "yeonhae_iron.json")
WOLLI_FILE = "wolli.json"              # 조각이 따라 나오는 상위 원리 (42번 문서)
JOGAK_ILJU = "samyeong_ilju.json"      # 삼명통회의 일주·시주별 구절 — 유파 대조와 따로 「삼명통회 일주·시」로 낸다
DATA_FILES = (JOHU_FILE, SANGSIN_FILE, MULSANG_DOC,          # 이 스크립트가 references에서 읽는 자료 — 로더가 --data-files로 받아 간다(01~10번은 필요한 것만 따로)
              *(f"{JOGAK_DIR}/{n}" for n in (JOGAK_TOPICS, WOLLI_FILE, *JOGAK_FILES, JOGAK_ILJU)))
JOGAK_COLS = ("년", "월", "일", "시", "운")
_JOGAK = {}
# 관계 이름 → 두 지지 표 (삼합은 세 글자라 따로 센다)
_JG_PAIRS = {"충": CHUNG, "육합": YUKHAP, "형": HYEONG_PAIRS, "해": HAE, "파": PA, "원진": WONJIN}

def jogak_table():
    """references/jogak의 조각 전부 → {주제, 대조, 조각:[…유파·등급을 붙인 조각], 없는파일, 일주}. topics.json이 없으면 None."""
    base = os.path.join(REF_DIR, JOGAK_DIR)
    if base not in _JOGAK:
        load = lambda name: ref_json(JOGAK_DIR, name)
        topics, files, ilju = load(JOGAK_TOPICS), {n: load(n) for n in JOGAK_FILES}, load(JOGAK_ILJU)
        _JOGAK[base] = topics and {
            "주제": topics["주제"], "대조": topics["대조"], "없는파일": [n for n, d in files.items() if d is None],
            "일주": ilju and ilju["조각"],
            "조각": [dict(p, 유파=d["_유파"], 등급=p.get("등급", d["_등급"])) for d in files.values() if d for p in d["조각"]]}
    return _JOGAK[base]

def wolli_table():
    """references/jogak/wolli.json → {id: 원리}. 없으면 빈 dict."""
    data = ref_json(JOGAK_DIR, WOLLI_FILE)
    return {w["id"]: w for w in data["원리"]} if data else {}

def wolli_path(name):
    """원리 하나를 근본까지 거슬러 올라간 길. 전제가 여럿이면 첫째 전제를 따라간다. 추론으로 이은 자리에는 (추론)을 붙인다."""
    table, out = wolli_table(), []
    while name in table and name not in out:
        out.append(name)
        name = next(iter(table[name]["전제"]), None)
    return " ← ".join(n + ("(추론)" if table[n]["이음"] == "추론" else "") for n in out)

def wolryeong_state(oh, mz):
    """월지의 오행을 기준으로 한 왕상휴수사(삼명통회 2권). 진술축미월은 土가 왕하다."""
    m = OHENG_Z[mz]
    return ("왕" if oh == m else "상" if SHENG[m] == oh else "휴" if SHENG[oh] == m else "수" if KE[oh] == m else "사")

def _jg_ctx(pillars, unse=None, gender=None):
    """조건을 견줄 자리표. cols: [(기둥 이름, 간, 지)] — 운이 있으면 마지막에 「운」 기둥을 더한다."""
    cols = [(JOGAK_COLS[i], p[0], p[1]) for i, p in enumerate(pillars)] + ([("운", unse[0], unse[1])] if unse else [])
    return {"cols": cols, "day": pillars[2][0], "pillars": pillars, "unse": unse, "성별": gender,
            "격": gyeok_gun(gyeok_candidates(pillars)["후보"][0]["격"])}

def _jg_name(col, char, gan):
    return f"{col}{'간' if gan else '지'} {char}"

def _jg_cells(ctx, cols=None, layer=None):
    """[(기둥 번호, 간인가, 글자, 십성)] — 일간의 십성은 「일간」으로 둔다. 지지의 십성은 본기다."""
    out = []
    for i, (c, g, z) in enumerate(ctx["cols"]):
        if cols and c not in cols: continue
        if layer != "지": out.append((i, True, g, "일간" if c == "일" else sipsin(ctx["day"], g)))
        if layer != "간": out.append((i, False, z, sipsin(ctx["day"], BONGI[z])))
    return out

def _jg_zhi_pairs(ctx, kind, chars=None):
    """그 관계가 선 두 지지의 기둥 번호 쌍."""
    zs = [z for _, _, z in ctx["cols"]]
    out = []
    for i in range(len(zs)):
        for j in range(i + 1, len(zs)):
            a, b = zs[i], zs[j]
            hit = (a == b and a in JAHYEONG) if kind == "형" and a == b else frozenset((a, b)) in _JG_PAIRS[kind]
            if hit and (not chars or (a in chars and b in chars)): out.append((i, j))
    return out

def _jg_samhap(ctx, cols=None):
    """다 찬 삼합마다 그 글자들이 앉은 기둥 번호 목록."""
    zs = [(i, z) for i, (c, _, z) in enumerate(ctx["cols"]) if not cols or c in cols]
    return [[i for i, z in zs if z in guk] for guk in SAMHAP if all(any(z == g for _, z in zs) for g in guk)]

def _jg_rooted(gan, zhis):
    return any(OHENG[j] == OHENG[gan] for z in zhis for j in JANGGAN[z])

def _jg_shinsal(ctx, name, base=None):
    """신살 이름 → 해당 글자가 앉은 자리 이름 목록. 기준을 주지 않으면 12신살은 년지·일지를 함께 본다."""
    p, day, cols = ctx["pillars"], ctx["day"], ctx["cols"]
    at = lambda zs: [_jg_name(c, z, False) for c, _, z in cols if z in zs]
    name12 = {"도화": "년살", "역마": "역마살", "화개": "화개살"}.get(name, name)
    if name12 in SINSAL12:
        bases = {"년지": p[0][1], "일지": p[2][1]}
        # 기준이 된 글자 자신은 세지 않는다 — 화개·장성은 제 자리에 늘 걸리기 때문이다
        return list(dict.fromkeys(_jg_name(c, z, False) + f"({lab} 기준)" for lab, b in bases.items() if base in (None, lab)
                                  for c, _, z in cols if c + "지" != lab and sibisinsal(b, z) == name12))
    table = {"천을귀인": CHEONEUL, "문창귀인": MUNCHANG, "학당귀인": HAKDANG, "금여": GEUMYEO, "홍염살": HONGYEOM, "양인": YANGIN}
    if name in table: return at(table[name].get(day, ""))
    if name == "공망":                                                  # 일주의 순이 기본. 책이 생년의 순으로 말한 조각은 기준을 년주로 둔다
        me, row = ("년", p[0]) if base == "년주" else ("일", p[2])
        return [_jg_name(c, z, False) for c, _, z in cols if c != me and z in gongmang(row)]
    if name in ("괴강", "백호대살"):
        return [f"{c}주 {g}{z}" for c, g, z in cols if g + z in (GWAEGANG if name == "괴강" else BAEKHO)]
    if name in ("고신", "과숙"):
        return at(GOSIN_GWASUK[next(k for k in GOSIN_GWASUK if p[0][1] in k)][name == "과숙"])
    raise ValueError(f"모르는 신살 {name!r}")

def _jg_side(ctx, spec):
    """짝 조건의 한쪽 {십성·글자, 기둥, 층} → 자리 목록."""
    return [c for c in _jg_cells(ctx, spec.get("기둥"), spec.get("층"))
            if ("일간" in (spec.get("십성") or ()) or c[3] != "일간")
            and (not spec.get("십성") or c[3] in spec["십성"]) and ("글자" not in spec or c[2] in spec["글자"])]

def _jg_pair(ctx, c):
    out = []
    oh = lambda x: OHENG[x[2]] if x[1] else OHENG_Z[x[2]]
    for a in _jg_side(ctx, c["주"]):
        for b in _jg_side(ctx, c["객"]):
            if a[:2] == b[:2]: continue
            if c.get("인접") and abs(a[0] - b[0]) != 1 and "운" not in (ctx["cols"][a[0]][0], ctx["cols"][b[0]][0]): continue
            k = c["관계"]
            ok = (KE[oh(a)] == oh(b) if k == "극" else SHENG[oh(a)] == oh(b) if k == "생"
                  else a[1] and b[1] and frozenset((a[2], b[2])) in CHEONGAN_HAP if k == "간합"
                  else not a[1] and not b[1] and frozenset((a[2], b[2])) in _JG_PAIRS[k])
            if ok: out.append(" → ".join(_jg_name(ctx["cols"][x[0]][0], x[2], x[1]) for x in (a, b)))
    return out

def _jg_test(ctx, c):
    """조건 하나 → 걸린 자리 이름 목록. 비어 있으면 성립하지 않는다. 조건 어휘는 40번 문서 §3."""
    cols, day = ctx["cols"], ctx["day"]
    names = lambda ij: "—".join(_jg_name(cols[i][0], cols[i][2], False) for i in ij)
    if "모두" in c:
        hits = [_jg_test(ctx, x) for x in c["모두"]]
        return [h for hs in hits for h in hs] if all(hits) else []
    if "겹자리" in c:                                                     # 조건들이 같은 기둥에서 만나야 한다
        hits = [_jg_test(ctx, x) for x in c["겹자리"]]
        seat = lambda h: set(re.findall(r"([년월일시운])[간지주] ", re.sub(r"\([^)]*\)", "", h)))
        both = set.intersection(*({k for h in hs for k in seat(h)} for hs in hits))
        return [h for hs in hits for h in hs if seat(h) & both]
    if "어느하나" in c: return [h for x in c["어느하나"] for h in _jg_test(ctx, x)]
    if "짝" in c: return _jg_pair(ctx, c["짝"])
    if "격" in c: return [f"{ctx['격']}격"] if ctx["격"] in c["격"] else []
    if "글자" in c and "자리" in c and "관계" not in c:
        hits = [_jg_name(cols[i][0], x, gan) for i, gan, x, _ in _jg_cells(ctx, c["자리"]) if x in c["글자"]]
        return hits if len(hits) >= c.get("최소", 1) else []
    if "십성" in c:
        where = c.get("자리", "어디든")
        cells = _jg_cells(ctx, c.get("기둥"), {"투출": "간", "지지": "지"}.get(where))
        if where == "월령": cells = _jg_cells(ctx, ["월"], "지")
        hits = [_jg_name(cols[i][0], x, gan) + f"({t})" for i, gan, x, t in cells if t in c["십성"]]
        return hits if len(hits) >= c.get("최소", 1) else []
    if "장간" in c:                                                       # 지장간에 숨어 있음(원문의 「藏」). 투출했는지는 묻지 않는다. 「밖」에 든 지지는 세지 않는다
        hits = [_jg_name(k, z, False) + f" 속 {g}" for k, _, z in cols
                if ("자리" not in c or k in c["자리"]) and z not in c.get("밖", []) for g in JANGGAN[z] if g in c["장간"]]
        return hits if len(hits) >= c.get("최소", 1) else []
    if "오행" in c:                                                       # 일간을 뺀 글자를 센다. 지지는 본기의 오행으로 센다
        hits = [_jg_name(cols[i][0], x, gan) for i, gan, x, t in _jg_cells(ctx, c.get("자리"), c.get("층"))
                if t != "일간" and (OHENG[x] if gan else OHENG_Z[x]) in c["오행"]]
        return hits if len(hits) >= c.get("최소", 1) else []
    if "국" in c:                                                         # 다 찬 삼합이나 방합. 「종류」를 주면 그 가운데 하나만 본다
        guk = {k: v for name, table in (("삼합", SAMHAP), ("방합", BANGHAP_OH)) if c.get("종류", name) == name for k, v in table.items()}
        want = {OHENG[g] for g in GAN if sipsin(day, g) in c["국"]} | set(c["국"])      # 오행 대신 십성을 적으면 일간에서 본 그 십성의 국이다(재국·관국)
        natal = [x for x in cols if x[0] != "운"]
        full = lambda g, xs: all(z in [x for _, _, x in xs] for z in g)
        return ["—".join(_jg_name(k, z, False) for k, _, z in (natal if full(g, natal) else cols) if z in g) + f" {oh}국"     # 원국에서 이미 찬 국에 운은 겹칠 뿐이다
                for g, oh in guk.items() if oh in want and full(g, cols)]
    if "월령상태" in c:                                                    # 월령에서 본 일간의 왕상휴수사
        state = wolryeong_state(OHENG[day], ctx["pillars"][1][1])
        return [f"월지 {ctx['pillars'][1][1]}({OHENG[day]}{state})"] if state in c["월령상태"] else []
    if "별" in c:                                                         # 육친을 맡은 십성(夫星·子星)이 월령이나 한 지지에서 어떤 힘을 받는가. 있는지는 따로 묻는다
        stars = [g for g in GAN if sipsin(day, g) in c["별"]]
        if c.get("숨음"):
            return [_jg_name(k, z, False) + f" 속 {g}" for k, _, z in cols if "자리" not in c or k in c["자리"] for g in JANGGAN[z] if g in stars]
        if "월령" in c:
            mz = ctx["pillars"][1][1]
            return [f"월지 {mz}({sipsin(day, g)} {g} {wolryeong_state(OHENG[g], mz)})" for g in stars if wolryeong_state(OHENG[g], mz) in c["월령"]]
        return [_jg_name(k, z, False) + f"({sipsin(day, g)} {g}의 {unseong(g, z)})" for k, _, z in cols if k == c["자리"]
                for g in stars if unseong(g, z) in c["운성"]]
    if "성별" in c:                                                       # 성별을 모르면 성립하지 않는다
        return [{"M": "남명", "F": "여명"}[ctx["성별"]]] if ctx["성별"] == c["성별"] else []
    if "순서" in c:
        pos = lambda ts: [i for i, _, _, t in _jg_cells(ctx, JOGAK_COLS[:4], "간") if t in ts]
        a, b = pos(c["순서"]["먼저"]), pos(c["순서"]["나중"])
        return [_jg_name(cols[i][0], cols[i][1], True) for i in a + b] if a and b and max(a) < min(b) else []
    if "신살" in c:
        ns = c["신살"] if isinstance(c["신살"], list) else [c["신살"]]
        hits = [f"{n}: {h}" for n in ns for h in _jg_shinsal(ctx, n, c.get("기준")) if "자리" not in c or h[0] in c["자리"]]
        return hits if len(hits) >= c.get("최소", 1) else []
    if "운성" in c:
        return [_jg_name(k, z, False) + f"({unseong(day, z)})" for k, _, z in cols
                if ("자리" not in c or k in c["자리"]) and unseong(day, z) in c["운성"]]
    if "관계" in c:
        kind, need, only = c["관계"], c.get("낀", []), c.get("자리")
        if kind == "공망":
            return [h for h in _jg_shinsal(ctx, "공망") if not only or h[0] in only]
        if kind == "삼합":
            sets = [s for s in _jg_samhap(ctx, only) if not need or any(cols[i][0] in need for i in s)]
            if "운" in need:                                          # 운이 채워서 새로 선 국만 — 이미 선 국에 겹친 것은 뺀다
                natal = {z for k, _, z in cols if k != "운"}
                sets = [s for s in sets if not set(SAMHAP_OF[cols[s[0]][2]]) <= natal]
            return [names(s) for s in sets]
        return [names(p) for p in _jg_zhi_pairs(ctx, kind, c.get("글자"))
                if (not only or all(cols[i][0] in only for i in p)) and (not need or any(cols[i][0] in need for i in p))
                and ("떨어짐" not in c or (cols[p[1]][0] != "운" and p[1] - p[0] >= c["떨어짐"]))]
    if "겹침" in c:
        k, others = c["겹침"]
        out = []
        for p in _jg_zhi_pairs(ctx, k, c.get("글자")):
            for o in others:
                groups = _jg_samhap(ctx) if o == "삼합" else _jg_zhi_pairs(ctx, o)
                out += [f"{names(p)} {k}, {names(q)} {o}" for q in groups if set(p) & set(q) and not set(p) >= set(q)]
        return out
    if "반합" in c:
        zs, out = [z for _, _, z in cols], []
        for guk in SAMHAP:
            have = [z for z in guk if z in zs]
            if len(have) != 2 or ("왕지" if guk[1] in have else "왕지 없음") not in c["반합"]: continue
            seats = [(k, z) for k, _, z in cols if z in have]
            natal = [(k, z) for k, z in seats if k != "운"]
            if {z for _, z in natal} == set(have): seats = natal             # 원국에서 이미 선 반합 — 운이 같은 글자를 더해도 새로 서지 않는다
            out.append("—".join(_jg_name(k, z, False) for k, z in seats) + " 반합")
        return out
    if "간합" in c:
        q, out = c["간합"], []
        for i in range(len(cols)):
            for j in range(i + 1, len(cols)):
                if frozenset((cols[i][1], cols[j][1])) not in CHEONGAN_HAP: continue
                if ("일" in (cols[i][0], cols[j][0])) != q["일간"]: continue
                # 운은 원국 어느 자리와도 거리를 두지 않는다
                if "떨어짐" in q and (cols[j][0] == "운" or j - i < q["떨어짐"]): continue
                out.append("—".join(_jg_name(cols[k][0], cols[k][1], True) for k in (i, j)))
        return out
    if "음장생" in c:
        return [_jg_name(k, z, False) for k, _, z in cols if YIN[day] and z == _JANGSAENG[day]]
    if "무근" in c:
        zs = [z for _, _, z in cols]
        return [_jg_name(k, g, True) + f"({sipsin(day, g)})" for k, g, _ in cols
                if k != "일" and sipsin(day, g) in c["무근"] and not _jg_rooted(g, zs)]
    if "글자뿌리" in c:                                                    # 드러난 그 천간들이 저마다 지장간에 같은 오행을 두었다
        zs, on = [z for _, _, z in cols], [(k, g) for k, g, _ in cols if g in c["글자뿌리"]]
        ok = on and set(c["글자뿌리"]) <= {g for _, g in on} and all(_jg_rooted(g, zs) for _, g in on)
        return [_jg_name(k, g, True) + "(통근)" for k, g in on] if ok else []
    if "양인" in c: return [h for h in _jg_shinsal(ctx, "양인") if h[0] in c["양인"]]
    if "글자녹" in c: return [_jg_name(k, z, False) for k, _, z in cols if k in c["글자녹"] and z == ROK[day]]
    if "녹손상" in c:
        return [names(p) + f" {k}" for k in c["녹손상"] for p in _jg_zhi_pairs(ctx, k) if ROK[day] in (cols[p[0]][2], cols[p[1]][2])]
    if any(k in c for k in ("운무근", "운통근", "운뿌리", "운투출")):
        if not ctx["unse"]: return []
        (ug, uz), natal = ctx["unse"], cols[:-1]
        clash = KE[OHENG[ug]] == OHENG_Z[uz] or KE[OHENG_Z[uz]] == OHENG[ug]
        loose = clash and not _jg_rooted(ug, [uz])                 # 干支가 서로 극하고 지장간에도 같은 오행이 없다
        if "운무근" in c: return [f"운 {ug}{uz}"] if loose else []
        if "운통근" in c: return [] if loose else [f"운 {ug}{uz}"]
        if "운뿌리" in c:
            return [f"{_jg_name(k, g, True)} → 운지 {uz}" for k, g, _ in natal
                    if k != "일" and not _jg_rooted(g, [z for _, _, z in natal]) and _jg_rooted(g, [uz])]
        return [f"{_jg_name(k, z, False)} 속 {ug} → 운간 {ug}" for k, _, z in natal if ug in JANGGAN[z]] \
            if ug not in [g for _, g, _ in natal] else []
    m = next((k for k in c if len(k) == 2 and k[0] in "년월일시운" and k[1] in "간지주"), None)
    if m is None: raise ValueError(f"모르는 조건 {c!r}")
    got = {k: {"간": g, "지": z, "주": g + z} for k, g, z in cols}.get(m[0])
    return [f"{m} {got[m[1]]}"] if got and got[m[1]] in c[m] else []

JOGAK_DUP = "원국에 이미 섬 — 운은 겹침"

def jogak_match(pillars, unse=None, gender=None):
    """원국(과 운)에서 성립한 조각 → [(조각, 걸린 자리)]. 운을 주면 운이 관여한 것만 내고,
    원국에 이미 선 조각에 운이 같은 글자(천간·지지 본기의 십성이 같은 글자)를 되풀이한 것은 걸린 자리 끝에 JOGAK_DUP을 붙인다."""
    data = jogak_table()
    if data is None: return []
    ctx, out = _jg_ctx(pillars, unse, gender), []
    natal = {p["id"]: h for p, h in jogak_match(pillars, None, gender)} if unse else {}
    chars = lambda hs, who: {next((t for t in re.findall(r"\(([^)]*)\)", h) if t in SIPSEONG_ORDER), x)
                             for h in hs for x in re.findall(rf"[{who}][간지주] (\w+)", h)}
    for p in data["조각"]:
        if p.get("참고"): continue                                        # 조건을 계산하지 못하는 조각은 41번 표에만 싣는다
        hits = []
        for c in p["조건"]:                                                 # 하나라도 서지 않으면 거기서 멈춘다
            hits.append(_jg_test(ctx, c))
            if not hits[-1]: break
        if not hits[-1] or any(_jg_test(ctx, c) for c in p.get("없어야", [])): continue
        if unse:
            if not any("운" in h for hs in hits for h in hs): continue
            hits = [[h for h in hs if "운" in h] or hs for hs in hits]      # 같은 조건을 채우는 원국 글자는 덜어 운이 한 일만 남긴다
        flat = list(dict.fromkeys(h for hs in hits for h in hs))
        if p["id"] in natal and not p.get("거듭"):                          # 새 관계(—·→)나 원국에 없던 글자를 들인 것은 겹침이 아니다. 원국에서 이미 찬 개수에 하나 더한 것은 겹침이다
            fresh = [h for c, hs in zip(p["조건"], hits) if "최소" not in c for h in hs if "운" in h]
            if not any("—" in h or "→" in h for h in flat if "운" in h) and chars(fresh, "운") <= chars(natal[p["id"]], "년월일시"):
                flat.append(JOGAK_DUP)
        out.append((p, flat))
    return out

def jogak_new(pillars, unse=None, gender=None):
    """성립한 조각. 운을 주면 원국에서 이미 선 것을 빼고 운이 새로 세운 것만 남긴다."""
    if not unse: return jogak_match(pillars, None, gender)
    natal = {p["id"] for p, _ in jogak_match(pillars, None, gender)}
    return [(p, h) for p, h in jogak_match(pillars, unse, gender) if p["id"] not in natal]

def _jg_source(b):
    """근거 하나의 출처 표기."""
    if "카드" in b: return f"{b['카드']} #{b['번호']}"
    if "권" in b: return f"{b['권']}권"
    return b["곳"] if "곳" in b else f"{b['장']}장" if isinstance(b["장"], int) else b["장"]

JOGAK_SOFT = ("가설", "후보")          # 출처 옆에 등급을 밝혀 적는 조각

def _jg_sources(p):
    """조각 하나의 출처 전부."""
    return "·".join(dict.fromkeys(_jg_source(b) for b in p["근거"]))

def _jg_note(p, *tags):
    """조각 뒤 괄호에 적는 말: 출처, 확정이 아닌 등급, 꼬리표, 따로 볼 것."""
    grade = [p["등급"]] if p["등급"] in JOGAK_SOFT else []
    more = ["따로 볼 것: " + " / ".join(p["미정"])] if p.get("미정") else []
    return "; ".join([_jg_sources(p), *grade, *tags, *more])

def yupa_contrast(pillars, unse=None, gender=None):
    """「유파 대조」: 두 유파 이상이 같은 자리를 두고 말하는 주제. 유파마다 요지와 출처, 유파끼리 갈리는 종류."""
    data = jogak_table()
    if data is None:
        return {"안내": f"references/{JOGAK_DIR}/{JOGAK_TOPICS} 없음(또는 읽을 수 없음) — 23번 이견 문서로 직접 견준다"}
    rows = jogak_match(pillars, unse, gender)
    ids = {p["id"] for p, _ in rows}
    out = {}
    for t in data["주제"]:
        if t.get("묶음"): continue                                       # 묶음이 있는 주제는 jogak_group이 따로 낸다
        mine = [(p, h) for p, h in rows if p["주제"] == t["id"]]
        notes = [c for c in data["대조"] if c["주제"] == t["id"] and set(c["조각"]) <= ids]
        if all(c.get("상시") for c in notes): continue                   # 거의 모든 명조에 서는 일반론뿐이면 싣지 않는다(41번 표에 있다)
        by = {}
        for p, hits in mine:
            note = _jg_note(p, *([JOGAK_DUP] if JOGAK_DUP in hits else []))
            by.setdefault(p["유파"], []).append(f"{p['결과']} ({note})")
        out[t["제목"]] = {"걸린 자리": list(dict.fromkeys(h for _, hs in mine for h in hs if h != JOGAK_DUP)), "유파": by,
                        "견줌": [f"[{c['종류']}] {c['말']}" for c in notes]}
        if t.get("원리") and wolli_table(): out[t["제목"]]["원리"] = [wolli_path(w) for w in t["원리"]]
        if "이견" in t: out[t["제목"]]["더 볼 곳"] = f"23번 이견 항목 {t['이견']}"
    if data["없는파일"]: out["안내"] = "읽지 못한 조각 파일: " + "·".join(data["없는파일"])
    return out or {"—": "유파끼리 견줄 자리가 없다"}

JOGAK_GROUPS = {"육친": "육친", "사람": "성정·질병·부귀빈천"}        # topics.json의 「묶음」 → 출력 이름

def jogak_group(group, pillars, unse=None, gender=None):
    """「육친」(배우자·자식·부모·형제·여명)과 「성정·질병·부귀빈천」: 성립한 조각을 주제마다 유파별로. 성별을 모르면 남녀가 갈리는 조각은 빠진다."""
    data, out = jogak_table(), {}
    if data is None: return {}
    rows = jogak_new(pillars, unse, gender)
    ids = {p["id"] for p, _ in rows}
    for t in data["주제"]:
        if t.get("묶음") != group: continue
        by = {}
        for p, _ in rows:
            if p["주제"] == t["id"]:
                by.setdefault(p["유파"], []).append(f"{p['결과']} [{p['방향']}] ({_jg_note(p)})")
        if not by: continue
        out[t["제목"]] = by
        notes = [f"[{c['종류']}] {c['말']}" for c in data["대조"] if c["주제"] == t["id"] and set(c["조각"]) <= ids]
        if notes: by["견줌"] = notes
    if out and not gender and group == "육친": out["안내"] = "성별을 주지 않아 아내·남편·자식 별이 남녀로 갈리는 조각은 빠졌다 — --gender M 또는 F"
    return out

def yupa_full(pillars, unse=None, gender=None):
    """「유파 조각」(--yupa): 성립한 조각 전부를 유파별로, 원문 근거와 따로 볼 조건, 같은 책에서 맞서는 말, 읽으며 고친 글자까지."""
    data, out = jogak_table(), {}
    if data is None: return yupa_contrast(pillars, unse, gender)
    title = {t["id"]: t["제목"] for t in data["주제"]}
    roots = {t["id"]: t.get("원리", []) for t in data["주제"]}
    for p, hits in jogak_match(pillars, unse, gender):
        row = {"조각": p["id"], "주제": title.get(p["주제"], p["주제"]), "층": p["층"], "걸린 자리": hits, "결과": p["결과"], "방향": p["방향"],
               "근거": [f"「{b['글']}」({_jg_source(b)})" if "글" in b else _jg_source(b) + (" " + " ".join(b["출처"]) if b.get("출처") else "")
                      for b in p["근거"]]}
        chain = [wolli_path(w) for w in p.get("원리") or roots.get(p["주제"], [])]
        if any(chain): row["원리"] = chain
        if "미정" in p: row["따로 볼 것"] = p["미정"]
        if "반대" in p: row["같은 책의 다른 말"] = [f"{b['까닭']} 「{b['글']}」({_jg_source(b)})" for b in p["반대"]]
        if "교정" in p: row["교정"] = p["교정"]
        out.setdefault(f"{p['유파']} [{p['등급']}]", []).append(row)
    return out or {"—": "성립한 조각이 없다"}

def samyeong_ilju(pillars):
    """「삼명통회 일주·시」: 일주 시결, 일주×시주, 일간×시주의 길·흉 갈래. 가르는 조건을 계산하지 못하므로 두 갈래를 조건과 함께 낸다. 확인해서 고르는 일은 풀이의 몫이다(40번 §3)."""
    data = jogak_table()
    if data is None or not data["일주"]:
        return {"안내": f"references/{JOGAK_DIR}/{JOGAK_ILJU} 없음(또는 읽을 수 없음)"}
    ctx, out = _jg_ctx(pillars), {}
    for p in data["일주"]:
        if not all(_jg_test(ctx, c) for c in p["조건"]): continue
        key = p["주제"] if p["id"].startswith("시단-") or len(p["조건"]) == 1 else f"{p['주제']} × {pillars[3]}시"
        row = {"작용": p["작용"], "결과": p["결과"], "방향": p["방향"]}
        if "미정" in p: row["가르는 것"] = p["미정"]
        if "교정" in p: row["교정"] = p["교정"]
        if "×" in key: row["원문"] = p["근거"][-1]["글"]                     # 달마다 갈리는 말이라 구절을 그대로 싣는다
        row["근거"] = _jg_source(p["근거"][-1]) + ("" if p["대조"] == "PDF" else " (목판본 스캔 대조 전)")
        out.setdefault(key, []).append(row)
    return out

# ═══════════════════════ 7. 대운·세운·월운 ═══════════════════════

def daewoon(pillars, gender, birth_utc, month_info, wall=utc_to_wall):
    """대운: 방향(연간 음양×성별), 대운수(절기까지 일수/3), 시작일, 간지 10개.
    birth_utc·month_info 모두 UTC 기준 — 경도 보정 시각을 섞지 않는다 (errata #18).
    wall: UTC → 표시용 벽시계 변환 함수."""
    year_gan = pillars[0][0]
    yang_year = not YIN[year_gan]
    forward = (yang_year and gender == "M") or ((not yang_year) and gender == "F")
    if forward:
        jie, nm = month_info["next_jie_utc"], month_info["next_jie_name"]
        delta = jie - birth_utc
        ref = f"다음 절기 {nm}({jie_display(wall(jie)):%Y-%m-%d %H:%M})"
    else:
        jie, nm = month_info["prev_jie_utc"], month_info["prev_jie_name"]
        delta = birth_utc - jie
        ref = f"이전 절기 {nm}({jie_display(wall(jie)):%Y-%m-%d %H:%M})"
    days = delta.total_seconds() / 86400
    age_exact = days / 3            # 3일 = 1년 (1일 = 4개월, 1시진 = 10일)
    start_age = _round_half_up(age_exact)
    floor1 = start_age == 0
    if floor1: start_age = 1  # 최소 1세 관례
    start = wall(birth_utc + timedelta(days=age_exact * 365.2425))
    for i in range(60):
        if ganzhi(i) == pillars[1]: m60 = i; break
    seq = [ganzhi((m60 + n) % 60 if forward else (m60 - n) % 60) for n in range(1, 11)]
    yrs, mos = int(age_exact), int((age_exact % 1) * 12)      # 만 나이 — 내림
    return {"direction": "순행" if forward else "역행",
            "rule": f"연간 {year_gan}({'양' if yang_year else '음'}간) × {'남' if gender=='M' else '여'}명 → {'순행' if forward else '역행'} (양남음녀 순행)",
            "ref": ref, "days_to_jie": round(days,2),
            "start_age": start_age, "age_exact": math.floor(age_exact * 100) / 100,   # 내림 표시 — 반올림하면 1.4999…가 1.5로 보여 대운수 1과 어긋난다
            "start_date": f"{start:%Y-%m-%d}",
            "나이 기준": (f"대운수 {start_age}{'은' if start_age % 10 in (0, 1, 3, 6, 7, 8) else '는'} 출생 후 경과 연수(만 {yrs}년 {mos}개월)"
                       + ("를 반올림하면 0이라 최소 1세 관례로 올린 값이다. " if floor1 else "를 반올림한 관례 정수다. ")
                       + "세는나이로 표기하는 만세력은 +1 하기도 한다. 실제 교체 시점은 각 대운의 start다"),
            "list": [{"n":i+1, "ganzhi":gz, "age":start_age+10*i,
                      "start": f"{wall(birth_utc + timedelta(days=(age_exact + 10*i) * 365.2425)):%Y-%m}"}
                     for i,gz in enumerate(seq)]}

def sewoon(year):
    return year_pillar(year)

def wolwoon_table(year, tz_hours=None, zone="Asia/Seoul"):
    yg = year_pillar(year)[0]
    rows = []
    for k in range(12):
        jdt = jie_display(utc_to_wall(jie_datetime_utc(year, k), zone, tz_hours))
        mzhi = MONTH_ZHI[k]
        rows.append({"month_zhi": mzhi, "ganzhi": month_gan(yg, mzhi)+mzhi,
                     "jie": JIE_NAMES[k], "jie_enter": jdt.strftime("%Y-%m-%d %H:%M")})
    return rows

# ═══════════════════════ 8. 십성 인종(引從) 체계 (references/32) ═══════════════════════
# 일간 → 십성 10개를 각각 천간으로 확정 → 대상 지지에서 음포태 운성을 읽는다.
# ⚠️ 서술 전용. 통근·강약 판정과 28번 점수식에는 절대 넣지 않는다. (32_injong.md §1)

def sipseong_gan(day_gan):
    """일간 → {십성: 천간}. 10천간과 10십성은 일대일 대응한다."""
    return {sipsin(day_gan, g): g for g in GAN}

def injong(day_gan, zhi):
    """일간 기준 십성 10개를 대상 지지에서 인종. {십성: 운성} (음포태)."""
    return {sipsin(day_gan, g): unseong(g, zhi) for g in GAN}

def injong_pairs(day_gan, zhi):
    """오행 그룹 5조로 묶은 인종 결과. 저자·실전 서술이 읽는 단위가 개별 십성이 아니라 이 5조다."""
    row = injong(day_gan, zhi)
    out = {}
    for grp in GROUP_ORDER:
        mem = [s for s in SIPSEONG_ORDER if SIPSEONG_GROUP[s] == grp]
        us = [row[s] for s in mem]
        out[grp] = {
            "십성": {s: row[s] for s in mem},
            "슬롯": SLOT_PAIR.get(frozenset(us), "혼합"),
            "상태": "".join(sorted({UNSEONG_STATE[u] for u in us})),
        }
    return out

def gaego(zhi, context):
    """사고지의 개폐(開閉) 판정. context = 대조할 지지 목록(원국 4자 + 세운·대운 지지 등).
    ⚠️ 개고 조건은 학파 이견 항목 — 충개고가 주류, 합은 작용 강화이지 개폐 조건이 아니다."""
    if zhi not in GOJI_KEY:
        return None
    ch = GOJI_CHUNG[zhi]
    keys = GOJI_KEY[zhi]
    hit_ch = [z for z in context if z == ch]
    hit_hap = [z for z in context if z in keys]
    out = {"묘고": zhi, "삼합 짝": "·".join(keys), "충 파트너": ch}
    if hit_ch:
        out["판정"] = "충개고(沖開庫) — 창고 문이 강제로 열린다"
        out["근거"] = f"대조 지지에 {ch} 존재 ({zhi}{ch}충)"
        out["주의"] = "개방과 동시에 손상을 동반한다. 열린 것이 곧 길한 것은 아니다"
    elif hit_hap:
        out["판정"] = "합국 성립 — 화개(華蓋) 작용 강화"
        out["근거"] = f"대조 지지에 {'·'.join(sorted(set(hit_hap)))} 존재 (반합)"
        out["주의"] = ("⚠️ 삼합 짝은 '작용 강화' 조건이지 개폐 조건이 아니다. "
                      "합이 묘고를 여는가 오히려 묶는가는 학파 이견 — 병기할 것")
    else:
        out["판정"] = "폐고(閉庫) — 잠복 유지"
        out["근거"] = "대조 지지에 충 파트너도 삼합 짝도 없음"
        out["주의"] = "입묘한 십성은 이 기간에 기대 영역이 아니다. 정리·보관 쪽으로 읽는다"
    return out

def gaego_hour_note(zhi, verdict):
    """시지 미상(3기둥)일 때 시지에 따라 개폐가 바뀌는 경우. 충개고는 시지가 무엇이든 그대로다 — 충을 먼저 본다(gaego)."""
    if verdict.startswith("폐고"):
        return f"시지가 {GOJI_CHUNG[zhi]}(충)이면 충개고, {'·'.join(GOJI_KEY[zhi])}(삼합 짝)이면 합국으로 바뀐다"
    if verdict.startswith("합국"):
        return f"시지가 {GOJI_CHUNG[zhi]}(충)이면 충개고로 바뀐다"
    return None

def ijung_ipmyo(day_gan, zhi):
    """이중 입묘(二重入墓) — 인종상 墓이면서 그 지지의 지장간이기도 한 십성.
    戌·丑에서만 성립한다(본기 戊·己가 각각 그 자리의 墓). 辰·未는 본기가 관대라 해당 없음."""
    if zhi not in GOJI_KEY:
        return []
    myo = {sipsin(day_gan, g) for g in GAN if unseong(g, zhi) == "묘"}
    jang = {sipsin(day_gan, g) for g in JANGGAN[zhi]}
    return sorted(myo & jang)

def wongug_hold(pillars, day_gan):
    """원국 보유도 — 각 십성의 천간이 원국에 실제로 있는가. (32_injong.md §5)
    투간 > 지장간 > 무. 일간 자신은 비견 판정에서 제외한다."""
    gans = [p[0] for p in pillars]
    other_gans = [g for i, g in enumerate(gans) if i != 2]
    jang = [c for p in pillars for c in JANGGAN[p[1]]]
    out = {}
    for s, g in sipseong_gan(day_gan).items():
        if g in other_gans:  out[s] = "투간"
        elif g in jang:      out[s] = "지장간"
        else:                out[s] = "무"
    return out

# 4분면 — 원국 보유도 × 인종 상태 (32_injong.md §5-2)
QUADRANT = {
    ("투간","활"):   "실질 발현 — 그대로 서술",
    ("투간","전"):   "기능 전환 — 있는데 쓰임새가 바뀐다",
    ("투간","장"):   "공회전 — 가지고 있으나 이 기간엔 굴러가지 않는다",
    ("지장간","활"): "점화 대기 — 운이 열어주는 영역",
    ("지장간","전"): "부분 작동 — 조건부로만",
    ("지장간","장"): "무효 — 서술하지 않는다",
    ("무","활"):     "⚠️ 허상 — 기회처럼 보이나 무근·고립일 수 있다 (errata #11)",
    ("무","전"):     "무효 — 서술하지 않는다",
    ("무","장"):     "무효 — 서술하지 않는다",
}

def injong_year(pillars, year, tz_hours=None, zone="Asia/Seoul"):
    """세운 + 월운 12달을 인종으로 일괄 전개. 한 해의 '어느 십성이 언제 켜지는가' 시간표."""
    day = pillars[2][0]
    zhis = [p[1] for p in pillars]
    sy = sewoon(year)
    rows = []
    for r in wolwoon_table(year, tz_hours, zone):
        z = r["month_zhi"]
        pr = injong_pairs(day, z)
        top = [g for g in GROUP_ORDER if pr[g]["슬롯"] == "최고조"]
        bot = [g for g in GROUP_ORDER if pr[g]["슬롯"] == "최저"]
        split = [g for g in GROUP_ORDER if pr[g]["슬롯"] == "갈림"]
        row = {"월": r["ganzhi"], "절입": f'{r["jie"]} {r["jie_enter"]}',
               "일간 운성": unseong(day, z),
               "최고조": top or ["—"], "최저": bot or ["—"], "갈림": split or ["—"],
               "세운 지지와의 관계": zhi_relations(sy[1], z) or ["없음"]}
        if z in GOJI_KEY:
            g = gaego(z, [sy[1]] + zhis)
            ii = ijung_ipmyo(day, z)
            row["사고지"] = {"개폐": g["판정"], "근거": g["근거"],
                           "이중 입묘": "·".join(ii) if ii else "없음(전환·관리 국면)"}
            note = gaego_hour_note(z, g["판정"]) if len(pillars) == 3 else None
            if note:
                row["사고지"]["시지 미상"] = note
        rows.append(row)
    return {
        "세운": f"{year}년 {sy} (입춘 기준)",
        "세운 인종": injong_report(day, sy[1], pillars=pillars, context=[sy[1]], label="세운"),
        "월운 12": rows,
        "⚠️": ("층위 비중은 세운 12 > 월운 5 (28_scoring.md §1). 월운 인종은 발현 시점 참고이지 "
              "사건 예언이 아니다. 사고지 4달은 강약이 아니라 개폐로 읽는다"),
        "⚠️ 개폐 판정 범위": (f"이 표의 사고지 개폐는 **세운 지지 + 원국 {len(pillars)}지**만 대조한다"
                         + ("(시지 미상 — 시지에 따라 개폐가 바뀌는 달은 그 달의 '시지 미상' 항목에 적었다). " if len(pillars) == 3 else ". ")
                         + "대운 지지는 포함되지 않으므로, 대운까지 반영하려면 "
                         "injong_report(day, zhi, pillars, context=[세운지지, 대운지지])로 직접 호출한다"),
    }

def injong_report(day_gan, zhi, pillars=None, context=None, label="운"):
    """인종 전개 1회분. pillars를 주면 원국 교차(4분면)까지 얹는다."""
    row = injong(day_gan, zhi)
    kind = "왕지" if zhi in "子午卯酉" else ("생지" if zhi in "寅申巳亥" else "사고지")
    out = {
        "대상": f"{label} 지지 {zhi} ({kind})",
        "기준": "음포태(陰胞胎) 인종 — 서술 전용. 통근·강약·점수에는 쓰지 않는다",
        "일간 운성": f"{day_gan} → {unseong(day_gan, zhi)}",
        "십성 인종": {s: row[s] for s in SIPSEONG_ORDER},
        "오행 5조": injong_pairs(day_gan, zhi),
    }
    if kind == "사고지":
        ctx = list(context or [])
        if pillars: ctx += [p[1] for p in pillars]
        out["개폐 판정"] = gaego(zhi, ctx) if ctx else {"판정": "대조 지지 미입력 — 판정 불가"}
        if pillars and len(pillars) == 3 and ctx:
            note = gaego_hour_note(zhi, out["개폐 판정"]["판정"])
            if note:
                out["개폐 판정"]["시지 미상"] = note
        ii = ijung_ipmyo(day_gan, zhi)
        out["이중 입묘"] = (f"{'·'.join(ii)} — 인종상 墓이면서 {zhi} 지장간. 이 달 개폐 판정의 주체"
                        if ii else f"{zhi}는 본기가 墓가 아니다(관대) — 이중 입묘 없음. 창고보다 전환·관리 국면")
        out["⚠️ 사고지 독법"] = ("사고지는 활(活)이 적은 대신 개폐 상태를 갖는 유일한 지지군이다. "
                            "'약한 달'이 아니라 '여닫는 달'로 읽는다")
    if pillars:
        hold = wongug_hold(pillars, day_gan)
        unk = len(pillars) == 3                        # 시주 미상 — 시간·시지에 있으면 보유도가 올라갈 수 있다
        out["원국 교차(4분면)"] = {
            s: f"{row[s]}({UNSEONG_STATE[row[s]]}) · 원국 {hold[s]}" + ("(연·월·일주 기준, 시주 미상)" if unk and hold[s] != "투간" else "")
               + f" → {QUADRANT[(hold[s], UNSEONG_STATE[row[s]])]}" + (" (시주에 있으면 달라진다)" if unk and hold[s] != "투간" else "")
            for s in SIPSEONG_ORDER}
    out["⚠️ 출력 규범"] = ("십성 10개를 나열하지 않는다. 오행 5조로 묶어 최고조 1조·최저 1조·갈림 조를 말하고, "
                        "4분면에서 '무효'로 떨어진 십성은 서술에서 제외한다. (32_injong.md §6)")
    return out

def relate_to_unse(pillars, unse_gz, label="운", gender=None):
    """운(대운·세운·월운·일운) 간지 하나를 원국에 대입한 관계·신살 전개."""
    labels = ["년","월","일","시"]
    gans = [p[0] for p in pillars]
    zhis = [p[1] for p in pillars]
    day, yz, dz = gans[2], zhis[0], zhis[2]
    ug, uz = unse_gz[0], unse_gz[1]
    out = {"대상": f"{label} {unse_gz}", "천간 십신": f"{ug}({sipsin(day, ug)})",
           "지지 본기 십신": f"{uz}(본기 {BONGI[uz]}→{sipsin(day, BONGI[uz])})"}
    out["12신살"] = {
        f"년지 {yz} 기준": sibisinsal(yz, uz),
        f"일지 {dz} 기준": sibisinsal(dz, uz)}
    out["일간 십이운성"] = f"음포태 {unseong(day, uz)} / 양포태 {unseong(day, uz, 'yang')}"
    out["십성 인종"] = injong_report(day, uz, pillars=pillars, context=[uz], label=label)
    gr = {f"{labels[i]}간 {gans[i]}": cheongan_relations(gans[i], ug) for i in range(len(pillars))}
    out["원국과의 천간 관계"] = {k: v for k, v in gr.items() if v} or {"—": ["없음"]}
    hit = sangsin_unse(pillars, ug, label)
    if hit: out["상신에 미치는 작용"] = hit
    out["물상 쌍"] = mulsang_pairs([("일간", day), (label, ug)])
    rel = {}
    for i in range(len(pillars)):
        r = zhi_relations(zhis[i], uz)
        if r: rel[f"{labels[i]}지 {zhis[i]}"] = r
    out["원국과의 지지 관계"] = rel or {"—": ["직접 관계 없음"]}
    combos = combo_relations([(f"{labels[i]}지", zhis[i]) for i in range(len(pillars))] + [(label, unse_gz)])
    done = [c for c in combos["완성"] if isinstance(c, dict) and c["성립"] == "운에서 완성"]
    out["3자 조합 완성"] = done or ["없음"]
    split, clauses = mulsang_split(pillars, unse_gz), johu_clauses(pillars, unse_gz)
    if split: out["물상 갈림"] = split
    if clauses: out["운이 채운 조후 조건문"] = clauses
    out["유파 대조"] = yupa_contrast(pillars, unse_gz, gender)
    for g, name in JOGAK_GROUPS.items():
        rows = jogak_group(g, pillars, unse_gz, gender)
        if rows: out[name] = rows
    out["영역"] = " / ".join(["년지=총운", "월지=직장·소속", "일지=배우자·친밀", "시지=자식·후배·결과물"][:len(pillars)])
    gm = gongmang(pillars[2])
    if uz in gm: out["공망"] = f"{uz}는 일주 기준 공망지 — 학파 이견 병기 필요"
    return out

def combo_report(pillars, spec):
    """--combo: 원국 8자 + 운 간지 여러 개(대운·세운·월운·일운 등)의 3자 조합·천간 합충 일괄 판정.
    spec 예: '대운:辛未,세운:丙午,월운:庚寅' (라벨 생략 시 운1·운2… — 직접 준 라벨과 겹치지 않게 매긴다)"""
    labels = ["년","월","일","시"]
    natal = set(ORIGIN_ZHI) | {f"{l}{k}" for l in labels for k in ("간", "주")}
    parts = [p.strip().partition(":") for p in spec.split(",")]
    given = {lab.strip() for lab, sep, _ in parts if sep}
    unse, n = [], 0
    for lab, sep, gz in parts:
        part = lab + sep + gz
        if sep:
            lab, gz = lab.strip(), gz.strip()
        else:
            n += 1
            while f"운{n}" in given: n += 1
            lab, gz = f"운{n}", lab.strip()
        if not valid_ganzhi(gz):
            raise ValueError(f"--combo 간지 형식 오류: {part!r} — 60갑자 간지여야 한다 (예: 대운:辛未)")
        if not lab or lab in natal:
            raise ValueError(f"--combo 라벨 오류: {part!r} — 원국 라벨({'·'.join(ORIGIN_ZHI)} 등)은 운 항목에 쓸 수 없다 (예: 대운:辛未)")
        if lab in (l for l, _ in unse):
            raise ValueError(f"--combo 라벨 중복: {lab!r} — 항목마다 다른 라벨을 줄 것 (예: 세운:丙午,월운:庚寅)")
        unse.append((lab, gz))
    labels = labels[:len(pillars)]                    # 시각 모름이면 시주 없이
    stems = ([(f"{l}간", pillars[i][0]) for i, l in enumerate(labels)] +
             [(f"{l} 천간", gz[0]) for l, gz in unse])
    zh = [(f"{l}지", pillars[i]) for i, l in enumerate(labels)] + unse
    return {
        "대상": " / ".join([f"{l}주 {pillars[i]}" for i, l in enumerate(labels)] + [f"{l} {gz}" for l, gz in unse]),
        "천간 합충(운 개입분)": stem_relations(stems, only_with={f"{l} 천간" for l, _ in unse}) or {"—": ["없음"]},
        "지지 3자 조합": combo_relations(zh),
        "⚠️": "3자 조합은 '성립 여부'까지다. 합화(化) 성립은 월령·투간 조건을 22번 §2로 따로 판정한다",
    }

def _unse_line(pillars, layers):
    """운 층위 [(라벨, 간지), ...] 가운데 마지막 것을 원국·앞 층위에 대입한 한 줄 요약.
    그 층위가 오기 전에 이미 선 삼합·방합·삼형은 '이미 섬'으로 적는다 — 같은 글자가 겹친 것이지 새로 완성된 것이 아니다 (errata #56)."""
    labels = ["년", "월", "일", "시"][:len(pillars)]
    day = pillars[2][0]
    lab, gz = layers[-1]
    rep = combo_report(pillars, ",".join(f"{l}:{g}" for l, g in layers))
    stems = {k: v for k, v in rep["천간 합충(운 개입분)"].items() if f"{lab} 천간" in k}
    zrel = {}
    for src, z in [(f"{l}지 {pillars[i][1]}", pillars[i][1]) for i, l in enumerate(labels)] + \
                  [(f"{l} {g[1]}", g[1]) for l, g in layers[:-1]]:
        r = zhi_relations(z, gz[1])
        if r: zrel[src] = r
    before = combo_relations([(f"{l}지", pillars[i]) for i, l in enumerate(labels)] + list(layers[:-1]))
    stood = {c["조합"] for c in before["완성"] if isinstance(c, dict)}
    done = [f'{c["조합"]} — ' + "·".join(f"{k}({v})" for k, v in c["구성"].items())
            + (" [이미 섬 — 겹침]" if c["조합"] in stood else "")
            for c in rep["지지 3자 조합"]["완성"]
            if isinstance(c, dict) and c["성립"] == "운에서 완성" and any(lab in v.split("·") for v in c["구성"].values())]
    row = {"간지": gz, "십신": f"{gz[0]} {sipsin(day, gz[0])} / {gz[1]} 본기 {sipsin(day, BONGI[gz[1]])}",
           "일간 운성": unseong(day, gz[1]),
           "천간 합충": stems or "없음", "지지 관계": zrel or "없음", "3자 완성": done or "없음"}
    hit = sangsin_unse(pillars, gz[0], lab)
    if hit: row["상신"] = hit
    if gz[1] in gongmang(pillars[2]): row["공망"] = "일주 기준"
    return row

def combo_year(pillars, year, daewoon_gz=None, tz_hours=None, zone="Asia/Seoul"):
    """--combo-year: 세운 + 월운 12달을 원국(+대운)에 한 번에 대입한 요약표.
    달마다 --relate·--combo를 따로 돌리지 않도록 운이 끼어든 관계만 한 줄씩 낸다(원국 분석은 싣지 않는다)."""
    sy = sewoon(year)
    base = [("대운", daewoon_gz)] if daewoon_gz else []
    months = []
    for r in wolwoon_table(year, tz_hours, zone):
        row = {"절입": f'{r["jie"]} {r["jie_enter"]}'}
        row.update(_unse_line(pillars, base + [("세운", sy), ("월운", r["ganzhi"])]))
        months.append(row)
    out = {"대상": " / ".join(pillars) + (f" · 대운 {daewoon_gz}" if daewoon_gz else " · 대운 미지정"),
           "세운": dict({"연도": f"{year}년 (입춘 기준)"}, **_unse_line(pillars, base + [("세운", sy)])),
           "월운 12": months,
           "⚠️": "관계의 '성립 여부'까지다 — 길흉은 용신·기신으로 따로 판정하고, 합화(化)는 22번 §2로 본다. "
                 "달 하나를 자세히 보려면 --relate·--combo를 쓴다"}
    if daewoon_gz:
        out["대운"] = _unse_line(pillars, [("대운", daewoon_gz)])
    return out

DAYS_MAX = 62                                             # --day 구간 상한 (두 달)
WEEKDAY = "월화수목금토일"

def parse_day_spec(spec, today=None):
    """--day 값 → (첫날, 끝날). '오늘'·'2026-12-24'·'오늘:+13'·'2026-12-24:2027-01-04'.
    '오늘'은 실행 서버의 날짜가 아니라 한국 날짜다 (서버가 UTC면 한국 아침이 전날로 나온다)."""
    today = today or datetime.now(timezone(timedelta(hours=9))).date()
    def one(x, first=None):
        x = x.strip()
        if x in ("오늘", "today"): return today
        if x in ("내일", "tomorrow"): return today + timedelta(days=1)
        if first and re.fullmatch(r"\+\d{1,3}", x): return first + timedelta(days=int(x))
        try:
            return datetime.strptime(x, "%Y-%m-%d").date()
        except ValueError:
            sys.exit(f"--day 형식 오류: {spec!r} (예: 오늘, 2026-12-24, 오늘:+13, 2026-12-24:2027-01-04)")
    head, sep, tail = spec.partition(":")
    d0 = one(head)
    d1 = one(tail, d0) if sep else d0
    if not (YEAR_MIN <= d0.year and d1.year <= YEAR_MAX):
        sys.exit(f"--day 연도는 {YEAR_MIN}~{YEAR_MAX}년")
    if not 0 <= (d1 - d0).days < DAYS_MAX:
        sys.exit(f"--day 구간은 앞날부터 뒷날까지 최대 {DAYS_MAX}일이다: {spec!r}")
    return d0, d1

def daewoon_on(dw, d):
    """daewoon() 출력에서 날짜 d의 대운 간지. 첫 대운 전이면 None. 교체일은 start_date에서 10년씩 더한 값(하루 안쪽 오차)."""
    start = datetime.strptime(dw["start_date"], "%Y-%m-%d")
    n = math.floor((datetime(d.year, d.month, d.day) - start).total_seconds() / 86400 / 3652.425)
    return dw["list"][n]["ganzhi"] if 0 <= n < len(dw["list"]) else None

def _day_signs(pillars, gz, yongsin=None):
    """일진 하나의 신호 이름표 — 28번 §5·33번 §4에서 쓰는 것만. 길흉이 아니라 '무엇이 걸렸나'다.
    도화·역마·화개는 년지·일지 두 기준을 모두 본다 (한쪽만 보면 빠진다, errata #56)."""
    g, z = gz
    day, yz, mz, dz = pillars[2][0], pillars[0][1], pillars[1][1], pillars[2][1]
    out = []
    for r in cheongan_relations(day, g):
        out.append("일간" + r)
    for lab, base in (("월지", mz), ("일지", dz)):
        r = zhi_relations(base, z)
        if "충" in r: out.append(f"{lab} 충" + ("(충개고)" if base in "辰戌丑未" else ""))
        if "육합" in r: out.append(f"{lab} 육합")
    for nm, label in (("년살", "도화"), ("역마살", "역마"), ("화개살", "화개")):
        by = [b for b, base in (("년지", yz), ("일지", dz)) if sibisinsal(base, z) == nm]
        if by: out.append(f"{label}({'·'.join(by)} 기준)")
    if z in CHEONEUL[day]: out.append("천을귀인")
    if z == MUNCHANG[day]: out.append("문창")
    if z in gongmang(pillars[2]): out.append("공망")
    if yongsin:
        hit = [f"천간 {g}"] * (OHENG[g] in yongsin) + [f"지지 {z}"] * (OHENG_Z[z] in yongsin)
        if hit: out.append("용신 오행: " + "·".join(hit))
    return out

def day_report(pillars, d0, d1, daewoon_of, yongsin=None, tz_hours=None, zone="Asia/Seoul", longitude=126.978):
    """--day: 날짜(또는 구간)의 일진을 대운·세운·월운 위에 얹은 표. 간지·요일·절입·층위를 한 번에 고정한다.
    daewoon_of: 날짜 → 대운 간지 또는 None."""
    days = []
    segs = {}
    for n in range((d1 - d0).days + 1):
        d = d0 + timedelta(days=n)
        noon = datetime(d.year, d.month, d.day, 12)
        t = resolve_time(noon, zone=zone, tz=tz_hours, longitude=longitude)
        gz = day_pillar(noon)
        info = month_pillar_info(t["utc"])                # 그날 정오의 월운 — 절입일이면 아래에 시각을 따로 적는다
        sy = year_pillar(info["jie_year"])
        wol = month_gan(sy[0], info["month_zhi"]) + info["month_zhi"]
        dg = daewoon_of(d)
        layers = ([("대운", dg)] if dg else []) + [("세운", sy), ("월운", wol), ("일운", gz)]
        show = lambda u: jie_display(utc_to_wall(u, zone, tz_hours))
        key = f"{wol}월"
        segs.setdefault(key, {"세운": sy, "대운": dg or "미지정", "기간":
            f"{info['prev_jie_name']} {show(info['prev_jie_utc']):%Y-%m-%d %H:%M} ~ {info['next_jie_name']} {show(info['next_jie_utc']):%Y-%m-%d %H:%M}"})
        row = {"날짜": f"{d:%Y-%m-%d}({WEEKDAY[d.weekday()]})", "월운": wol}
        for u, nm in ((info["prev_jie_utc"], info["prev_jie_name"]), (info["next_jie_utc"], info["next_jie_name"])):
            if show(u).date() == d:
                row["절입"] = f"{show(u):%H:%M} {nm} — 이 시각에 월운이 바뀐다" + ("(세운도)" if nm == "입춘" else "") + f". 이 줄은 정오의 {wol}월 기준"
        if dg != segs[key]["대운"] and dg:
            row["대운"] = f"{dg} (이 구간 안에서 대운이 바뀐다)"
        line = {k: v for k, v in _unse_line(pillars, layers).items() if v != "없음" and k != "공망"}
        row.update(line)
        sig = _day_signs(pillars, gz, yongsin)
        if sig: row["신호"] = sig
        days.append(row)
    out = {"대상": " / ".join(pillars), "배경": segs, "일진": days}
    if d0 == d1:                                          # 하루면 시진 12칸까지
        corr = t["corr_min"]
        base = datetime(d0.year, d0.month, d0.day)
        hours = []
        for i in range(12):
            st = base + timedelta(minutes=i * 120 - 59 - corr + t["dst_min"])
            hz = hour_pillar(gz[0], base + timedelta(minutes=i * 120 + 1))[0]
            hours.append(f"{st:%H:%M}~{st + timedelta(minutes=119):%H:%M} {hz} {sipsin(pillars[2][0], hz[0])}/{sipsin(pillars[2][0], BONGI[hz[1]])}")
        out["시진"] = hours
        s0 = base + timedelta(minutes=-59 - corr + t["dst_min"])
        out["일진 경계"] = f"{s0:%m-%d %H:%M} ~ {s0 + timedelta(minutes=1439):%m-%d %H:%M} (자시 정설, 경도 보정 {corr:+d}분)"
    out["⚠️"] = ("성립한 관계와 신호까지다 — 길흉·등급은 용신·기신으로 따로 정하고, 한 구간의 모든 날에 같은 기준을 쓴다. "
                "출력 형식은 31번 §7-4(하루)·§7-5(날 고르기)")
    return out

# ═══════════════════════ 9. 인연 층위 (references/33) ═══════════════════════
# ⚠️ 저장소에서 근거가 가장 얇은 층위다. 축별 등급을 반드시 병기한다. (33_inyeon.md §1)
# ⚠️ 길흉 점수가 아니다. 28_scoring.md 점수 모델과 무관하며 어떤 축에도 합산하지 않는다.
# ⚠️ 사람을 판정·배제하는 용도로 쓰지 않는다. 상대 명조 없이 단정하지 않는다.

# 33번 §4-1 ⓑ·§3-1의 목록 — 격각·복음은 22번 §6-3의 뉘앙스 층위라 세지 않는다
_NEG_REL = {"충","형","자형","파","지지육해","원진","귀문"}
_POS_REL = {"육합","반합(왕지 포함)","반합(왕지 미포함)","방합 일부(2자)"}


def _neg_count(rels):
    """한 지지 쌍의 부정 관계 수. 원진·귀문이 겹치는 짝은 같은 사실이라 한 번만 센다 (22번 §6-3)."""
    n = sum(1 for r in rels if r in _NEG_REL)
    return n - 1 if "원진" in rels and "귀문" in rels else n

# 土 용신의 역할별 습토·조토 유효성 (33_inyeon.md §6-2, 25_byeongyak.md)
TO_ROLE = {
    "생금": {"辰丑": "◎", "戌未": "△ 조토불생금 — 金을 생하는 역할로는 약하다"},
    "제수": {"戌未": "◎", "辰丑": "△ 습토 — 水를 막는 제방이 되지 못한다(辰은 水庫)"},
    "회화": {"辰丑": "◎", "戌未": "△ 조토 — 火를 거두지 못하고 조열을 더한다"},
}

def baeuja_gung(pillars):
    """배우자궁(일지) 구조. 등급 B — 궁위론."""
    labels = ["년","월","일","시"]
    zhis = [p[1] for p in pillars]
    day, dz = pillars[2][0], zhis[2]
    inner = {}
    for i in [0, 1, 3][:len(zhis) - 1]:
        r = zhi_relations(zhis[i], dz)
        if r: inner[f"{labels[i]}지 {zhis[i]}"] = r
    return {
        "배우자궁": f"일지 {dz} — 본기 {BONGI[dz]}({sipsin(day, BONGI[dz])})",
        "지장간": {c: sipsin(day, c) for c in JANGGAN[dz]},
        "원국 내 간섭": inner or {"—": ["없음"]},
        "간섭 강도": f"부정 관계 {sum(_neg_count(v) for v in inner.values())}건"
                    + (" (시지 미상 — 일지 옆 시지와의 관계는 빠졌다)" if len(zhis) == 3 else ""),
        "⚠️": "배우자궁은 등급 B(궁위론)다. 재성=배우자 매핑은 고전의 전제이며 궁위·용신 축과 함께 읽는다",
    }

def inyeon_fit(pillars, yongsin_oheng=None, to_role=None):
    """상대 지지 후보 12개의 정합도. yongsin_oheng은 격국·조후로 **먼저 확정한** 실질 용신 오행 리스트.
    to_role: 土가 용신일 때 그 역할 — '생금'·'제수'·'회화'. 습토·조토의 유효성이 역할에 따라 뒤집힌다.
    ⚠️ 스크립트는 용신을 판정하지 않는다. 판정은 SKILL.md Step 3-5~7에서 하고 그 결과를 넘긴다."""
    labels = ["년","월","일","시"]
    zhis = [p[1] for p in pillars]
    dz = zhis[2]
    ys = set(yongsin_oheng or [])
    out = {}
    for z in ZHI:
        rel = {}
        for i in range(len(zhis)):
            r = zhi_relations(zhis[i], z)
            if r: rel[f"{labels[i]}지{zhis[i]}"] = r
        neg = sum(_neg_count(v) for v in rel.values())
        pos = sum(1 for v in rel.values() for r in v if r in _POS_REL)
        ilji = zhi_relations(dz, z) or []
        oh = OHENG_Z[z]
        if not ys:                       yd = "미판정"
        elif oh == "土" and "土" in ys:
            grp = "辰丑" if z in "辰丑" else "戌未"
            yd = (TO_ROLE[to_role][grp] if to_role in TO_ROLE else
                  "판정 보류 — 土의 역할(--yongsin-role 생금|제수|회화)을 지정할 것. "
                  "생금·회화면 辰丑 ◎/戌未 △, 제수면 戌未 ◎/辰丑 △")
        elif oh in ys:                   yd = "◎"
        else:                            yd = "—"
        row = {"오행": oh, "용신 방향": yd,
               "일지와": ilji or ["—"], "원국 관계": rel or {"—": ["없음"]},
               "긍정 관계": pos, "부정 관계": neg}
        if z in "辰丑":
            row["비고"] = "습토 — 金을 생하고 火를 거둔다. 水를 막는 힘은 약하다(辰은 水庫)"
        elif z == "戌":
            row["비고"] = "조토 — 金을 생하는 힘은 약하다(조토불생금). 金의 통근은 戌 중 辛으로 성립. 水를 막는 제방으로는 유효"
        elif z == "未":
            row["비고"] = "조토 — 金 장간이 없어 金의 통근처가 아니다. 水를 막는 제방으로는 유효"
        out[z] = row
    out["⚠️ 읽는 법"] = ("지지 한 글자는 여덟 중 하나다. 이 표로 사람을 거르지 않는다. "
                     "상대의 격국·용신·대운이 한 글자를 얼마든지 뒤집는다")
    return out

def _inyeon_signals(day_gan, gz, zhis):
    """한 간지(세운·대운)의 인연 층위 신호 — ⓐ 일간합 · ⓑ 배우자궁 · ⓒ 재성 세 가지를 하나씩 센다 (33번 §4-1).
    한 자리(일지)의 관계 여럿, 재성 슬롯과 운 천간 재성은 각각 한 신호로 묶는다. 길흉이 아니라 '발동 여부'다."""
    g, z = gz[0], gz[1]
    dz = zhis[2]
    sig = []
    if frozenset((day_gan, g)) in CHEONGAN_HAP:
        sig.append(f"일간 천간합({day_gan}{g}합) — 일간이 직접 묶인다. 길흉은 화신·방어간으로 따로 판정")
    rel = [r for r in (zhi_relations(dz, z) or []) if r in _POS_REL or r in _NEG_REL]
    if rel:
        sig.append(f"배우자궁 {'·'.join(rel)}")
    pr = injong_pairs(day_gan, z)
    jae = []
    if pr["재성"]["슬롯"] in ("최고조","갈림"):
        jae.append(f"재성 {pr['재성']['슬롯']}({'·'.join(pr['재성']['십성'].values())})")
    if sipsin(day_gan, g) in ("편재","정재"):
        jae.append(f"운 천간이 재성({sipsin(day_gan, g)})")
    if jae:
        sig.append(" · ".join(jae))
    return sig

def _inyeon_capacity(day_gan, z):
    """감당력(受容) — 들어온 것을 받을 수 있는 상태인가. 일간 운성 + 비겁·인성 조."""
    u = unseong(day_gan, z)
    st = UNSEONG_STATE[u]
    pr = injong_pairs(day_gan, z)
    bi, inn = pr["비겁"]["슬롯"], pr["인성"]["슬롯"]
    score = {"활": 2, "전": 0, "장": -2}[st] + {"최고조": 2, "관리": 1, "갈림": 1, "전환": 0, "창고": -1, "최저": -2}.get(bi, 0)
    lvl = "상" if score >= 3 else ("중" if score >= 0 else "하")
    return {"일간 운성": f"{u}({st})", "비겁조": bi, "인성조": inn, "감당력": lvl}

def _inyeon_activity(day_gan, z, year_zhi):
    """활동(活動) 축 — 친밀·활동 층위. (33_inyeon.md §5)
    ⚠️ 이 문서에서 등급이 가장 낮은 축이다. §4의 발동·수용과 합산하지 않는다.
    ⚠️ 빈도·성향·능력을 판정하지 않는다. 명리에 그 판정 근거가 없다."""
    pr = injong_pairs(day_gan, z)
    sik = pr["식상"]["슬롯"]
    u = unseong(day_gan, z)
    sig = []
    if sik == "최고조": sig.append(("A", f"식상 최고조({'·'.join(pr['식상']['십성'].values())}) — 욕구·표출 축"))
    elif sik == "갈림": sig.append(("A", "식상 갈림 — 음양이 나뉜다"))
    if z in "子午卯酉":
        nm = sibisinsal(year_zhi, z)
        if nm == "년살": sig.append(("B", f"진도화(년살) — 년지 {year_zhi} 삼합국 기준"))
        else:            sig.append(("A~B", f"왕지 도화({z}) — 12신살로는 {nm}"))
    if u == "목욕":
        sig.append(("A운성/C해석", "일간 목욕 — ⚠️ 정본표는 '씻고 꾸밈·치장·변덕(패지)'로 정의한다. "
                                  "성적 함의는 민간 확장이며 단독 근거로 쓰지 않는다 (33_inyeon.md §5-2)"))
    if z == HONGYEOM[day_gan]:
        sig.append(("C~D", "홍염 — ⚠️ 등급 C~D. 단독 문장으로 쓰지 않는다"))
    if UNSEONG_STATE[u] == "활":
        sig.append(("A", f"일간 {u}(활) — 체력이 받쳐준다"))
    # 33번 §5-4: 강 = ⓐ 식상 최고조 + (ⓑ 왕지 도화 또는 ⓒ 일간 활) · 중 = 둘 중 하나 · 약 = 없음.
    # 식상 갈림·목욕·홍염은 참고 신호로만 적고 등급에 넣지 않는다 (§5-2 목욕은 보조, 홍염은 단독 금지)
    a = sik == "최고조"
    bc = z in "子午卯酉" or UNSEONG_STATE[u] == "활"
    lvl = "강" if (a and bc) else ("중" if (a or bc) else "약")
    return {"활동": lvl, "신호": [f"[{gr}] {t}" for gr, t in sig] or ["없음"],
            "⚠️": ("활동 강 ≠ 좋은 해가 아니다. 식상 최고조는 설기(洩氣)이기도 하다. "
                  "일간이 약하거나 재다신약인 명조에서는 소모가 커지는 구간일 수 있으므로 "
                  "수용 축과 **반드시 함께** 읽는다 (25_byeongyak.md ③)")}

def inyeon_scan(pillars, y0, y1, daewoon=None, activity=False):
    """연도별 인연 층위 스캔 — 발동(發動) × 수용(受容), 선택적으로 활동(活動).
    daewoon : 그 구간의 대운 간지(예: "辛未"). 주면 대운 층위 신호를 **별도로** 붙인다.
    activity: True면 친밀·활동 축(33_inyeon.md §5)을 **별도 축으로** 붙인다. 합산하지 않는다.
    ⚠️ 사건 예측이 아니라 압력의 방향 지도다. 축도 층위도 합치지 않는다."""
    day = pillars[2][0]
    zhis = [p[1] for p in pillars]
    rows = []
    for y in range(y0, y1 + 1):
        gz = sewoon(y)
        sig = _inyeon_signals(day, gz, zhis)
        cap = _inyeon_capacity(day, gz[1])
        rel = {}
        for i, lab in enumerate(["년","월","일","시"][:len(zhis)]):
            r = zhi_relations(zhis[i], gz[1])
            if r: rel[f"{lab}지{zhis[i]}"] = r
        pull = "강" if len(sig) >= 3 else ("중" if len(sig) == 2 else ("약" if sig else "무"))
        row = {"년": y, "세운": gz, "발동": pull, "신호": sig or ["없음"], "수용": cap, "원국 관계": rel or {"—": ["없음"]}}
        if activity: row["활동"] = _inyeon_activity(day, gz[1], zhis[0])
        rows.append(row)
    out = {}
    if daewoon:
        out["대운 층위"] = {
            "대운": daewoon,
            "신호": _inyeon_signals(day, daewoon, zhis) or ["없음"],
            "수용": _inyeon_capacity(day, daewoon[1]),
            "⚠️": ("대운은 세운보다 무겁다(28_scoring.md §1 — 대운 25 vs 세운 12). "
                  "세운 층위와 합산하지 말고, 대운을 배경으로 깔고 세운을 읽는다"),
        }
    out.update({
        "대상": f"{y0}~{y1} 세운 스캔 (입춘 기준)",
        "축": ("발동(發動) = 배우자궁·일간합·재성이 움직이는가 — **끌림의 질이 아니라 움직임의 크기다**. 충·형·원진도 발동으로 센다 / 수용(受容) = 그 움직임을 받을 일간 상태"),
        "연도": rows,
        "⚠️ 필수 고지": ("① 발동과 수용은 다른 축이다. 합산하지 않는다 "
                    "② 발동이 강한 해가 좋은 해라는 뜻이 아니다 — 자리가 크게 움직인다는 뜻이다. 충·형으로 움직이는 것도 발동이다 "
                    "③ 표는 움직임의 크기다. 만남·이별 시나리오는 이 신호(배우자궁·배우자성의 충·합)를 근거로 통변에서 단정해 그린다(SKILL 공통 규칙 #54) "
                    "④ 28_scoring.md 점수 모델과 무관하며 어떤 축에도 합산하지 않는다 "
                    "⑤ 대운 간지를 주지 않으면 이 표는 **세운 층위만** 본 것이다. "
                    "대운 천간이 일간과 합하는 구간은 10년 내내 그 신호가 깔리므로 반드시 함께 확인한다"),
    })
    if activity:
        out["⚠️ 활동 축"] = ("활동(活動)은 '맺어지는가'가 아니라 '그쪽 에너지가 활발한가'라는 별개 질문이다. "
                         "발동·수용과 합산하지 않는다. 이 문서에서 등급이 가장 낮은 축이며, "
                         "C~D 항목(홍염·음란지합)은 단독 문장으로 쓰지 않는다. "
                         "명리는 빈도·성향·능력을 판정하지 않는다 (33_inyeon.md §5-5)")
    return out

OHENG_KO = {"목": "木", "화": "火", "토": "土", "금": "金", "수": "水"}

def _parse_yongsin(spec):
    """'水,土' / '水土' / '수,토' → ['水','土']. 오행이 아닌 글자가 있으면 오류."""
    items = [OHENG_KO.get(c, c) for c in re.sub(r"[\s,，·/]", "", spec)]
    if not items or any(c not in "木火土金水" for c in items):
        sys.exit(f"--yongsin 형식 오류: {spec!r} — 오행 글자(木火土金水 또는 목화토금수)를 쉼표로 (예: 水,土)")
    return list(dict.fromkeys(items))

def _inyeon_cli(a, ps):
    out = {}
    for opt, val, need in [("--yongsin", a.yongsin, a.inyeon), ("--yongsin-role", a.yongsin_role, a.inyeon),
                           ("--inyeon-daewoon", a.inyeon_daewoon, a.inyeon_scan),
                           ("--inyeon-activity", a.inyeon_activity, a.inyeon_scan)]:
        if val and not need:
            sys.exit(f"{opt} 옵션은 {'--inyeon' if opt.startswith('--yongsin') else '--inyeon-scan'}과 함께 쓴다")
    ys = _parse_yongsin(a.yongsin) if a.yongsin else None
    if a.yongsin_role and "土" not in (ys or []):
        sys.exit("--yongsin-role은 용신에 土가 있을 때만 쓴다 (예: --yongsin 水,土 --yongsin-role 생금)")
    if a.inyeon:
        out["배우자궁"] = baeuja_gung(ps)
        out["상대 지지 정합도"] = inyeon_fit(ps, ys, a.yongsin_role)
    if a.inyeon_scan:
        m = re.fullmatch(r"\s*(\d{4})\s*:\s*(\d{4})\s*", a.inyeon_scan)
        if not m or int(m.group(1)) > int(m.group(2)):
            sys.exit(f"--inyeon-scan 형식 오류: {a.inyeon_scan!r} — 시작:끝 연도 (예: 2026:2036)")
        y0, y1 = int(m.group(1)), int(m.group(2))
        if not (YEAR_MIN <= y0 and y1 <= YEAR_MAX):
            sys.exit(f"--inyeon-scan 연도는 {YEAR_MIN}~{YEAR_MAX}년")
        out["인연 스캔"] = inyeon_scan(ps, y0, y1, a.inyeon_daewoon, a.inyeon_activity)
    return out

# ═══════════════════════ 10. 출력 정리·표 내보내기 ═══════════════════════

BRIEF_DROP = {"십신 인종(음포태)"}

def brief(obj):
    """--brief: '⚠️' 규범 문장과 대형 참고표를 걷어낸다. 규범은 문서(references)에 있다."""
    if isinstance(obj, dict):
        return {k: brief(v) for k, v in obj.items()
                if not str(k).startswith("⚠️") and k not in BRIEF_DROP and v is not None}
    if isinstance(obj, list):
        return [brief(v) for v in obj]
    return obj

def _pairs(s):
    return sorted("".join(sorted(p, key=lambda c: (ZHI + GAN).index(c))) for p in s)

def export_tables():
    """JS 엔진·문서 일치 검사가 쓰는 표 묶음. scripts/build_web_tables.py, scripts/check_consistency.py 참조."""
    return {
        "GAN": GAN, "ZHI": ZHI,
        "OG": [OHENG[g] for g in GAN], "OZ": [OHENG_Z[z] for z in ZHI],
        "JANGGAN": dict(JANGGAN_SCHOOLS[JANGGAN_DEFAULT]),
        "JANGGAN_SCHOOLS": JANGGAN_SCHOOLS,
        "SHENG": SHENG, "KE": KE, "MONTH_ZHI": MONTH_ZHI, "JIE": JIE_NAMES,
        "ROK": ROK, "YANGIN": YANGIN,
        "SAMHAP": list(SAMHAP), "MYO": _MYO, "KU_OHENG": KU_OHENG, "SINSAL12": SINSAL12,
        "UNSEONG": UNSEONG12, "JANGSAENG": _JANGSAENG,
        "CHEONGAN_HAP": {"".join(sorted(p, key=GAN.index)): oh for p, oh in CHEONGAN_HAP.items()},
        "CHEONGAN_CHUNG": _pairs(CHEONGAN_CHUNG),
        "YUKHAP": _pairs(YUKHAP), "CHUNG": _pairs(CHUNG), "PA": _pairs(PA), "HAE": _pairs(HAE),
        "WONJIN": _pairs(WONJIN), "GWIMUN": _pairs(GWIMUN), "HYEONG": _pairs(HYEONG_PAIRS),
        "JAHYEONG": "".join(sorted(JAHYEONG, key=ZHI.index)), "BANGHAP": BANGHAP,
        "SAMHYEONG": list(SAMHYEONG),
        "MUNCHANG": MUNCHANG, "GEUMYEO": GEUMYEO, "HONGYEOM": HONGYEOM, "CHEONEUL": CHEONEUL,
        "BAEKHO": sorted(BAEKHO, key=lambda gz: (GAN.index(gz[0]), ZHI.index(gz[1]))),
        "GWAEGANG": sorted(GWAEGANG, key=lambda gz: (GAN.index(gz[0]), ZHI.index(gz[1]))),
        "SAMJAE": SAMJAE,
        "SIPSEONG_GROUP": SIPSEONG_GROUP, "GROUP_ORDER": GROUP_ORDER,
        "GYEOK_NAME": GYEOK_NAME, "GYEOK_GROUP": GYEOK_GROUP,
        "UNSEONG_STATE": UNSEONG_STATE,
        "SLOT_PAIR": {"·".join(sorted(p)): name for p, name in SLOT_PAIR.items()},
        "QUADRANT": {hold + st: v.split(" — ")[0].replace("⚠️ ", "") for (hold, st), v in QUADRANT.items()},   # 웹은 이름만 쓴다
        "GOJI_KEY": {z: "".join(k) for z, k in GOJI_KEY.items()}, "GOJI_CHUNG": GOJI_CHUNG,
    }

# ═══════════════════════ 11. CLI ═══════════════════════

def valid_ganzhi(gz):
    """60갑자에 있는 간지인가 (천간·지지 음양이 같아야 한다)."""
    return len(gz) == 2 and gz[0] in GAN and gz[1] in ZHI and GAN.index(gz[0]) % 2 == ZHI.index(gz[1]) % 2

def _parse_pillars(s):
    ps = s.split()
    if not (len(ps) in (3, 4) and all(valid_ganzhi(p) for p in ps)):
        sys.exit(f"사주 형식 오류: {s!r} — 60갑자 간지 4개, 시각을 모르면 연·월·일 3개 (예: \"己卯 乙亥 辛巳 戊戌\", \"己卯 乙亥 辛巳\")")
    return ps

PILLARS3_NOTE = ("ℹ️ 시주 없이 3기둥으로 분석했다 — 격 후보(시간 투출·시지 회국)·오행 분포·통근·천간 관계·원국 지지 관계·"
                 "신살(양인·공망 등)·개폐 판정·원국 보유도·궁 간섭은 시주에 따라 달라질 수 있다")

def _pillars_warnings(ps):
    """직접 입력한 사주가 월두법·시두법과 맞는지. 시간은 야자시설(익일 일간 시두)도 허용한다."""
    w = []
    if month_gan(ps[0][0], ps[1][1]) != ps[1][0]:
        w.append(f"⚠️ 월주 {ps[1]} — {ps[0][0]}년의 월두법과 맞지 않는다({ps[0][0]}년 {ps[1][1]}월 = {month_gan(ps[0][0], ps[1][1])}{ps[1][1]}). 입력을 확인할 것 (원전 명조에도 전사 오류가 있다)")
    if len(ps) == 3:
        w.append(PILLARS3_NOTE)
        return w
    nxt = GAN[(GAN.index(ps[2][0]) + 1) % 10]
    ok = {hour_pillar(ps[2][0], datetime(2000, 1, 1, h, 30))[0] for h in range(24)}
    if ps[3] not in ok and not (ps[3][1] == "子" and ps[3] == hour_pillar(nxt, datetime(2000, 1, 1, 0, 30))[0]):
        w.append(f"⚠️ 시주 {ps[3]} — {ps[2][0]}일의 시두법과 맞지 않는다. 입력을 확인할 것 (원전 명조에도 전사 오류가 있다)")
    return w

def _check_place(place):
    place = place or DEFAULT_PLACE
    if place not in PLACES:
        sys.exit(f"--place {place!r}는 표에 없다. --longitude로 경도를 직접 줄 것. 가능: {' '.join(PLACES)}")
    return place

def _check_zone(zone):
    if ZoneInfo is not None:
        try:
            ZoneInfo(zone)
        except (ValueError, KeyError, OSError):      # ZoneInfoNotFoundError는 KeyError 계열
            sys.exit(f"--zone {zone!r}는 IANA 시간대가 아니다 (예: Asia/Seoul, America/New_York)")
    return zone

def _hm(x):
    return f"{x // 60:02d}:{x % 60:02d}"

def unknown_time_scan(day0, zone="Asia/Seoul", tz=None, longitude=126.978, solar="lmt", zasi="next"):
    """시각 모름 — 그날 벽시계 00:00~23:59를 1분씩 돌려 본다. 웹 buildNatal의 dayAlt·전환 구간과 같은 값이다.
    alt: 일주가 정오와 다른 구간 [(시작분, 끝분, 일주)] — amb 구간은 전환 전 오프셋(fold=0)으로 본다,
    amb: 같은 시각이 두 번 있거나 없는 구간(시작분, 끝분) 또는 None,
    gap: 그 구간이 시계를 앞으로 돌려 없는 시각인가(아니면 뒤로 돌려 두 번 있는 시각),
    amb_alt: amb 구간을 전환 뒤 오프셋(fold=1)으로 읽으면 일주가 달라지는 구간 [(시작분, 끝분, 일주)],
    dst: 00:00이나 23:59가 서머타임인가."""
    rows = []
    for x in range(1440):
        t = resolve_time(day0 + timedelta(minutes=x), zone=zone, tz=tz, longitude=longitude, solar=solar)
        rows.append((day_pillar(t["local"], zasi), t["ambiguous"], bool(t["dst_min"])))
    alt = []
    for x, (dp, *_) in enumerate(rows):
        if dp == rows[720][0]:
            continue
        if alt and alt[-1][1] == x - 1 and alt[-1][2] == dp:
            alt[-1][1] = x
        else:
            alt.append([x, x, dp])
    amb = [x for x, r in enumerate(rows) if r[1]]
    off = [resolve_time(day0 + timedelta(minutes=amb[0]), zone=zone, tz=tz, longitude=longitude, solar=solar, fold=f)["offset_min"]
           for f in ((0, 1) if amb else ())]                     # 전환 전·뒤 오프셋 — 뒤가 크면 시계를 앞으로 돌린 것(자정을 넘는 전환도)
    amb_alt = []
    for x in amb:
        t1 = resolve_time(day0 + timedelta(minutes=x), zone=zone, tz=tz, longitude=longitude, solar=solar, fold=1)
        dp = day_pillar(t1["local"], zasi)
        if dp == rows[x][0]:
            continue
        if amb_alt and amb_alt[-1][1] == x - 1 and amb_alt[-1][2] == dp:
            amb_alt[-1][1] = x
        else:
            amb_alt.append([x, x, dp])
    return {"alt": [tuple(r) for r in alt], "amb": (amb[0], amb[-1]) if amb else None, "gap": bool(amb) and off[1] > off[0],
            "amb_alt": [tuple(r) for r in amb_alt], "dst": rows[0][2] or rows[1439][2]}

def _need_ephem():
    if ephem is None:
        sys.exit("ephem 미설치: pip install ephem --break-system-packages")

def _birth_block(a):
    """--birth 처리 → (pillars, res 일부, 경고 목록)."""
    _need_ephem()
    m = re.fullmatch(r"\s*(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?\s*", a.birth)
    bad = f"--birth 형식 오류: {a.birth!r} (예: \"1999-11-25 20:00\", 시각을 모르면 \"1999-11-25\")"
    if not m:
        sys.exit(bad)
    known = m.group(4) is not None                  # 날짜만 주면 시각 모름 — 정오로 연·월·일주를 내고 시주는 뺀다
    y, mo, d = (int(x) for x in m.groups()[:3])
    hh, mi = (int(m.group(4)), int(m.group(5))) if known else (12, 0)
    if not (hh < 24 and mi < 60):
        sys.exit(bad)
    lunar_note = None
    if a.lunar:                      # 음력 2/30처럼 양력에 없는 날짜도 있으므로 양력 검사보다 먼저 변환한다
        try:
            sd = lunar_to_solar(y, mo, d, a.leap)
        except ValueError as e:
            sys.exit(str(e))
        lunar_note = f"음력 {y:04d}-{mo:02d}-{d:02d}{' 윤달' if a.leap else ''} → 양력 {sd:%Y-%m-%d}"
        if not a.leap:
            try:
                lunar_note += f" (그해 {mo}월은 윤달이 있다 — 윤{mo}월 출생이면 --leap: 양력 {lunar_to_solar(y, mo, d, True):%Y-%m-%d})"
            except ValueError:
                pass
        y, mo, d = sd.year, sd.month, sd.day
    elif a.leap:
        sys.exit("--leap은 --lunar와 함께 쓴다")
    try:
        wall = datetime(y, mo, d, hh, mi)
    except ValueError:
        sys.exit(bad)
    if not YEAR_MIN <= y <= YEAR_MAX:
        sys.exit(f"--birth 연도는 {YEAR_MIN}~{YEAR_MAX}년만 지원한다 (그레고리력 이전·먼 미래는 절기·일주 계산의 달력이 맞지 않는다)")
    place = _check_place(a.place)
    lon = a.longitude if a.longitude is not None else PLACES[place][0]
    zone = _check_zone(a.zone or place_zone(place, wall))
    solar = "none" if a.no_solar_correction else ("lat" if a.eot else "lmt")
    korean = zone in KOREA_ZONES and (a.tz is None or a.tz in (8.5, 9) or korean_dst_tz(wall, zone, a.tz, lon))    # --zone Asia/Tokyo --tz 9도 한국 밖
    if a.longitude is None and a.place is None and not korean:
        sys.exit(f"한국 밖 시간대({f'UTC{a.tz:+g}' if a.tz is not None and zone in KOREA_ZONES else zone})에는 출생지 경도가 필요하다 — --longitude로 줄 것 "
                 "(동경 +, 서경 −. 예: 뉴욕 --longitude -74.006, 도쿄 --longitude 139.692)"
                 + (". 그날은 한국 서머타임 기간(1948~51·1955~60·1987~88의 여름)이 아니라 이 오프셋을 그 지역 표준시로 본다"
                    if a.tz in KOREA_DST_TZ and zone in KOREA_ZONES else ""))
    t = resolve_time(wall, zone=zone, tz=a.tz, longitude=lon, solar=solar)
    if a.longitude is None and abs(t["lon_corr_min"]) > 60:
        sys.exit(f"출생지 경도({place} {lon:.3f}°E)가 시간대({t['tzname']} {_fmt_offset(t['offset_min'])})와 "
                 f"맞지 않는다(경도 보정 {t['lon_corr_min']:+.0f}분). 국외 출생이면 --longitude로 출생지 경도를 줄 것 "
                 "(동경 +, 서경 −. 예: 뉴욕 --longitude -74.006)")
    pillars, minfo = four_pillars(t["utc"], t["local"], a.zasi)
    if not known:
        pillars = pillars[:3]
    in_korea = KOREA_LON[0] <= lon <= KOREA_LON[1]
    disp_tz = None if korean and in_korea else a.tz     # 한국에서 --tz로 준 한국 오프셋(8.5·9·서머타임) — 절입·대운·월운 날짜는 그날의 한국 시계(이력)로
    a.year_tz = disp_tz                    # --injong-year 월운 절입도 같은 기준 (출생 시각용 --tz를 그해에 쓰지 않는다)
    wall_fn = lambda u: utc_to_wall(u, zone, disp_tz)

    warn = []
    if t["dst_min"]:
        std = f"{(t['offset_min'] - t['dst_min']) / 60:g}"
        warn.append(f"⚠️ 서머타임 기간({t['tzname']}) — 입력 시각에서 {int(t['dst_min'])}분을 빼 표준시로 환산했다. "
                    f"기록된 시각이 이미 표준시라면 --tz {std}{'으로' if std[-1] in '036' else '로'} 다시 계산할 것" if known else
                    f"⚠️ 서머타임 기간({t['tzname']}) — 기준 시각(정오)에서 {int(t['dst_min'])}분을 빼 표준시로 환산했다")
    if (a.zone is None and a.tz is None and place in PLACE_ZONE_BEFORE and WAR_SPAN[0] <= wall < WAR_SPAN[1] and ZoneInfo
            and wall.replace(tzinfo=ZoneInfo("Asia/Seoul")).utcoffset() != wall.replace(tzinfo=ZoneInfo("Asia/Pyongyang")).utcoffset()):
        warn.append(f"⚠️ {place}{'은' if (ord(place[-1]) - 0xAC00) % 28 else '는'} 6·25 전쟁 중 관할이 오간 곳이라 이날 남한 서머타임이 쓰였는지 불확실하다 — {t['tzname']}로 계산했다. "
                    "남한 서머타임이 쓰였으면 --zone Asia/Seoul, 아니면 --zone Asia/Pyongyang으로 다시 계산해 비교할 것")
    if a.tz is None and zone == "Asia/Seoul" and t["offset_min"] - t["dst_min"] == 510:
        warn.append("ℹ️ 당시 한국 표준시는 UTC+8:30 (1908-04~1911-12, 1954-03-21~1961-08-09) — 자동 적용했다")
    if a.longitude is not None and abs(t["lon_corr_min"]) > 60:
        warn.append(f"ℹ️ 경도 보정이 {t['lon_corr_min']:+.0f}분으로 60분을 넘는다 — 표준시가 경도와 크게 어긋나는 지역이 아니라면 "
                    "--zone·--tz와 --longitude 부호(서경은 −)를 확인할 것")
    if not known:
        day0 = datetime(y, mo, d)
        ends = [resolve_time(day0 + timedelta(minutes=x), zone=zone, tz=a.tz, longitude=lon, solar=solar) for x in (0, 1439)]
        p0, p1 = (four_pillars(e["utc"], e["local"], a.zasi)[0] for e in ends)
        if p0[:2] != p1[:2]:
            what = "월주가" if p0[0] == p1[0] else "연주·월주가"
            warn.append(f"⚠️ 절입일 출생 — 시각을 모르면 {what} 정해지지 않는다(00:00이면 {p0[0]}년 {p0[1]}월, "
                        f"23:59이면 {p1[0]}년 {p1[1]}월). 아래는 정오 기준이다")
        sc = unknown_time_scan(day0, zone, a.tz, lon, solar, a.zasi)
        if sc["alt"]:
            spans = [_hm(x0) if x0 == x1 else f"{_hm(x0)}~{_hm(x1)}" if x1 < 1439 else f"{_hm(x0)} 이후" for x0, x1, _ in sc["alt"]]
            rule = ("자시 정설" if a.zasi == "next" else "야자시설") + {"lmt": "·경도 보정", "lat": "·진태양시", "none": ""}[solar] + ("·서머타임" if sc["dst"] else "")
            warn.append("⚠️ 시각을 몰라 일주는 정오 기준이다. " + ", ".join(f"{sp} 출생이면 {gz}일" for sp, (_, _, gz) in zip(spans, sc["alt"]))
                        + f"이다({rule})")
        if sc["amb"]:
            alt2 = ", ".join(f"{_hm(x0) if x0 == x1 else f'{_hm(x0)}~{_hm(x1)}'} 출생은 {gz}일" for x0, x1, gz in sc["amb_alt"])
            warn.append(f"⚠️ 이날은 표준시·서머타임 전환이 있어 {_hm(sc['amb'][0])}~{_hm(sc['amb'][1])}의 벽시계 시각이 "
                        + ("없다(시계를 앞으로 돌림)" if sc["gap"] else "두 번 있다(시계를 뒤로 돌림)")
                        + " — 그 사이 시각은 전환 전 시계로 계산했다. "
                        + (f"전환 뒤 시계로 읽으면 {alt2}이다. " if alt2 else "전환 뒤 시계로 읽어도 일주는 같다. ")
                        + "그 사이 출생 기록이면 원 기록을 확인할 것")
        warn.append("ℹ️ 시각을 몰라 대운수·대운 교체 연월은 정오 출생으로 어림한 값이다")
        warn.append(PILLARS3_NOTE)
    if known and t["ambiguous"]:
        t1 = resolve_time(wall, zone=zone, tz=a.tz, longitude=lon, solar=solar, fold=1)
        p1 = four_pillars(t1["utc"], t1["local"], a.zasi)[0]
        warn.append("⚠️ 표준시·서머타임 전환 시각이라 이 벽시계 시각이 "
                    + ("없다(시계를 앞으로 돌림)" if t1["offset_min"] > t["offset_min"] else "두 번 있다(시계를 뒤로 돌림)")
                    + " — 전환 전 시계로 계산했다. "
                    + (f"전환 뒤 시계로 읽으면 {' '.join(p1)}이다. " if p1 != pillars else "전환 뒤 시계로 읽어도 사주는 같다. ")
                    + "원 기록을 확인할 것")
    for edge, nm in [(minfo["prev_jie_utc"], minfo["prev_jie_name"]),
                     (minfo["next_jie_utc"], minfo["next_jie_name"])]:
        gap = abs((t["utc"] - edge).total_seconds()) if known else math.inf     # 시각 모름은 위의 절입일 경고로 본다
        pz = "연주·월주" if nm == "입춘" else "월주"                       # 입춘은 연주와 대운 순역까지 가른다
        if gap < 120:
            warn.append(f"⚠️ 절입({nm}) 2분 이내 출생 — 계산 절입 시각은 천문연 발표값과 최대 1분 다를 수 있다. "
                        f"천문연 역서(월력요항) 시각으로 {pz}를 재확인할 것")
        elif gap < 86400:
            warn.append(f"⚠️ 절입({nm} {jie_display(wall_fn(edge)):%m-%d %H:%M}) ±24시간 이내 출생 — 출생 시각 기록의 정확도가 {pz}를 가른다")
    if known and t["corr_min"]:
        alt, _ = four_pillars(t["utc"], t["civil_std"], a.zasi)
        if alt[2:] != pillars[2:]:
            what = "·".join(n for n, i in [("일주", 2), ("시주", 3)] if alt[i] != pillars[i])
            warn.append(f"⚠️ 시각 보정({t['corr_min']:+d}분) 경계 출생 — 보정하면 {pillars[2]}일 {pillars[3]}시, "
                        f"보정하지 않으면(표준시) {alt[2]}일 {alt[3]}시. 보정 학설에 따라 {what}가 갈린다")

    mode = {"lmt": f"지방평균시(LMT) — 경도 보정 {t['corr_min']:+d}분",
            "lat": f"진태양시(LAT) — 경도 {t['lon_corr_min']:+.1f}분 + 균시차 {t['eot_min']:+.1f}분 → {t['corr_min']:+d}분",
            "none": "보정 없음(표준시)"}[solar]
    inp = {"입력 시각": a.birth.strip() + ("" if known else " (시각 모름 — 정오 기준, 시주 제외)") + (f" ({lunar_note})" if lunar_note else ""),
           "시간대": f"{t['tzname']} {_fmt_offset(t['offset_min'])}" + (f" (서머타임 {int(t['dst_min'])}분 포함)" if t["dst_min"] else ""),
           "UTC": f"{t['utc']:%Y-%m-%d %H:%M}",
           "표준시": f"{t['civil_std']:%Y-%m-%d %H:%M}",
           "출생지": f"{place if a.longitude is None else '경도 직접 지정'} {abs(lon):.3f}°{'E' if lon >= 0 else 'W'}",
           "시각 보정": mode, "시각 보정(분)": t["corr_min"],
           "보정 후": f"{t['local']:%Y-%m-%d %H:%M}", "자시 규칙": a.zasi}
    extra = {"입력": inp,
             "절기": {"월 구간": f"{minfo['prev_jie_name']}({jie_display(wall_fn(minfo['prev_jie_utc'])):%m-%d %H:%M}) ~ "
                              f"{minfo['next_jie_name']}({jie_display(wall_fn(minfo['next_jie_utc'])):%m-%d %H:%M})",
                    "비교 기준": "출생 순간(UTC)과 절입 순간 비교 — 경도 보정은 시주·자시에만 적용"}}
    if a.gender:
        extra["대운"] = daewoon(pillars, a.gender, t["utc"], minfo, wall_fn)
    return pillars, extra, warn

def build_parser():
    ap = argparse.ArgumentParser(description="사주팔자 결정론적 계산 (saju-expert)")
    ap.add_argument("--birth", help='출생 "YYYY-MM-DD HH:MM" — 그 지역 벽시계 시각 (서머타임 기간이면 서머타임 시각 그대로). 시각을 모르면 "YYYY-MM-DD"만 — 시주 없이 3기둥')
    ap.add_argument("--gender", choices=["M","F"], help="M 남명 / F 여명. --birth에는 꼭 필요하다(대운 방향). --pillars와 함께 주면 육친 조각을 남녀로 가른다")
    ap.add_argument("--lunar", action="store_true", help="--birth 날짜를 음력으로 해석 (한국천문연구원 기준)")
    ap.add_argument("--leap", action="store_true", help="음력 윤달 (--lunar와 함께)")
    ap.add_argument("--place", help=f"출생지 → 경도·시간대 (기본 {DEFAULT_PLACE}). 예: 부산, 광주, 제주")
    ap.add_argument("--longitude", type=float, help="출생지 경도 직접 지정 (--place보다 우선)")
    ap.add_argument("--zone", help="IANA 시간대 (기본 Asia/Seoul). 표준시 변경·서머타임 이력 자동 적용")
    ap.add_argument("--tz", type=float, help="고정 UTC 오프셋(시간). 주면 시간대 이력을 쓰지 않는다. 예: 9, 8.5. "
                    "10·9.5는 한국 서머타임 기간(1948~51·1955~60·1987~88의 여름)이고 경도가 한국이거나 없을 때만 서머타임으로 본다 — "
                    "그 밖에는 그 지역 표준시(경도 필요). 국외 출생은 --zone이 정확하다")
    ap.add_argument("--eot", action="store_true", help="균시차까지 반영한 진태양시(LAT). 기본은 경도 보정만 하는 지방평균시(LMT)")
    ap.add_argument("--no-solar-correction", action="store_true",
                    help="경도 보정 끄기 — 표준시 그대로 시주를 뽑는다 (서머타임분은 제거)")
    ap.add_argument("--zasi", choices=["next","same"], default="next",
                    help="자시 처리: next=23:01 이후 익일 일주(정설, 기본), same=당일 일주 유지·시주는 익일 시두법(야자시설)")
    ap.add_argument("--janggan", choices=list(JANGGAN_SCHOOLS), default=JANGGAN_DEFAULT,
                    help="장간 학파: jangan_ga=지장간가(기본) / wolryul=월률분야")
    ap.add_argument("--pillars", help='사주 직접 입력 "己卯 乙亥 辛巳 戊戌" (분석만). 시주를 모르면 3개 "己卯 乙亥 辛巳"')
    ap.add_argument("--year-fortune", type=int, help="해당 연도 세운·월운 간지표만 출력")
    ap.add_argument("--relate", metavar="干支",
                    help="운 간지 하나를 원국에 대입 (--pillars 또는 --birth와 함께). 예: --relate 丁酉")
    ap.add_argument("--combo", metavar="라벨:干支,...",
                    help="원국 + 운 간지 여러 개의 삼합·방합·삼형·천간합충 일괄 판정. 예: --combo 대운:辛未,세운:丙午,월운:庚寅")
    ap.add_argument("--combo-year", type=int, metavar="YYYY",
                    help="세운+월운 12달을 원국(+대운)에 한 번에 대입한 요약표 — 달마다 --combo를 돌리지 않는다")
    ap.add_argument("--combo-daewoon", metavar="干支", help="--combo-year·--day에 함께 대입할 대운 간지 (예: 辛未)")
    ap.add_argument("--day", metavar="날짜[:끝날]",
                    help="일진 표 — 날짜의 대운·세운·월운·일진과 걸린 관계·신호를 한 번에 낸다(하루면 시진까지). "
                         f"예: 오늘, 2026-12-24, 오늘:+13, 2026-12-24:2027-01-04 (최대 {DAYS_MAX}일). '오늘'은 한국 날짜. "
                         "대운은 --birth면 자동, --pillars면 --combo-daewoon으로 준다. --yongsin을 주면 용신 오행이 드는 날을 표시한다")
    ap.add_argument("--injong", metavar="支",
                    help="십성 인종 전개 (일간이 필요해 --pillars 또는 --birth와 함께 쓴다 — 원국 교차(4분면)까지 나온다). 지지 하나 또는 간지. 예: --injong 酉")
    ap.add_argument("--injong-year", type=int, metavar="YYYY",
                    help="해당 연도 세운+월운 12달을 인종으로 일괄 전개 (--pillars 또는 --birth 필요)")
    ap.add_argument("--inyeon", action="store_true",
                    help="인연 층위 — 배우자궁 구조 + 상대 지지 후보 12개 정합도 (33_inyeon 규범 준수 필수)")
    ap.add_argument("--yongsin", metavar="오행",
                    help="실질 용신 오행. 쉼표 구분(예: 水,土). --inyeon의 용신 방향 판정에 쓴다. 격국·조후로 먼저 확정할 것")
    ap.add_argument("--yongsin-role", choices=list(TO_ROLE),
                    help="용신이 土일 때 그 역할 — 생금(金을 생함)·제수(水를 막음)·회화(火를 거둠). 습토·조토 유효성이 갈린다")
    ap.add_argument("--inyeon-scan", metavar="Y0:Y1",
                    help="연도 구간의 인연 층위 2축 스캔(발동×수용). 예: --inyeon-scan 2026:2036")
    ap.add_argument("--inyeon-daewoon", metavar="干支",
                    help="--inyeon-scan에 대운 배경을 함께 표기. 예: --inyeon-daewoon 辛未")
    ap.add_argument("--inyeon-activity", action="store_true",
                    help="--inyeon-scan에 친밀·활동 축(도화·식상·목욕·홍염)을 별도 축으로 추가. 등급 낮음 — 33_inyeon.md §5 규범 준수 필수")
    ap.add_argument("--yupa", action="store_true", help="유파별 규칙 조각을 원문 근거와 함께 모두 낸다 (읽는 법: references/40_yupa_jogak.md). 기본 출력은 유파끼리 갈리거나 맞는 자리만 싣는다")
    ap.add_argument("--brief", action="store_true", help="⚠️ 규범 문장·대형 참고표를 뺀 요약 출력 (규범은 references 문서에 있다)")
    ap.add_argument("--json", action="store_true", help="한 줄짜리 압축 JSON 출력 (기본은 들여쓴 JSON)")
    ap.add_argument("--export-tables", action="store_true", help="장간·관계·신살 표를 JSON으로 내보낸다 (웹 엔진·일치 검사용)")
    ap.add_argument("--data-files", action="store_true", help="이 스크립트가 references/에서 읽는 자료 파일 이름을 한 줄에 하나씩 낸다 (github-linked 로더용)")
    return ap

def _emit(obj, a):
    if a.brief:
        obj = brief(obj)
        obj["※"] = "--brief: 규범 문장 생략 — 해석 시 references 해당 문서의 규범을 그대로 적용한다"
    if a.json:
        print(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))

def main(argv=None):
    ap = build_parser()
    a = ap.parse_args(argv)
    set_janggan_school(a.janggan)

    # 모드마다 쓰지 않는 옵션을 말없이 버리지 않도록 막는다
    birth_only = [o for o, on in [("--gender", a.gender), ("--lunar", a.lunar), ("--leap", a.leap), ("--longitude", a.longitude is not None),
                                  ("--eot", a.eot), ("--no-solar-correction", a.no_solar_correction), ("--zasi", a.zasi != "next")] if on]
    natal = [o for o, on in [("--pillars", a.pillars), ("--birth", a.birth), ("--relate", a.relate), ("--combo", a.combo is not None),
                             ("--injong", a.injong), ("--injong-year", a.injong_year is not None), ("--inyeon", a.inyeon),
                             ("--combo-year", a.combo_year is not None), ("--combo-daewoon", a.combo_daewoon), ("--day", a.day),
                             ("--yongsin", a.yongsin), ("--yongsin-role", a.yongsin_role), ("--inyeon-scan", a.inyeon_scan),
                             ("--inyeon-daewoon", a.inyeon_daewoon), ("--inyeon-activity", a.inyeon_activity), ("--yupa", a.yupa)] if on]
    place_opts = [o for o, on in [("--place", a.place), ("--zone", a.zone), ("--tz", a.tz is not None)] if on]
    jang = ["--janggan"] if a.janggan != JANGGAN_DEFAULT else []          # 세운표·표 내보내기는 장간표를 쓰지 않는다
    for opt in ("birth", "place", "zone", "pillars", "relate", "combo", "injong", "yongsin", "inyeon_scan", "inyeon_daewoon", "combo_daewoon", "day"):
        v = getattr(a, opt)
        if v is not None and not v.strip():                 # 빈 값은 옵션을 안 준 것과 같아 보여 조용히 넘어가므로 막는다
            sys.exit(f"--{opt.replace('_', '-')}에 빈 값을 줄 수 없다")
    if a.export_tables or a.data_files:
        others = (natal + birth_only + place_opts + jang + (["--year-fortune"] if a.year_fortune is not None else [])
                  + [o for o, on in [("--json", a.json), ("--brief", a.brief)] if on])
        if a.data_files:
            others += ["--export-tables"] if a.export_tables else []
            if others:
                sys.exit(f"--data-files는 자료 파일 이름만 낸다 — {'·'.join(others)}와 함께 쓸 수 없다")
            print("\n".join(DATA_FILES)); return
        if others:
            sys.exit(f"--export-tables는 기본 장간표와 학파별 장간표(JANGGAN_SCHOOLS)를 함께 담은 표 묶음을 그대로 내보낸다 — "
                     f"{'·'.join(others)}와 함께 쓸 수 없다")
        print(json.dumps(export_tables(), ensure_ascii=False, indent=1)); return

    for opt, v in [("--year-fortune", a.year_fortune), ("--injong-year", a.injong_year), ("--combo-year", a.combo_year)]:
        if v is not None and not YEAR_MIN <= v <= YEAR_MAX:
            sys.exit(f"{opt} 연도는 {YEAR_MIN}~{YEAR_MAX}년")
    if a.eot and a.no_solar_correction:
        sys.exit("--eot(진태양시 보정)와 --no-solar-correction(보정 없음)은 함께 쓸 수 없다")
    if a.tz is not None and not (math.isfinite(a.tz) and abs(a.tz) <= 14):
        sys.exit(f"--tz는 -14~+14 사이의 시간 수다 (받은 값 {a.tz})")
    if a.longitude is not None and not (math.isfinite(a.longitude) and abs(a.longitude) <= 180):
        sys.exit(f"--longitude는 -180~+180 사이의 도 수다 (동경 +, 서경 −. 받은 값 {a.longitude})")
    if a.pillars and a.birth:
        sys.exit("--pillars와 --birth는 함께 쓸 수 없다 — 사주를 직접 주거나 생년월일시를 주거나 하나만")
    if a.year_fortune is not None and natal + birth_only + jang:
        sys.exit(f"--year-fortune은 세운·월운 표만 낸다 — 원국·출생·장간 옵션({'·'.join(natal + birth_only + jang)})과 함께 쓸 수 없다")
    if a.pillars and set(birth_only) - {"--gender"}:            # 성별은 육친 조각에 쓴다
        sys.exit(f"--pillars는 주어진 사주만 분석한다(대운 없음) — {'·'.join(o for o in birth_only if o != '--gender')}는 --birth와 함께 쓴다")
    if a.pillars and a.gender and (a.combo_year is not None or a.day is not None):
        sys.exit("--pillars의 --gender는 원국 분석의 육친 조각에만 쓴다 — --combo-year·--day와 함께 쓸 수 없다")
    if a.pillars and place_opts and a.injong_year is None and a.combo_year is None and a.day is None:
        sys.exit(f"--pillars에서 {'·'.join(place_opts)}는 --injong-year·--combo-year(월운 절입 시각)·--day와 함께만 쓴다")
    if a.combo_daewoon and a.combo_year is None and a.day is None:
        sys.exit("--combo-daewoon은 --combo-year·--day와 함께 쓴다")
    if a.year_fortune is not None:
        _need_ephem()
        zone = _check_zone(a.zone or PLACES[_check_place(a.place)][1])
        _emit({"세운": f"{a.year_fortune}년 {sewoon(a.year_fortune)}",
               "월운": wolwoon_table(a.year_fortune, a.tz, zone)}, a); return

    if a.pillars:
        ps, extra = _parse_pillars(a.pillars), {}
        warn = _pillars_warnings(ps)
    elif a.birth:
        if not a.gender:
            ap.error("--birth에는 --gender가 필요하다 (대운 방향)")
        ps, extra, warn = _birth_block(a)
    else:
        ap.error("--birth와 --gender 필요 (또는 --pillars / --year-fortune / --export-tables)")

    for opt, v in [("--relate", a.relate), ("--inyeon-daewoon", a.inyeon_daewoon), ("--combo-daewoon", a.combo_daewoon)]:
        if v and not valid_ganzhi(v):
            sys.exit(f"{opt} 간지 형식 오류: {v!r} — 60갑자 간지여야 한다 (예: 丁酉)")
    if a.injong and not (a.injong[-1] in ZHI and (len(a.injong) == 1 or valid_ganzhi(a.injong))):
        sys.exit(f"--injong 형식 오류: {a.injong!r} — 지지 하나 또는 60갑자 간지 (예: 酉, 丁酉)")
    zone = _check_zone(a.zone or PLACES[_check_place(a.place)][1])
    if a.combo_year is not None:                    # 요약표 전용 — 원국 분석을 되풀이해 싣지 않는다
        others = [o for o in natal if o not in ("--pillars", "--birth", "--combo-year", "--combo-daewoon")]
        if others:
            sys.exit(f"--combo-year는 요약표만 낸다 — {'·'.join(others)}와 함께 쓸 수 없다")
        _need_ephem()
        res = {"pillars": ps, "연간 조합": combo_year(ps, a.combo_year, a.combo_daewoon, getattr(a, "year_tz", a.tz), zone)}
        if warn: res["경고"] = warn
        _emit(res, a); return
    if a.day is not None:                           # 일진 표 전용 — 원국 분석을 되풀이해 싣지 않는다
        others = [o for o in natal if o not in ("--pillars", "--birth", "--day", "--combo-daewoon", "--yongsin")]
        if others:
            sys.exit(f"--day는 일진 표만 낸다 — {'·'.join(others)}와 함께 쓸 수 없다")
        _need_ephem()
        d0, d1 = parse_day_spec(a.day)
        dw = extra.get("대운")
        pick = (lambda d: a.combo_daewoon) if a.combo_daewoon else (lambda d: daewoon_on(dw, d)) if dw else (lambda d: None)
        lon = a.longitude if a.longitude is not None else PLACES[_check_place(a.place)][0]
        res = {"pillars": ps, "일진 표": day_report(ps, d0, d1, pick, _parse_yongsin(a.yongsin) if a.yongsin else None,
                                                getattr(a, "year_tz", a.tz), zone, lon)}
        if not a.combo_daewoon and not dw:
            warn.append("⚠️ 대운을 주지 않아 대운과의 관계가 빠졌다 — --combo-daewoon으로 줄 것")
        if warn: res["경고"] = warn
        _emit(res, a); return
    res = analyze_pillars(ps, a.gender)
    res.update(extra)
    if a.yupa: res["유파 조각"] = yupa_full(ps, None, a.gender)
    if a.relate:
        res["운 대입"] = relate_to_unse(ps, a.relate, gender=a.gender)
        if a.yupa: res["운 대입"]["유파 조각"] = yupa_full(ps, a.relate, a.gender)
    if a.combo is not None:
        try:
            res["조합 판정"] = combo_report(ps, a.combo)
        except ValueError as e:
            sys.exit(str(e))
    if a.injong: res["십성 인종"] = injong_report(ps[2][0], a.injong[-1], pillars=ps, context=[a.injong[-1]])
    if a.injong_year is not None: res["연간 인종"] = injong_year(ps, a.injong_year, getattr(a, "year_tz", a.tz), zone)
    res.update(_inyeon_cli(a, ps))
    if warn: res["경고"] = warn
    _emit(res, a)

if __name__ == "__main__":
    main()
