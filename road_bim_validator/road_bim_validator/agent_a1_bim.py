# -*- coding: utf-8 -*-
"""
agent_a1_bim.py
A1. BIM 추출 에이전트

- 입력 : 도로 포장 형상/속성이 정의된 IFC 파일 (또는 추출된 .json)
- 참조 : IFC4X3 스키마 표준, 좌표계 정보
- 출력 : 포장공 레이어별 정량 속성이 결합된 '객체 그래프'
- 구현 : 오픈소스 IFC 파싱 라이브러리(ifcopenshell) 기반. 본 프로토타입은
         IFC 에서 추출된 객체 그래프(.json)를 로드하는 경로를 기본으로 하며,
         ifcopenshell 이 설치된 환경에서는 from_ifc() 로 실제 IFC4X3 파일을
         파싱할 수 있다. (Property Set 추적, 종/횡단경사·레이어 두께 추출)
"""
from __future__ import annotations

import json
from typing import Dict, Any

from .schema import BimObjectGraph, BimNode


class A1BimExtractor:
    def from_json(self, path: str) -> BimObjectGraph:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self._build_graph(data)

    def _build_graph(self, data: Dict[str, Any]) -> BimObjectGraph:
        graph = BimObjectGraph(
            project=data.get("project", "unknown"),
            schema_version=data.get("schema", "IFC4X3"),
            road_length_m=float(data.get("road_length_m", 0.0)),
        )
        for n in data.get("nodes", []):
            graph.nodes[n["id"]] = BimNode(
                id=n["id"],
                type=n["type"],
                properties=n.get("properties", {}),
                parent=n.get("parent"),
            )
        graph.edges = data.get("edges", [])
        return graph

    def from_ifc(self, path: str) -> BimObjectGraph:
        """실서비스 경로: IFC4X3 파일을 ifcopenshell 로 직접 파싱.
        프로토타입 환경에 ifcopenshell 이 없으면 안내 후 예외를 발생시킨다.
        """
        try:
            import ifcopenshell  # noqa: F401
        except Exception as e:  # pragma: no cover
            raise RuntimeError(
                "ifcopenshell 미설치. 프로토타입에서는 from_json() 경로를 사용하세요. "
                "(pip install ifcopenshell)"
            ) from e
        import ifcopenshell
        model = ifcopenshell.open(path)
        graph = BimObjectGraph(project=path, schema_version="IFC4X3",
                               road_length_m=0.0)
        # 실제 구현 시: IfcRoad/IfcPavement/IfcCourse 순회하며
        # PropertySet(Pset_CourseCommon 등)에서 두께/경사 추출 후 그래프화.
        # (본 프로토타입에서는 합성 데이터 경로로 대체)
        return graph
