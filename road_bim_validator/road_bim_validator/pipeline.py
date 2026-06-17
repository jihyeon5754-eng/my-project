# -*- coding: utf-8 -*-
"""
pipeline.py
도로 포장 검증 데이터 파이프라인 + 멀티 에이전트 오케스트레이션.

데이터 파이프라인(4단계):
  1단계 데이터 불러오기      : BIM(.json) / 시방서(.txt) 로드, 인코딩·공백 정리
  2단계 포커스 공정 필터링   : 포장공(Pavement) 외 노이즈(토공/배수공 등) 제거
  3단계 임베딩·의미론적 검색 : 속성명 ↔ 시방서 문장 의미 매칭 (A3 내부 수행)
  4단계 스키마 기반 구조화   : BIM 설계치 vs 시방서 기준치 1:1 비교 테이블 생성

에이전트: A1(BIM 추출) → A2(시방서 추출) → A3(부합성 추론) → A4(자문)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Dict, Any

from .schema import BimObjectGraph, SpecRule, Finding
from .agent_a1_bim import A1BimExtractor
from .agent_a2_spec import A2SpecExtractor
from .agent_a3_compliance import A3ComplianceReasoner
from .agent_a4_advisor import A4Advisor

# 포장공 도메인 키워드 (2단계 필터링 기준)
_PAVEMENT_KEYWORDS = ["표층", "중간층", "기층", "보조기층", "두께", "경사",
                      "포장", "asphalt", "course", "surface", "base", "grade",
                      "slope", "thk", "thickness"]
_PAVEMENT_TYPES = {"PavementSegment", "Course"}


@dataclass
class ValidationResult:
    graph: BimObjectGraph
    rules: List[SpecRule]
    findings: List[Finding]
    advisories: List[str]
    bcf_path: str
    bcf_topics: int
    stage_log: List[str] = field(default_factory=list)
    nodes_before_filter: int = 0
    nodes_after_filter: int = 0


class RoadPavementPipeline:
    def __init__(self):
        self.a1 = A1BimExtractor()
        self.a2 = A2SpecExtractor()
        self.a3 = A3ComplianceReasoner()
        self.a4 = A4Advisor()

    # ---- 2단계: 포커스 공정 필터링 ----
    def _focus_filter(self, graph: BimObjectGraph) -> BimObjectGraph:
        keep = {}
        for nid, node in graph.nodes.items():
            blob = (node.type + " " + " ".join(map(str, node.properties.keys()))
                    + " " + str(node.properties.get("course", ""))).lower()
            is_pave = (node.type in _PAVEMENT_TYPES
                       or any(k.lower() in blob for k in _PAVEMENT_KEYWORDS))
            if is_pave:
                keep[nid] = node
        edges = [e for e in graph.edges
                 if e["from"] in keep and e["to"] in keep]
        filtered = BimObjectGraph(
            project=graph.project, schema_version=graph.schema_version,
            road_length_m=graph.road_length_m, nodes=keep, edges=edges)
        return filtered

    def validate(self, bim_json: str, spec_txt: str,
                 bcf_out: str) -> ValidationResult:
        log: List[str] = []

        # 1단계
        graph = self.a1.from_json(bim_json)
        rules = self.a2.extract(spec_txt)
        n_before = len(graph.nodes)
        log.append(f"[1단계 로드] BIM 노드 {n_before}개, 시방서 규칙 {len(rules)}개 로드")

        # 2단계
        graph = self._focus_filter(graph)
        n_after = len(graph.nodes)
        log.append(f"[2단계 필터링] 포장공 외 노이즈 제거: {n_before} → {n_after} 노드")

        # 3·4단계 (A3 내부): 의미론적 매칭 + 스키마 구조화(비교 테이블)
        findings = self.a3.reason(graph, rules)
        log.append(f"[3·4단계 추론] 조항별 판정 {len(findings)}건 생성 "
                   f"(의미론적 매칭 + 수치 비교)")

        # A4: 자문 + BCF
        advisories, topics = self.a4.run(findings, bcf_out)
        log.append(f"[A4 자문] BCF 토픽 {topics}건 출력 → {bcf_out}")

        return ValidationResult(
            graph=graph, rules=rules, findings=findings,
            advisories=advisories, bcf_path=bcf_out, bcf_topics=topics,
            stage_log=log, nodes_before_filter=n_before,
            nodes_after_filter=n_after)
