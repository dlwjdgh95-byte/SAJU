// web_parity.test.mjs — 웹 엔진(web/unui-sigantable.html)이 Python 픽스처와 같은 값을 내는지 본다.
//   node --test tests/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const root = new URL("..", import.meta.url);
const html = readFileSync(new URL("web/unui-sigantable.html", root), "utf8");
// 페이지의 const 선언은 eval로는 밖으로 새지 않는다. new Function으로 감싸 필요한 것만 돌려받는다.
const src = html.slice(html.indexOf("<script>") + 8, html.indexOf("/* ══ 렌더"));
const E = new Function(src + "; return {buildNatal, gyeokCandidates, sinsal12, unseong, gongmang, dayPillar, hourPillar, jieSlot, kmin, currentDaewoonIdx, relationsTo, injongRead, T};")();
const fx = JSON.parse(readFileSync(new URL("tests/fixtures/natal_cases.json", root), "utf8"));
assert.ok(fx.cases.length >= 38, `픽스처 명조 ${fx.cases.length}개 — 38개 이상이어야 한다 (pytest가 build_fixtures.CASES와 대조)`);

for (const c of fx.cases) {
  test(`${c.date} ${c.time} ${c.gender} — ${c.memo}`, () => {
    const n = E.buildNatal({ date: c.date, time: c.time, timeKnown: true, gender: c.gender });
    const x = c.expect;
    assert.deepEqual(n.pillars, x.pillars, "4기둥");
    assert.equal(n.tz.off, x.offset_min, "UTC 오프셋");
    assert.equal(n.tz.dst, x.dst_min, "서머타임");
    assert.equal(n.tz.corr, x.corr_min, "경도 보정");
    assert.equal(n.dw.forward ? "순행" : "역행", x.daewoon.direction, "대운 방향");
    assert.equal(n.dw.startAge, x.daewoon.start_age, "대운수");
    assert.deepEqual(n.dw.list.map(d => d.gz), x.daewoon.list, "대운 간지");
    assert.deepEqual(n.dw.list.map(d => d.ym), x.daewoon.start, "대운 교체 연월");
    assert.deepEqual(n.pillars.map(p => E.sinsal12(n.yearZhi, p[1])), x.sinsal12_year, "12신살(년지)");
    assert.equal(n.gongmangZhi, x.gongmang, "공망");
    assert.deepEqual(n.pillars.map(p => E.unseong(n.dayGan, p[1])), x.unseong_eum, "십이운성(음포태)");
    assert.deepEqual(n.gyeokList, x.gyeok, "격 후보");
  });
}

for (const c of fx.unknown) {
  test(`시각 모름 ${c.date} ${c.gender} — ${c.memo}`, () => {
    const n = E.buildNatal({ date: c.date, timeKnown: false, gender: c.gender });
    const x = c.expect;
    assert.equal(n.pillars[3], null, "시주 없음");
    assert.deepEqual(n.pillars.slice(0, 3), x.pillars, "연·월·일주(정오)");
    assert.deepEqual(n.gyeokList, x.gyeok, "격 후보 — 시주 없이");
    assert.deepEqual(n.cnt, x.oheng, "오행 분포 — 시주 없이");
    assert.deepEqual(n.dayAlt, x.day_alt, "일주가 정오와 다른 구간");
    const w = n.warn.find(s => s.startsWith("이날은 표준시"));
    const m = w && w.match(/(\d\d):(\d\d)~(\d\d):(\d\d)/);
    assert.deepEqual(m ? [+m[1] * 60 + +m[2], +m[3] * 60 + +m[4]] : null, x.amb, "같은 시각이 두 번 있거나 없는 구간");
    if (w) assert.ok(w.includes(x.amb_gap ? "시각이 없습니다" : "시각이 두 번 있습니다"), "없는 시각인지 두 번 있는 시각인지");
    assert.deepEqual(n.ambAlt, x.amb_alt, "전환 구간을 전환 뒤 시계로 읽으면 일주가 달라지는 구간");
    assert.equal(n.dw.startAge, x.daewoon.start_age, "대운수(정오 어림)");
    assert.deepEqual(n.dw.list.map(d => d.gz), x.daewoon.list, "대운 간지");
  });
}

