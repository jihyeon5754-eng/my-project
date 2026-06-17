# 도로 BIM × 시방서 부합성 검증 멀티 에이전트 시스템 (프로토타입)

비정형 시방서(KCS/KDS)와 준정형 BIM(IFC4X3) 사이의 **의미론적 불일치**를 해소하고,
공학적 기준에 따라 도로 포장 설계를 **자율 검증**하는 다중 에이전트 시스템의 작동 프로토타입.

> 핵심 로직은 **외부 의존성 없이 순수 Python 표준 라이브러리**로 동작한다.
> 실서비스용 구성요소(한국어 임베딩, LLM, IFC 파서)는 동일 인터페이스로 **교체** 가능하다.

---

## 실행

```bash
cd road_bim_validator
python run.py
```

합성 벤치마크 데이터 생성 → 4단계 파이프라인 + A1~A4 실행 → 비교 테이블·시나리오·평가지표
출력 → `comparison_report.json` / `validation_issues.bcfzip` 생성.

---

## 데이터 파이프라인 (5.1)

| 단계 | 내용 | 구현 위치 |
|---|---|---|
| 1 데이터 불러오기 | BIM(.json)/시방서(.txt) 로드, UTF-8·공백 정리 | `pipeline.py`, `agent_a1_bim.py` |
| 2 포커스 공정 필터링 | 포장공 외(토공·배수공) 노이즈 제거 | `pipeline._focus_filter` |
| 3 임베딩·의미론적 검색 | 속성명 ↔ 시방서 문장 코사인 유사도 매칭 | `semantic.py`, `agent_a3` |
| 4 스키마 기반 구조화 | BIM 설계치 vs 시방서 기준치 비교 테이블 | `agent_a3`, `schema.py` |

## 멀티 에이전트 (5.2)

| 에이전트 | 입력 → 출력 | 구현 |
|---|---|---|
| **A1** BIM 추출 | IFC/JSON → 객체 그래프(위상관계 포함) | `agent_a1_bim.py` |
| **A2** 시방서 추출 | KCS/KDS 텍스트 → JSON 규칙 배열 | `agent_a2_spec.py` |
| **A3** 부합성 추론 | 그래프+규칙 → PASS/FAIL/REVIEW 판정 | `agent_a3_compliance.py` |
| **A4** 자문 | 판정 → 자연어 설명+수정안+BCF | `agent_a4_advisor.py`, `bcf_writer.py` |

---

## 파일 구성

```
road_bim_validator/
├─ run.py                     # 데모 엔트리 (시나리오 1~3 + 평가지표)
└─ road_bim_validator/
   ├─ schema.py               # SpecRule / BimObjectGraph / Finding + JSON Schema
   ├─ semantic.py             # 3단계 의미 매처 (Lexical 기본 / SBERT 교체용)
   ├─ agent_a1_bim.py         # A1
   ├─ agent_a2_spec.py        # A2 (규칙 파서 / LLM structured-output 교체용)
   ├─ agent_a3_compliance.py  # A3 (의미 매칭 + 수치 비교 판정)
   ├─ agent_a4_advisor.py     # A4 (RAG 자문 + LLM 교체용)
   ├─ bcf_writer.py           # BCF 2.1 (.bcfzip) 생성
   └─ synth.py                # 3.0km 합성 도로 + 인공오류 20개소 + 정답
```

---

## 테스트 시나리오 / 평가지표 (6장)

- **시나리오 1** 정량 검증: 두께 미달 10 + 종단경사 초과 5 → 정확히 FAIL 검출
- **시나리오 2** 자구 불일치: `MOD_ASPHALT_SURFACE_THK` ↔ `개질 아스팔트(SMA) 표층` 의미 매핑
  (Baseline2 자구일치 0/5 vs 본 시스템 5/5)
- **시나리오 3** 복합 자문: 종단경사 초과 항목에 대해 도로구조규칙 완화 규정 RAG 참조 → BCF 출력
- **지표**: ① 오류 검출 정확도(+오탐) ② 의미매핑 성공률 ③ 자문 타당성(전문가 리커트, 정성)

---

## 실서비스 전환 지점 (프로토타입 → 운영)

| 구성요소 | 프로토타입(기본) | 운영 전환 |
|---|---|---|
| 임베딩(3단계) | `LexicalSemanticMatcher` (약어사전+문자 n-gram) | `SbertMatcher` (`get_matcher(prefer_sbert=True)`, 예: `jhgan/ko-sroberta-multitask`) |
| A2 정형화 | 규칙 기반 한국어 파서 | LLM structured-output — `ANTHROPIC_API_KEY` + `USE_LLM=1` |
| A4 서술 | 보고서 템플릿 + RAG 스니펫 | LLM 정제 — `ANTHROPIC_API_KEY` + `USE_LLM=1` |
| A1 파싱 | JSON 객체 그래프 로드 | `A1BimExtractor.from_ifc()` (`pip install ifcopenshell`) |

인터페이스(`SemanticMatcher`, `SpecRule` 스키마, `BimObjectGraph`)는 동일하므로
운영 모듈을 끼워 넣어도 A3/A4 로직은 변경 없이 동작한다.
