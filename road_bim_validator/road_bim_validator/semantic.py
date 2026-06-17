# -*- coding: utf-8 -*-
"""
semantic.py
파이프라인 3단계: 임베딩 및 의미론적 검색.

BIM 속성명(영문 약어, 예: MOD_ASPHALT_SURFACE_THK)과
시방서 자연어 문장(예: "개질 아스팔트(SMA) 표층 두께")은 단순 자구 일치로는
비교가 불가능하다. 두 텍스트를 동일 벡터 공간에 투영하고 코사인 유사도로
가장 문맥이 유사한 시방서 기준 조항을 찾는다.

[설계 의도]
- SemanticMatcher 추상 인터페이스를 두고 구현체를 교체 가능하게 한다.
- 실서비스: KoSBERT 계열 한국어 임베딩 모델(SbertMatcher).
- 프로토타입(오프라인): 도메인 별칭 사전 + 문자 n-gram 코사인 유사도
  기반의 LexicalSemanticMatcher 로 동일 인터페이스를 만족한다.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import List, Tuple, Optional


# 영문 약어 / 현장 용어 -> 한국어 시방서 개념으로의 도메인 별칭 사전
# (실서비스에서는 임베딩이 대부분 흡수하지만, 약어 분해 정확도를 위해 병용)
ALIAS_MAP = {
    "mod": "개질",
    "modified": "개질",
    "sma": "개질 아스팔트",
    "asphalt": "아스팔트",
    "asp": "아스팔트",
    "surface": "표층",
    "surf": "표층",
    "wearing": "표층",
    "binder": "중간층",
    "inter": "중간층",
    "intermediate": "중간층",
    "base": "기층",
    "subbase": "보조기층",
    "thk": "두께",
    "thickness": "두께",
    "depth": "두께",
    "grade": "종단경사",
    "longitudinal": "종단경사",
    "slope": "경사",
    "cross": "횡단경사",
    "crossfall": "횡단경사",
    "camber": "횡단경사",
}


def _expand_tokens(name: str) -> str:
    """영문 약어 속성명을 한국어 개념 토큰열로 확장한다.
    예: 'MOD_ASPHALT_SURFACE_THK' -> '개질 아스팔트 표층 두께'
    """
    raw = re.split(r"[_\-\s/]+", name.strip())
    out: List[str] = []
    for tok in raw:
        if not tok:
            continue
        key = tok.lower()
        out.append(ALIAS_MAP.get(key, tok))
    return " ".join(out)


def _char_ngrams(text: str, n: int = 2) -> Counter:
    text = re.sub(r"\s+", "", text)
    grams = [text[i:i + n] for i in range(max(0, len(text) - n + 1))]
    return Counter(grams)


def _cosine(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    dot = sum(a[g] * b[g] for g in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class SemanticMatcher:
    """추상 인터페이스."""
    def best_match(self, bim_property_name: str,
                   candidate_terms: List[str]) -> Tuple[int, float]:
        raise NotImplementedError


class LexicalSemanticMatcher(SemanticMatcher):
    """오프라인 기본 구현: 약어 확장 + 문자 n-gram 코사인 + 토큰 자카드 혼합."""

    def __init__(self, ngram: int = 2):
        self.ngram = ngram

    def _score(self, bim_text: str, term: str) -> float:
        expanded = _expand_tokens(bim_text)
        # (1) 문자 n-gram 코사인 (의미 임베딩 근사)
        cos = _cosine(_char_ngrams(expanded, self.ngram),
                      _char_ngrams(term, self.ngram))
        # (2) 한국어 개념 토큰 자카드 (표층/두께 등 핵심어 일치 보강)
        bt = set(expanded.split())
        tt = set(re.findall(r"[가-힣]+", term))
        jac = len(bt & tt) / len(bt | tt) if (bt | tt) else 0.0
        return 0.6 * cos + 0.4 * jac

    def best_match(self, bim_property_name: str,
                   candidate_terms: List[str]) -> Tuple[int, float]:
        best_i, best_s = -1, -1.0
        for i, term in enumerate(candidate_terms):
            s = self._score(bim_property_name, term)
            if s > best_s:
                best_i, best_s = i, s
        return best_i, round(best_s, 3)


class SbertMatcher(SemanticMatcher):
    """실서비스용: 한국어 SBERT 임베딩 + 코사인 유사도.

    설치 시에만 동작. (sentence-transformers, 예: 'jhgan/ko-sroberta-multitask')
    인터페이스는 LexicalSemanticMatcher 와 동일하므로 그대로 교체 가능하다.
    """
    def __init__(self, model_name: str = "jhgan/ko-sroberta-multitask"):
        from sentence_transformers import SentenceTransformer, util  # lazy
        self._util = util
        self._model = SentenceTransformer(model_name)

    def best_match(self, bim_property_name: str,
                   candidate_terms: List[str]) -> Tuple[int, float]:
        query = _expand_tokens(bim_property_name)
        emb_q = self._model.encode(query, convert_to_tensor=True)
        emb_c = self._model.encode(candidate_terms, convert_to_tensor=True)
        sims = self._util.cos_sim(emb_q, emb_c)[0]
        idx = int(sims.argmax())
        return idx, round(float(sims[idx]), 3)


def get_matcher(prefer_sbert: bool = False) -> SemanticMatcher:
    """가용한 최선의 매처를 반환. SBERT 미설치 시 자동으로 경량 매처 사용."""
    if prefer_sbert:
        try:
            return SbertMatcher()
        except Exception:
            pass
    return LexicalSemanticMatcher()