test("십성 인종 — 원국 보유도·3상태·슬롯 쌍·사고지 개폐·이중 입묘가 Python과 같다 (32번 §3~§5)", () => {
  const ORDER = ["비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인"];
  assert.ok(fx.injong.length >= 15);
  for (const c of fx.injong) {
    const n = E.buildNatal(c.time ? { date: c.date, time: c.time, timeKnown: true, gender: c.gender }
                                  : { date: c.date, timeKnown: false, gender: c.gender });
    for (const z of E.T.ZHI) {
      const r = E.injongRead(n, z), x = c.expect[z], tag = `${c.date} ${c.time || "시각 모름"} @${z}`;
      assert.equal(ORDER.map(s => `${s}:${r.row[s].hold}${r.row[s].st}`).join(" "), x.quad, `${tag} 4분면`);
      assert.equal(r.groups.map(g => `${g.grp}:${g.slot}`).join(" "), x.slot, `${tag} 슬롯`);
      assert.equal(r.gaego, x.gaego, `${tag} 개폐`);
      assert.deepEqual(r.ijung ? [...r.ijung].sort() : undefined, x.ijung && [...x.ijung].sort(), `${tag} 이중 입묘`);
    }
  }
});

test("격 후보 — 24번 원전 명조 전부 Python과 같다 (errata #20)", () => {
  assert.ok(fx.corpus.length >= 86);
  for (const c of fx.corpus) assert.deepEqual(E.gyeokCandidates(c.pillars), c.gyeok, `${c.id} ${c.pillars.join(" ")}`);
});

test("야자시 시주 — 익일 일간으로 시두법 (errata #17)", () => {
  // 2000-01-07 23:50 KST, 보정 없음: 당일 甲子일 → 시주는 익일(乙) 기준 丙子
  const m = E.kmin(new Date(Date.UTC(2000, 0, 7, 23, 50)));
  const today = E.dayPillar(m, false), next = E.dayPillar(m + 1440, false);
  assert.equal(today, "甲子");
  assert.equal(E.hourPillar(today[0], m, next[0]), "丙子");
  assert.equal(E.hourPillar(today[0], m), "甲子", "nextDayGan 없으면 당일 시두법(자시 정설 경로 전용)");
  // 00:00 정각은 야자시 구간의 끝 — 전날 일주·익일 일간 시두법 (saju_calc와 같다, errata #30)
  const mid = E.kmin(new Date(Date.UTC(2000, 0, 8, 0, 0)));
  assert.equal(E.dayPillar(mid, false), "甲子");
  assert.equal(E.hourPillar("甲", mid, "乙"), "丙子");
  assert.equal(E.dayPillar(mid + 1, false), "乙丑");
});

test("현재 대운 — 교체 순간으로 고르고, 10번째가 끝나면 없음", () => {
  const n = E.buildNatal({ date: "1930-05-05", time: "12:00", timeKnown: true, gender: "M" });
  assert.equal(n.dw.list.length, 10);
  const at = s => E.kmin(new Date(Date.parse(s + "T00:00:00Z")));   // KST 눈금
  assert.equal(n.dw.list[E.currentDaewoonIdx(n.dw.list, at("2026-10-22"))].gz, "庚寅");    // 10번째 (2020-09~)
  assert.equal(E.currentDaewoonIdx(n.dw.list, at("2035-01-01")), -1);
  const i = 3, d = n.dw.list[i];
  assert.equal(E.currentDaewoonIdx(n.dw.list, d.startMin - 1), i - 1);
  assert.equal(E.currentDaewoonIdx(n.dw.list, d.startMin), i);
});

