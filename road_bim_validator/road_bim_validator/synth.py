# -*- coding: utf-8 -*-
"""
synth.py
벤치마크 합성 데이터 생성.

- BIM 테스트 모델: 연장 3.0km 단구간 포장 도로 (구간 100m 간격, 30구간)
  각 구간: 표층/중간층/기층 + 종단/횡단경사. (IFC4X3 추출 객체 그래프를 .json 으로 표현)
- 인공 설계 오류 20개소 주입:
    · 포장 두께 미달        : 10개소  (정답 FAIL)
    · 종단경사 기준 초과     :  5개소  (정답 FAIL)
    · 상호 모순 속성 명칭     :  5개소  (영문 약어, 값은 정상 → 정답 PASS, 의미매핑 시험)
- 필터링 시연용 노이즈(토공/배수공) 노드 포함.
- 검증 시방서: KCS 44 00 00 / KDS 발췌 텍스트.
"""
from __future__ import annotations

import json
import random
from typing import Dict, Any, Tuple

random.seed(7)

SPEC_TEXT = """KCS 44 50 05 아스팔트 포장
개질 아스팔트(SMA) 표층의 두께는 50mm 이상이어야 한다.
중간층의 두께는 60mm 이상이어야 한다.
기층의 두께는 150mm 이상으로 한다.

KDS 44 30 00 도로 기하구조
도로의 최대 종단경사는 8% 이하로 한다.
횡단경사는 1.5% 이상 2.0% 이하로 설치한다.
"""

# (course 한글명, 기본두께, 기준)
_COURSES = [("표층", 53, 50), ("중간층", 65, 60), ("기층", 160, 150)]
N_SEG = 30
SEG_LEN = 100


def generate() -> Tuple[Dict[str, Any], str, Dict[str, list]]:
    nodes = []
    edges = []
    gt = {"thickness_fail": [], "slope_fail": [], "naming_mismatch": []}

    # 오류 주입 대상 구간 배정 (서로 겹치지 않게)
    thickness_segs = list(range(1, 11))     # 1~10 : 두께 미달
    slope_segs = list(range(11, 16))        # 11~15: 종단경사 초과
    naming_segs = list(range(16, 21))       # 16~20: 속성명 불일치

    for i in range(1, N_SEG + 1):
        seg_id = f"SEG_{i:03d}"
        grade = round(random.uniform(2.0, 6.0), 1)   # 정상 종단경사
        cross = round(random.uniform(1.6, 1.9), 2)   # 정상 횡단경사
        if i in slope_segs:                           # 종단경사 초과 주입
            grade = round(random.uniform(8.5, 10.5), 1)
            gt["slope_fail"].append(seg_id)
        nodes.append({
            "id": seg_id, "type": "PavementSegment",
            "properties": {"station_start": (i - 1) * SEG_LEN,
                           "station_end": i * SEG_LEN,
                           "종단경사_%": grade, "횡단경사_%": cross},
        })

        for ci, (cname, base_thk, req) in enumerate(_COURSES):
            cid = f"{seg_id}_{cname}"
            thk = base_thk
            props: Dict[str, Any] = {"course": cname, "두께_mm": thk,
                                     "재료": "아스팔트"}
            # 두께 미달 주입: 해당 구간의 한 층만
            if i in thickness_segs and ci == ((i - 1) % 3):
                thk = req - random.choice([5, 8, 10, 12])
                props["두께_mm"] = thk
                gt["thickness_fail"].append(cid)
            # 속성명 불일치 주입: 표층을 영문 약어 키로 (값은 정상)
            if i in naming_segs and cname == "표층":
                props = {"MOD_ASPHALT_SURFACE_THK": 52}  # 한글 라벨/재료 제거
                gt["naming_mismatch"].append(cid)
            nodes.append({"id": cid, "type": "Course",
                          "parent": seg_id, "properties": props})
            edges.append({"from": seg_id, "to": cid, "rel": "hasCourse"})

    # --- 필터링 시연용 노이즈 (포장공 무관 도메인) ---
    for k in range(1, 9):
        nid = f"EARTH_{k:03d}"
        nodes.append({"id": nid, "type": "EarthworkSegment",
                      "properties": {"절토량_m3": random.randint(500, 2000),
                                     "성토량_m3": random.randint(300, 1500)}})
    for k in range(1, 7):
        nid = f"DRAIN_{k:03d}"
        nodes.append({"id": nid, "type": "DrainageStructure",
                      "properties": {"관경_mm": random.choice([600, 800, 1000])}})

    bim = {"project": "대산당진 시험구간", "schema": "IFC4X3",
           "road_length_m": N_SEG * SEG_LEN, "nodes": nodes, "edges": edges}

    # REVIEW 라벨 시연용: 의미 신호가 약한 불명확 속성명 1개소 (자동 판정 보류)
    bim["nodes"].append({"id": "SEG_030_불명", "type": "Course",
                         "parent": "SEG_030",
                         "properties": {"UNDEF_LAYER_X1": 48}})
    bim["edges"].append({"from": "SEG_030", "to": "SEG_030_불명",
                         "rel": "hasCourse"})
    return bim, SPEC_TEXT, gt


def write_files(bim_path: str, spec_path: str, gt_path: str) -> Dict[str, list]:
    bim, spec, gt = generate()
    with open(bim_path, "w", encoding="utf-8") as f:
        json.dump(bim, f, ensure_ascii=False, indent=2)
    with open(spec_path, "w", encoding="utf-8") as f:
        f.write(spec)
    with open(gt_path, "w", encoding="utf-8") as f:
        json.dump(gt, f, ensure_ascii=False, indent=2)
    return gt


if __name__ == "__main__":
    gt = write_files("bim_road_model.json", "kcs_44_00_00.txt", "ground_truth.json")
    print("생성 완료:", {k: len(v) for k, v in gt.items()})
