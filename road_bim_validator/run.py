# -*- coding: utf-8 -*-
"""
run.py
프로토타입 실행 엔트리.

1) 합성 벤치마크 데이터 생성 (BIM .json + 시방서 .txt + 정답)
2) 4단계 파이프라인 + A1~A4 에이전트 실행
3) BIM 설계치 ↔ 시방서 기준치 비교 테이블 리포트 출력
4) 시나리오 1~3 시연 + 평가지표(오류검출 정확도 / 의미매핑 성공률) 산출
5) BCF 파일 출력

실행:  python run.py
"""
from __future__ import annotations

import json
import os
from road_bim_validator import RoadPavementPipeline
from road_bim_validator.synth import write_files
from road_bim_validator.semantic import LexicalSemanticMatcher

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
BIM = os.path.join(OUT_DIR, "bim_road_model.json")
SPEC = os.path.join(OUT_DIR, "kcs_44_00_00.txt")
GT = os.path.join(OUT_DIR, "ground_truth.json")
BCF = os.path.join(OUT_DIR, "validation_issues.bcfzip")
REPORT = os.path.join(OUT_DIR, "comparison_report.json")

LINE = "=" * 74


def hr(title: str):
    print(f"\n{LINE}\n {title}\n{LINE}")


def main():
    # 1) 데이터
    gt = write_files(BIM, SPEC, GT)

    # 2) 파이프라인 실행
    pipe = RoadPavementPipeline()
    res = pipe.validate(BIM, SPEC, BCF)

    hr("데이터 파이프라인 / 에이전트 실행 로그")
    for line in res.stage_log:
        print(" •", line)

    # --- A2 결과: 파싱된 JSON 규칙 배열 ---
    hr("A2 출력 · 시방서 → JSON 규칙 배열")
    for r in res.rules:
        v = f"{r.value}" + (f"~{r.value_max}" if r.value_max is not None else "")
        print(f"  - {{item:{r.item}, {r.condition} {v}{r.unit}}}  "
              f"← \"{r.target_term}\" ({r.source_clause})")

    # --- 비교 테이블 요약 ---
    summary = {"PASS": 0, "FAIL": 0, "REVIEW": 0}
    for f in res.findings:
        summary[f.status] += 1
    hr("A3 출력 · 부합성 비교 테이블 (요약)")
    print(f"  총 판정 {len(res.findings)}건 → "
          f"PASS {summary['PASS']} / FAIL {summary['FAIL']} / REVIEW {summary['REVIEW']}")
    print(f"  {'위치':<22}{'항목':<26}{'BIM':>8}  판정")
    print("  " + "-" * 64)
    fails = [f for f in res.findings if f.status != "PASS"]
    for f in fails[:18]:
        item = f.rule.target_term[:24]
        print(f"  {f.station:<22}{item:<26}{str(f.bim_value)+f.rule.unit:>8}  {f.status}")

    # 비교 테이블 JSON 저장
    with open(REPORT, "w", encoding="utf-8") as fp:
        json.dump([f.to_dict() for f in res.findings], fp,
                  ensure_ascii=False, indent=2)

    # ===================== 시나리오 시연 =====================
    hr("시나리오 01 · 정량적 두께/경사 교차 검증")
    s1 = [f for f in res.findings
          if f.node_id in gt["thickness_fail"] or f.node_id in gt["slope_fail"]]
    for f in s1[:6]:
        print(f"  [{f.status}] {f.station} · {f.rule.target_term} → {f.evidence}")

    hr("시나리오 02 · 자구 불일치 의미론적 매핑 (vs 기존 룰 기반)")
    print("  BIM 속성 'MOD_ASPHALT_SURFACE_THK' ↔ 시방서 '개질 아스팔트(SMA) 표층 두께'")
    ours = 0
    for f in res.findings:
        if f.node_id in gt["naming_mismatch"]:
            ok = (f.rule.item == "pavement_surface_thickness")
            ours += int(ok)
            print(f"   - 본 시스템: '{f.matched_property}' → '{f.rule.target_term}' "
                  f"(유사도 {f.match_score}) 매핑 {'성공' if ok else '실패'}, 판정 {f.status}")
    # Baseline 2 (자구 완전일치) 시뮬레이션
    spec_terms = {r.item: r.target_term for r in res.rules}
    base2_success = 0
    for cid in gt["naming_mismatch"]:
        prop = "MOD_ASPHALT_SURFACE_THK"
        base2_success += int(any(prop == t for t in spec_terms.values()))
    print(f"   → 의미매핑 성공률  본 시스템 {ours}/{len(gt['naming_mismatch'])}"
          f"  vs  Baseline2(자구일치) {base2_success}/{len(gt['naming_mismatch'])}")

    hr("시나리오 03 · 복합 오류 공학적 자문 + BCF 출력")
    slope_fail = next((i for i, f in enumerate(res.findings)
                       if f.node_id in gt["slope_fail"]
                       and f.rule.item == "road_longitudinal_grade"
                       and f.status == "FAIL"), None)
    if slope_fail is not None:
        print("  ▼ A4 자문 서술문:")
        print("   ", res.advisories[slope_fail])
    print(f"  ▼ BCF 출력: {res.bcf_topics}개 토픽 → {os.path.basename(BCF)}")

    # ===================== 평가지표 =====================
    hr("평가지표")
    detect_targets = set(gt["thickness_fail"]) | set(gt["slope_fail"])
    detected = sum(1 for f in res.findings
                   if f.node_id in detect_targets and f.status == "FAIL")
    # 정상 구간(21~30)에서의 오탐
    fp = sum(1 for f in res.findings
             if f.node_id not in detect_targets
             and f.node_id not in gt["naming_mismatch"]
             and f.status == "FAIL")
    print(f"  1) 오류 검출 정확도 : {detected}/{len(detect_targets)} "
          f"({100*detected/len(detect_targets):.1f}%)  · 오탐 {fp}건")
    print(f"  2) 의미매핑 성공률  : {ours}/{len(gt['naming_mismatch'])} "
          f"({100*ours/len(gt['naming_mismatch']):.1f}%)")
    print(f"  3) 자문 타당성      : 전문가 5인 리커트 평가(정성, 별도 수행)")

    hr("산출물")
    for p in (BIM, SPEC, REPORT, BCF):
        print("  -", os.path.basename(p))


if __name__ == "__main__":
    main()