test("시각 모름 — 절입일이면 연주·월주 미정 경고", () => {
  const n = E.buildNatal({ date: "2026-02-04", timeKnown: false, gender: "M" });
  assert.ok(n.warn.some(w => w.startsWith("절입일 출생 — 시각을 모르면 연주·월주가")), n.warn.join(" / "));   // 입춘: 연주도 갈린다
  const k = E.buildNatal({ date: "2026-03-05", timeKnown: false, gender: "M" });                       // 경칩: 월주만
  assert.ok(k.warn.some(w => w.startsWith("절입일 출생 — 시각을 모르면 월주가")), k.warn.join(" / "));
  const m = E.buildNatal({ date: "2026-03-15", timeKnown: false, gender: "M" });
  assert.ok(!m.warn.some(w => w.startsWith("절입일 출생")));
  assert.ok(m.warn.some(w => w.includes("23:33 이후 출생이면 己丑일")), m.warn.join(" / "));
  const s = E.buildNatal({ date: "1960-07-01", timeKnown: false, gender: "M" });   // 서머타임: 23:59도 보정 후 당일
  assert.ok(!s.warn.some(w => w.includes("이후 출생이면")), s.warn.join(" / "));
  assert.ok(s.warn.some(w => w.includes("00:00~00:02 출생이면 己丑일")), s.warn.join(" / "));     // UTC+8:30·서머타임: 새벽 2분은 전날 亥시
  const e = E.buildNatal({ date: "1987-07-01", timeKnown: false, gender: "M" });
  assert.ok(e.warn.some(w => w.includes("00:00~00:32 출생이면 庚戌일입니다")), e.warn.join(" / "));
  assert.equal(E.buildNatal({ date: "1987-07-01", time: "00:32", timeKnown: true, gender: "M" }).pillars[2], "庚戌");
  assert.equal(E.buildNatal({ date: "1987-07-01", time: "00:33", timeKnown: true, gender: "M" }).pillars[2], "辛亥");
  const f = E.buildNatal({ date: "1958-07-01", timeKnown: false, gender: "M" });
  assert.ok(f.warn.some(w => w.includes("00:00~00:02 출생이면 戊寅일입니다")), f.warn.join(" / "));
  assert.ok(f.warn.some(w => w.includes("UTC+8:30")), f.warn.join(" / "));
  assert.ok(!E.buildNatal({ date: "2026-03-15", timeKnown: false, gender: "M" }).warn.some(w => w.includes("UTC+8:30") || w.includes("두 번")));
  // 3기둥 안내와 공망 '시지 미상' — 시각을 알면 붙지 않는다 (saju_calc PILLARS3_NOTE, errata #41)
  const p3 = s => s.startsWith("시각을 몰라 시주 없이 3기둥");
  const g3 = E.buildNatal({ date: "2026-03-10", timeKnown: false, gender: "M" });      // 癸未일 — 공망 申酉가 연·월·일지에 없다
  assert.ok(g3.warn.some(p3), g3.warn.join(" / "));
  assert.equal(g3.sinsal.find(x => x.n === "공망").v, "공망지 申酉 — 연·월·일지에 없음(시지 미상)");
  const g4 = E.buildNatal({ date: "2026-03-10", time: "12:00", timeKnown: true, gender: "M" });
  assert.ok(!g4.warn.some(p3) && g4.sinsal.find(x => x.n === "공망").v === "공망지 申酉 — 원국에 없음");
});

test("서머타임 전환 시각 — 겹치거나 없는 벽시계 시각을 알린다", () => {
  const amb = w => w.includes("전환 시각이라 이 시계 시각이");
  assert.ok(E.buildNatal({ date: "1987-10-11", time: "02:30", timeKnown: true, gender: "M" }).warn.some(amb));
  assert.ok(!E.buildNatal({ date: "1987-10-11", time: "04:30", timeKnown: true, gender: "M" }).warn.some(amb));
  // 두 번 있는 23시대 — 두 번째(UTC+8:30)면 일주·시주가 갈린다 (test_calc.test_cli_time_unknown과 같은 값)
  const w = E.buildNatal({ date: "1955-09-08", time: "23:30", timeKnown: true, gender: "M" }).warn.find(amb);
  assert.ok(w.includes("두 번 있습니다") && w.includes("전환 뒤 시계로 읽으면 乙未 乙酉 癸酉 壬子"), w);
  assert.ok(E.buildNatal({ date: "1948-06-01", time: "00:30", timeKnown: true, gender: "M" }).warn.find(amb).includes("없습니다"));
});

test("공망 — 같은 지지가 두 자리에 있으면 둘 다 적는다 (test_calc.test_gongmang_same_branch_twice와 같다)", () => {
  const n = E.buildNatal({ date: "1971-06-15", time: "23:10", timeKnown: true, gender: "F" });
  assert.deepEqual(n.pillars, ["辛亥", "甲午", "辛未", "己亥"]);
  assert.equal(n.sinsal.find(x => x.n === "공망").v, "공망지 戌亥 — 년지 亥·시지 亥");
  const u = E.buildNatal({ date: "1922-10-29", timeKnown: false, gender: "M" });
  assert.ok(u.sinsal.find(x => x.n === "공망").v.endsWith("년지 戌·월지 戌"), u.sinsal.find(x => x.n === "공망").v);
});

