# -*- coding: utf-8 -*-
"""
agent_a3_compliance.py
A3. 부합성 추론 에이전트 (검증 심장부)

- 입력 : A1 출력(BIM 객체 그래프) + A2 출력(JSON 규칙 배열)
- 참조 : 판정 라벨 정의 (PASS / FAIL / REVIEW)
- 출력 : 규칙 조항별 검증 결과가 매핑된 조항별 판정 배열 (List[Finding])
- 구현 : BIM 실계측 값과 시방서 규칙을 메모리 상에서 동적 비교.
         자구가 불일치하는 속성명(영문 약어)은 의미론적 매처를 통해
         올바른 시방서 조항으로 매핑한 뒤 수치 비교를 수행한다.

판정 기준:
  PASS   : 기준 부등호를 만족
  FAIL   : 기준에 미달/초과 (위반)
  REVIEW : 매칭 신뢰도 부족 또는 데이터 부족으로 자동 판정 불가
"""
from __future__ import annotations

from numbers import Number
from typing import Dict, List, Optional, Tuple

from .schema import BimObjectGraph, BimNode, SpecRule, Finding
from .semantic import SemanticMatcher, get_matcher

MATCH_THRESHOLD = 0.30   # 이 미만이면 신뢰도 부족 -> REVIEW 후보


class A3ComplianceReasoner:
    def __init__(self, matcher: Optional[SemanticMatcher] = None):
        self.matcher = matcher or get_matcher()

    # 정량 규칙이 적용될 노드 유형
    @staticmethod
    def _is_quantitative_property(value) -> bool:
        return isinstance(value, Number) and not isinstance(value, bool)

    def _station_of(self, graph: BimObjectGraph, node: BimNode) -> str:
        seg = node
        if node.parent and node.parent in graph.nodes:
            seg = graph.nodes[node.parent]
        s = seg.properties.get("station_start")
        e = seg.properties.get("station_end")
        if s is None or e is None:
            return seg.id
        return f"STA {int(s)//1000}+{int(s)%1000:03d}~{int(e)//1000}+{int(e)%1000:03d}"

    def _compare(self, value: float, rule: SpecRule) -> Tuple[str, str]:
        c = rule.condition
        v, lo, hi, u = value, rule.value, rule.value_max, rule.unit
        if c == ">=":
            ok = v >= lo
            ev = f"BIM {v}{u} {'≥' if ok else '<'} 기준 {lo}{u}"
        elif c == "<=":
            ok = v <= lo
            ev = f"BIM {v}{u} {'≤' if ok else '>'} 기준 {lo}{u}"
        elif c == ">":
            ok = v > lo
            ev = f"BIM {v}{u} {'>' if ok else '≤'} 기준 {lo}{u}"
        elif c == "<":
            ok = v < lo
            ev = f"BIM {v}{u} {'<' if ok else '≥'} 기준 {lo}{u}"
        elif c == "range":
            ok = lo <= v <= hi
            ev = f"BIM {v}{u} {'∈' if ok else '∉'} 허용범위 [{lo}, {hi}]{u}"
        else:
            return "REVIEW", f"알 수 없는 조건({c})으로 판정 불가"
        return ("PASS" if ok else "FAIL"), ev

    def reason(self, graph: BimObjectGraph,
               rules: List[SpecRule]) -> List[Finding]:
        findings: List[Finding] = []
        rule_terms = [r.matching_text for r in rules]

        candidates = graph.courses() + graph.segments()
        for node in candidates:
            course_label = str(node.properties.get("course", ""))
            for key, val in node.properties.items():
                if key in ("course", "station_start", "station_end"):
                    continue
                if not self._is_quantitative_property(val):
                    continue

                bim_name = (course_label + " " + key).strip()
                idx, score = self.matcher.best_match(bim_name, rule_terms)
                if idx < 0:
                    continue

                rule = rules[idx]
                if score < MATCH_THRESHOLD:
                    findings.append(Finding(
                        node_id=node.id, rule=rule, matched_property=key,
                        match_score=score, bim_value=float(val),
                        status="REVIEW",
                        evidence=f"속성 '{key}' 의 시방서 조항 매칭 신뢰도 부족(유사도 {score})",
                        station=self._station_of(graph, node)))
                    continue

                status, ev = self._compare(float(val), rule)
                findings.append(Finding(
                    node_id=node.id, rule=rule, matched_property=key,
                    match_score=score, bim_value=float(val),
                    status=status, evidence=ev,
                    station=self._station_of(graph, node)))
        return findings
