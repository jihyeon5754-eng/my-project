# -*- coding: utf-8 -*-
"""
agent_a4_advisor.py
A4. 자문 에이전트 (전문가 의사결정 보조)

- 입력 : A3 판정 결과 (List[Finding])
- 참조 : 보고서 템플릿, BCF 스키마, 도로구조규칙 지식베이스(RAG)
- 출력 : 자연어 판정 설명 + 엔지니어링 수정 제안 + BCF 파일
- 구현 : FAIL/REVIEW 항목을 집중 분석. 단순 오류 지적을 넘어,
         RAG 로 지형 조건별 완화 규정 등을 참조하여 구체적 수정 대안을 도출한다.

[설계 의도]
- 프로토타입: 보고서 템플릿 + 규칙별 RAG 스니펫으로 자문 서술문 생성.
- 실서비스: ANTHROPIC_API_KEY + USE_LLM 시 LLM 으로 서술 품질 강화.
"""
from __future__ import annotations

import os
from typing import List, Tuple

from .schema import Finding
from .bcf_writer import write_bcf


# 도로구조규칙 / KDS 지식베이스 (RAG 검색 대상)
_KNOWLEDGE_BASE = [
    {
        "keys": ["종단경사", "longitudinal", "grade"],
        "clause": "도로의 구조·시설 기준에 관한 규칙 제21조",
        "text": ("일반적으로 종단경사는 설계속도에 따른 최대값 이하로 한다. "
                 "다만 산지부 등 지형상 부득이한 경우 1~2% 범위에서 완화 적용이 "
                 "가능하며, 이때 제한길이 및 오르막차로 설치를 함께 검토한다."),
        "fix": ("설계속도 하향 또는 종단선형 완화를 검토하되, 지형 조건상 "
                "완화 규정 적용 가능성(산지부 가산)을 우선 검토할 것을 권고함."),
    },
    {
        "keys": ["횡단경사", "cross", "crossfall"],
        "clause": "KDS 44 20 00 (도로 배수)",
        "text": ("표면 배수를 위해 횡단경사는 노면 종류별 허용 범위 내에서 "
                 "설치하며, 과소 시 배수 불량, 과대 시 주행 안전성 저하가 발생한다."),
        "fix": "허용 범위 내로 횡단경사를 재설정할 것을 제안함.",
    },
    {
        "keys": ["표층", "두께", "thickness", "surface"],
        "clause": "KCS 44 50 05 (아스팔트 포장)",
        "text": ("포장 각 층의 두께는 설계 등급별 최소 두께 이상을 확보해야 하며, "
                 "표층 두께 부족 시 공용성(소성변형·피로균열) 저하가 우려된다."),
        "fix": "부족분을 보완하여 해당 층 두께를 기준값 이상으로 상향 설계할 것을 제안함.",
    },
]


class A4Advisor:
    def _retrieve(self, finding: Finding):
        haystack = (finding.rule.item + " " + finding.rule.target_term).lower()
        best, best_hit = None, 0
        for entry in _KNOWLEDGE_BASE:
            hit = sum(1 for k in entry["keys"] if k.lower() in haystack)
            if hit > best_hit:
                best, best_hit = entry, hit
        return best

    def _advise_one(self, f: Finding) -> str:
        if f.status == "PASS":
            return (f"{f.station} {f.rule.target_term}: 기준 충족 "
                    f"({f.evidence}). 조치 불요.")
        kb = self._retrieve(f)
        clause = (kb["clause"] if kb else f.rule.source_clause) or "관련 기준"
        if f.status == "REVIEW":
            return (f"{f.station} {f.rule.target_term}: 자동 판정 보류(REVIEW). "
                    f"{f.evidence}. 속성 정의 또는 단위 표기를 확인 후 재검증 요망.")
        # FAIL
        body = (f"{f.station} 구간의 '{f.rule.target_term}'(이)가 기준을 위반함. "
                f"{f.evidence}. {clause}에 의거하여 검토가 필요함.")
        if kb:
            body += f" {kb['text']} → 수정 제안: {kb['fix']}"
        return body

    def run(self, findings: List[Finding],
            bcf_out: str) -> Tuple[List[str], int]:
        advisories = [self._advise_one(f) for f in findings]

        if os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("USE_LLM"):
            advisories = self._llm_refine(findings, advisories)  # pragma: no cover

        topics = write_bcf(findings, advisories, bcf_out)
        return advisories, topics

    def _llm_refine(self, findings, advisories):  # pragma: no cover
        from anthropic import Anthropic
        client = Anthropic()
        out = []
        for f, draft in zip(findings, advisories):
            if f.status == "PASS":
                out.append(draft)
                continue
            msg = client.messages.create(
                model="claude-sonnet-4-20250514", max_tokens=400,
                system=("너는 도로 BIM 설계 검증 전문가다. 주어진 판정 근거와 "
                        "초안을 바탕으로 학위논문/실무보고서 수준의 간결한 한국어 "
                        "자문 서술문을 작성하라."),
                messages=[{"role": "user",
                           "content": f"판정: {f.status}\n근거: {f.evidence}\n"
                                      f"초안: {draft}"}],
            )
            out.append("".join(b.text for b in msg.content if b.type == "text"))
        return out
