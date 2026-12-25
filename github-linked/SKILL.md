---
name: "saju-expert"
description: "사주·명리 해석(격국·조후·강약·합충·신살·운세·궁합·물상)을 GitHub SAJU 저장소 최신본을 읽어 수행한다. 생년월일시나 사주팔자 해석, 명리 개념·고전 질문에 사용."
---

# 사주 전문가 스킬 (GitHub 실시간 연동판)

이 파일은 **로더(loader)**다. 분석 절차는 저장소의 원본 `SKILL.md`에 있고, 이 파일은 그것을 어디서 어떻게 읽는지만 정한다.
절차를 여기에 요약해 두지 않는다 — 요약이 원본과 어긋나는 일이 반복됐기 때문이다(`references/00_errata.md`). 이전 설치본(절차 전문을 담은 스냅샷)의 내용은 저장소 원본 SKILL.md가 이어받는다.

다음 상황에서 이 스킬을 쓴다: 생년월일시·사주팔자 해석, 격국·용신·기신·조후, 강약·종격, 합충형파해·신살·띠, 대운·세운·월운·기간 운세와 운 점수화, 궁합·연애·인연 시기, 물상 해석, 궁통보감·자평진전·적천수 등 고전과 학파 이견 질문. 저장소나 스킬 자체를 업데이트·패키징하는 요청은 saju-update를 쓴다.

---

## 1. 데이터 소스

- **저장소**: `dlwjdgh95-byte/SAJU`
- **ref**: `main` (병합된 최신본). 특정 시점으로 고정하고 싶으면 저장소에 태그를 만들고 그 이름을 ref로 쓴다.
- **경로**: 원본 절차 `SKILL.md`, 상세 자료 `references/<파일명>`, 계산 `scripts/saju_calc.py`

### 읽는 방법 (우선순위)

1. **GitHub 커넥터 (권장)**: 연결돼 있으면 커넥터로 저장소의 해당 경로를 읽는다. 비공개 저장소도 이 방식으로 접근된다.
2. **raw URL (공개 저장소일 때)**: `https://raw.githubusercontent.com/dlwjdgh95-byte/SAJU/main/<경로>`

### 설치 폴더의 옛 사본

이 스킬은 SKILL.md 하나만 설치한다. 설치 폴더에 `references/`·`scripts/`가 함께 보이면 예전 스냅샷 설치가 남긴 **옛 사본**이다(2026-12 점검: errata·계산기·38번 물상 문서가 main보다 뒤처짐). 그 파일은 읽거나 실행하지 않고, 위의 저장소에서 읽는다.

---

## 2. 시작 절차

```
① 원본 SKILL.md를 읽는다. 그 문서의 「회귀 방지 규칙」·「라우팅 맵」·Step 0~9를 그대로 따른다.
② 원본이 references/… 파일을 읽으라고 하는 단계마다 그 파일을 GitHub에서 읽는다.
   암기·추측으로 대신하지 않는다. 원전 근거·평어·세부 규칙은 항상 파일에서 가져온다.
③ 계산은 scripts/saju_calc.py를 가져와 실행한다 (아래 3).
④ 이 로더와 원본 SKILL.md가 다르면 원본이 정본이다.
```

---

## 3. 계산 스크립트

코드 실행이 가능하면 스크립트를 내려받아 실행한다. 산문 공식으로 암산하지 않는다.

```bash
R=https://raw.githubusercontent.com/dlwjdgh95-byte/SAJU/main
mkdir -p saju/scripts saju/references/jogak && cd saju
curl -sSL -o scripts/saju_calc.py $R/scripts/saju_calc.py
# 스크립트가 줄 범위를 함께 내도록 자주 쓰는 자료를 옆에 둔다 (없으면 범위 없이 항목 이름만 나온다)
for f in johu_wonmun.json sangsin.json 38_mulsang.md; do curl -fsSL -o references/$f $R/references/$f; done
for f in topics.json wolli.json johu.json japyeong.json seorak.json jeokcheon.json samyeong.json samyeong_iron.json samyeong_yukchin.json samyeong_sinsal.json samyeong_ilju.json yeonhae.json yeonhae_iron.json mulsang.json sunwoon.json maengpa.json; do curl -fsSL -o references/jogak/$f $R/references/jogak/$f; done   # 유파 대조·육친·원리
pip install ephem korean-lunar-calendar tzdata --break-system-packages   # 최초 1회
python3 scripts/saju_calc.py --birth "1999-11-25 20:00" --gender M
python3 scripts/saju_calc.py --pillars "己卯 乙亥 辛巳 戊戌"
```

`조후`의 `읽을 곳`이 가리키는 01~10번 파일도 같은 방식으로 `references/`에 받아 두면 줄 범위가 나온다. 판정이 끝난 뒤 `물상 쌍`이 가리키는 38번 항목만 읽는다(원본 SKILL.md Step 6-0).

커넥터로만 읽을 수 있으면 파일 내용을 그대로 저장해 실행한다. 옵션과 출력 확인 항목은 원본 SKILL.md Step 1에 있다.
코드 실행이 불가능한 환경이면 `references/26_manual_calc.md`로 수동 계산한다.

---

## 4. 저장소를 읽을 수 없을 때

커넥터도 raw URL도 실패하면 분석을 진행하지 말고 사용자에게 알린다.
일반 명리 지식으로 대신 답할 때는 이 스킬의 자료와 계산을 쓰지 못했다는 점을 먼저 밝힌다.