test("절입 ±24시간·2분 경고 — 입춘이면 연주·월주 (test_calc.test_cli_warnings와 같다)", () => {
  const w = (d, t) => E.buildNatal({ date: d, time: t, timeKnown: true, gender: "M" }).warn.join(" / ");
  assert.ok(w("2026-02-04", "05:03").includes("천문연 역서로 연주·월주를 확인하세요"), w("2026-02-04", "05:03"));
  for (const [d, t] of [["2026-02-04", "05:30"], ["2026-02-03", "12:00"]])
    assert.ok(w(d, t).includes("±24시간 이내 출생 — 출생 시각 기록의 정확도가 연주·월주를 가릅니다"), w(d, t));
  assert.ok(w("2026-03-05", "12:00").includes("정확도가 월주를 가릅니다"), w("2026-03-05", "12:00"));
  assert.ok(w("1987-07-01", "12:00").includes("서머타임 기간 — 입력 시각에서 60분을 빼"), w("1987-07-01", "12:00"));
  const u = E.buildNatal({ date: "2026-03-10", timeKnown: false, gender: "M" }).warn.find(s => s.startsWith("시각을 몰라 시주 없이 3기둥"));
  assert.ok(u.includes("오행 분포·일간 뿌리·원국 관계·신살(양인·공망 등)"), u);
});

test("신살·원국 지지 관계·일간 뿌리 (test_calc.test_shared_outputs와 같은 명조·같은 값)", () => {
  const a = E.buildNatal({ date: "2001-07-10", time: "22:00", timeKnown: true, gender: "M" });
  assert.deepEqual(a.pillars, ["辛巳", "乙未", "甲戌", "乙亥"]);
  assert.deepEqual(a.inner.map(r => `${r.a}—${r.b}:${r.r.join("·")}`),
    ["년지巳—월지未:방합", "년지巳—일지戌:원진·귀문", "년지巳—시지亥:충", "월지未—일지戌:형·파", "월지未—시지亥:반합(약)"]);
  assert.deepEqual(a.sinsal.map(s => `${s.n}:${s.v}`),
    ["문창귀인:년지 巳", "학당귀인:시지 亥", "천을귀인:未 — 결과가 아니라 통로", "공망:공망지 申酉 — 원국에 없음", "백호대살:乙未", "천라:戌亥"]);
  assert.deepEqual(a.roots, ["월지 未", "시지 亥"]);
  const b = E.buildNatal({ date: "1960-01-19", time: "19:30", timeKnown: true, gender: "M" });
  assert.deepEqual(b.pillars, ["己亥", "丁丑", "丙午", "戊戌"]);
  assert.equal(b.sinsal.find(s => s.n === "양인").v, "일지 午");
  assert.equal(b.sinsal.find(s => s.n === "천을귀인").v, "亥 — 결과가 아니라 통로");
  assert.deepEqual(b.inner.filter(r => r.a === "월지丑").map(r => r.r.join("·")), ["지지육해·원진·귀문", "형"]);
  assert.deepEqual(b.roots, ["일지 午", "시지 戌"]);
});

test("개별 신살 — 금여·홍염·지망·괴강(시주) (test_calc.test_shinsal_individual_entries와 같은 명조)", () => {
  const a = E.buildNatal({ date: "1977-07-07", time: "08:30", timeKnown: true, gender: "M" });
  assert.deepEqual(a.pillars, ["丁巳", "丙午", "乙丑", "庚辰"]);
  assert.deepEqual(a.sinsal.map(s => `${s.n}:${s.v}`),
    ["문창귀인:월지 午", "학당귀인:월지 午", "공망:공망지 戌亥 — 원국에 없음", "괴강:庚辰", "금여:巳", "홍염살:午 — 근거가 얇은 항목", "지망:辰巳"]);
  const b = E.buildNatal({ date: "1980-11-14", time: "20:30", timeKnown: true, gender: "F" });
  assert.deepEqual(b.sinsal.map(s => `${s.n}:${s.v}`), ["공망:공망지 午未 — 원국에 없음", "금여:亥", "천라:戌亥"]);
  assert.equal(b.guk, "申子辰");                          // 삼재는 년지 申 기준(일지 卯의 亥卯未가 아니다)
});

test("기간 판독 — 원국 지지 관계는 무거운 것부터", () => {
  const n = E.buildNatal({ date: "1999-11-25", time: "20:00", timeKnown: true, gender: "M" });
  assert.deepEqual(E.relationsTo(n, "酉").map(r => `${r.pos}:${r.rel.join("·")}`), ["년:충", "일:반합", "시:지지육해·방합", "월:격각"]);
});

test("시각 보정 경계 — 일주까지 갈리면 둘 다 보여 준다", () => {
  const n = E.buildNatal({ date: "2000-01-07", time: "23:20", timeKnown: true, gender: "M" });
  assert.ok(n.warn.some(w => w.includes("甲子일 乙亥시") && w.includes("乙丑일 丙子시")), n.warn.join(" / "));
});
