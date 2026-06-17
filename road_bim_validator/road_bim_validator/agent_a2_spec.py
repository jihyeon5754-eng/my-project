# -*- coding: utf-8 -*-
"""
agent_a2_spec.py
A2. 시방서 추출 에이전트

- 입력 : KCS(표준시방서)/KDS(설계기준) 조항 문서 (.txt)
- 참조 : 규칙 스키마(조건절/기준값/부등호), 한국어 임베딩 모델
- 출력 : 표준 규격으로 파싱된 JSON 규칙 배열 (List[SpecRule])
- 구현 : 비정형 시방서 문장을 기계 가독 규칙으로 정형화한다.
         "표층 두께는 50mm 이상이어야 한다"
         -> {"item": "...", "condition": ">=", "value": 50, "unit": "mm"}

[설계 의도]
- 프로토타입: 규칙 기반 한국어 파서(부등호 어휘 + 수치/단위 추출)로
  스키마(SPEC_RULE_JSON_SCHEMA)에 맞춰 정형화한다.
- 실서비스: LLM 에게 위 JSON Schema 를 강제(structured output)하여
  할루시네이션을 억제. ANTHROPIC_API_KEY 가 있으면 _llm_parse() 사용.
"""
from __future__ import annotations

import os
import re
from typing import List, Optional

from .schema import SpecRule

# 부등호 어휘 -> 연산자
_INEQ = [
    ("이상", ">="), ("이하", "<="),
    ("초과", ">"), ("미만", "<"),
    ("이내", "<="), ("까지", "<="),
]

# 시방서 표현 -> (키워드, 표준 항목 키, 표시 용어, 매칭 용어)
# 표시 용어(target_term): 보고/테이블 출력용 (시방서 원문 표현)
# 매칭 용어(match_term) : 의미론적 매칭용 정규화 표현 (BIM 속성명과의 유사도 안정화)
_ITEM_LEXICON = [
    (("개질", "표층"), "pavement_surface_thickness",
     "개질 아스팔트(SMA) 표층 두께", "표층 두께"),
    (("표층", "두께"), "pavement_surface_thickness", "표층 두께", "표층 두께"),
    (("중간층", "두께"), "pavement_binder_thickness", "중간층 두께", "중간층 두께"),
    (("기층", "두께"), "pavement_base_thickness", "기층 두께", "기층 두께"),
    (("종단", "경사"), "road_longitudinal_grade", "종단경사", "종단경사"),
    (("횡단", "경사"), "road_cross_slope", "횡단경사", "횡단경사"),
]

_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = r"(mm|cm|m|%|MPa|kN)"


class A2SpecExtractor:
    def extract(self, spec_path: str) -> List[SpecRule]:
        with open(spec_path, "r", encoding="utf-8") as f:
            text = f.read()
        # 전처리: 비정상 개행/공백 정리 (파이프라인 1단계와 동일 정신)
        sentences = self._split_sentences(text)

        if os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("USE_LLM"):
            return self._llm_parse(sentences)  # pragma: no cover
        return self._rule_parse(sentences)

    # ---------- 전처리 ----------
    def _split_sentences(self, text: str) -> List[str]:
        text = text.replace("\u00a0", " ")
        text = re.sub(r"[ \t]+", " ", text)
        parts = re.split(r"(?<=[다\.])\s*\n|\n", text)
        return [p.strip() for p in parts if p.strip()]

    # ---------- 규칙 기반 파서 ----------
    def _classify_item(self, sent: str):
        # 가장 많은 키워드가 일치하는(=가장 구체적인) 항목을 선택
        best, best_hits = (None, None, None), 0
        for keys, item, disp, match in _ITEM_LEXICON:
            if all(k in sent for k in keys) and len(keys) > best_hits:
                best, best_hits = (item, disp, match), len(keys)
        return best

    def _rule_parse(self, sentences: List[str]) -> List[SpecRule]:
        rules: List[SpecRule] = []
        clause = ""
        for sent in sentences:
            mclause = re.match(r"^(KCS|KDS)\s*[\d\s]+", sent)
            if mclause:
                clause = mclause.group(0).strip()
            item, term, match = self._classify_item(sent)
            if not item:
                continue

            # 범위 표현: "A 이상 B 이하"
            mrange = re.search(_NUM + r"\s*" + _UNIT + r"?\s*이상.*?"
                               + _NUM + r"\s*" + _UNIT + r"\s*이하", sent)
            if mrange:
                lo, u1, hi, u2 = mrange.groups()
                rules.append(SpecRule(
                    item=item, condition="range",
                    value=float(lo), value_max=float(hi),
                    unit=u2 or u1 or "", target_term=term, match_term=match,
                    source_clause=clause, raw_text=sent))
                continue

            # 단일 부등호
            cond = None
            for kw, op in _INEQ:
                if kw in sent:
                    cond = op
                    break
            if not cond:
                continue
            mval = re.search(_NUM + r"\s*" + _UNIT, sent)
            if not mval:
                continue
            val, unit = mval.groups()
            rules.append(SpecRule(
                item=item, condition=cond, value=float(val),
                unit=unit, target_term=term, match_term=match,
                source_clause=clause, raw_text=sent))
        return rules

    # ---------- 실서비스: LLM structured output ----------
    def _llm_parse(self, sentences: List[str]) -> List[SpecRule]:  # pragma: no cover
        import json
        from anthropic import Anthropic
        from .schema import SPEC_RULE_JSON_SCHEMA
        client = Anthropic()
        sys = (
            "너는 한국 건설 표준시방서를 기계 가독 규칙으로 변환하는 파서다. "
            "오직 아래 JSON 스키마에 맞는 JSON 만 출력하라. 설명/마크다운 금지.\n"
            + json.dumps(SPEC_RULE_JSON_SCHEMA, ensure_ascii=False)
        )
        msg = client.messages.create(
            model="claude-sonnet-4-20250514", max_tokens=2000,
            system=sys,
            messages=[{"role": "user", "content": "\n".join(sentences)}],
        )
        raw = "".join(b.text for b in msg.content if b.type == "text")
        raw = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw)
        return [SpecRule(**r) for r in data["rules"]]
