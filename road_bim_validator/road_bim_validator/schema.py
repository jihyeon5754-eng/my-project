# -*- coding: utf-8 -*-
"""
schema.py
도로 포장 검증 시스템에서 에이전트 간에 주고받는 데이터 구조 정의.

본 시스템은 비정형 시방서(자연어)와 준정형 BIM(영문 약어 속성)을
'상호 비교 가능한 형태'로 정제하기 위해 아래의 표준 스키마를 사용한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any


# --------------------------------------------------------------------------
# A2 출력: 시방서 규칙 (JSON 규칙 배열의 원소)
# 예) "표층 두께는 50mm 이상이어야 한다"
#     -> {"item": "pavement_surface_thickness", "condition": ">=", "value": 50, "unit": "mm"}
# --------------------------------------------------------------------------
@dataclass
class SpecRule:
    item: str                      # 표준화된 항목 키 (영문 canonical)
    condition: str                 # ">=", "<=", ">", "<", "range"
    value: Optional[float] = None  # 단일 기준값
    value_max: Optional[float] = None  # condition == "range" 일 때 상한
    unit: str = ""                 # mm, %, MPa ...
    target_term: str = ""          # 시방서 원문 용어 (표시/보고용)
    match_term: str = ""           # 의미론적 매칭용 정규화 용어 (없으면 target_term 사용)
    source_clause: str = ""        # 근거 조항 (예: KCS 44 50 05 3.2)
    raw_text: str = ""             # 파싱 전 원문 문장

    @property
    def matching_text(self) -> str:
        return self.match_term or self.target_term

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------
# A1 출력: BIM 객체 그래프의 노드 (포장공 레이어 / 구간)
# --------------------------------------------------------------------------
@dataclass
class BimNode:
    id: str
    type: str                      # PavementSegment, Course ...
    properties: Dict[str, Any] = field(default_factory=dict)
    parent: Optional[str] = None


@dataclass
class BimObjectGraph:
    """객체 간 위상 관계(topology)를 포함하는 그래프 구조."""
    project: str
    schema_version: str
    road_length_m: float
    nodes: Dict[str, BimNode] = field(default_factory=dict)
    edges: List[Dict[str, str]] = field(default_factory=list)  # {from,to,rel}

    def children(self, node_id: str) -> List[BimNode]:
        kids = [e["to"] for e in self.edges if e["from"] == node_id]
        return [self.nodes[k] for k in kids if k in self.nodes]

    def courses(self) -> List[BimNode]:
        return [n for n in self.nodes.values() if n.type == "Course"]

    def segments(self) -> List[BimNode]:
        return [n for n in self.nodes.values() if n.type == "PavementSegment"]


# --------------------------------------------------------------------------
# A3 출력: 조항별 판정
# --------------------------------------------------------------------------
@dataclass
class Finding:
    node_id: str                   # 검증 대상 BIM 객체
    rule: SpecRule                 # 적용된 시방서 규칙
    matched_property: str          # 규칙에 매칭된 BIM 속성명 (의미론적 매칭 결과)
    match_score: float             # 의미론적 유사도 (0~1)
    bim_value: Optional[float]     # BIM 실계측 값
    status: str                    # PASS / FAIL / REVIEW
    evidence: str                  # 판정 근거 (수치 비교)
    station: str = ""              # 위치 정보 (BCF에 사용)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["rule"] = self.rule.to_dict()
        return d


# --------------------------------------------------------------------------
# A2 강제 출력 스키마 (LLM 사용 시 structured output 으로 부여)
# --------------------------------------------------------------------------
SPEC_RULE_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "rules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "item": {"type": "string"},
                    "condition": {"enum": [">=", "<=", ">", "<", "range"]},
                    "value": {"type": ["number", "null"]},
                    "value_max": {"type": ["number", "null"]},
                    "unit": {"type": "string"},
                    "target_term": {"type": "string"},
                    "source_clause": {"type": "string"},
                },
                "required": ["item", "condition", "value", "unit", "target_term"],
            },
        }
    },
    "required": ["rules"],
}
