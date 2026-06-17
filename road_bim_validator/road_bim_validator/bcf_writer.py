# -*- coding: utf-8 -*-
"""
bcf_writer.py
BCF(BIM Collaboration Format) 2.1 파일 생성기.

오류 위치 정보 + A4 자문 의견을 결합하여 실무 BIM 소프트웨어와 연동
가능한 표준 협업 포맷(.bcfzip)으로 내보낸다.

BCF 2.1 구조:
  bcf.version
  <topic-guid>/markup.bcf   (Topic + Comment)
"""
from __future__ import annotations

import uuid
import zipfile
from datetime import datetime, timezone
from typing import List
from xml.sax.saxutils import escape

from .schema import Finding

_AUTHOR = "RoadBIMValidator (A4 Advisor)"

_BCF_VERSION = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Version VersionId="2.1" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
    '  <DetailedVersion>2.1</DetailedVersion>\n'
    '</Version>\n'
)


def _markup(topic_guid: str, comment_guid: str, title: str,
            description: str, comment: str, status: str) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    topic_status = "Closed" if status == "PASS" else "Open"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Markup xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
        f'  <Topic Guid="{topic_guid}" TopicType="Issue" '
        f'TopicStatus="{topic_status}">\n'
        f'    <Title>{escape(title)}</Title>\n'
        f'    <Priority>{"High" if status == "FAIL" else "Normal"}</Priority>\n'
        f'    <CreationDate>{now}</CreationDate>\n'
        f'    <CreationAuthor>{escape(_AUTHOR)}</CreationAuthor>\n'
        f'    <Description>{escape(description)}</Description>\n'
        '  </Topic>\n'
        f'  <Comment Guid="{comment_guid}">\n'
        f'    <Date>{now}</Date>\n'
        f'    <Author>{escape(_AUTHOR)}</Author>\n'
        f'    <Comment>{escape(comment)}</Comment>\n'
        '  </Comment>\n'
        '</Markup>\n'
    )


def write_bcf(findings: List[Finding], advisories: List[str],
              out_path: str) -> int:
    """FAIL/REVIEW 판정 항목을 BCF 토픽으로 기록. 작성한 토픽 수를 반환."""
    issues = [(f, a) for f, a in zip(findings, advisories)
              if f.status in ("FAIL", "REVIEW")]
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bcf.version", _BCF_VERSION)
        for f, advisory in issues:
            tg, cg = str(uuid.uuid4()), str(uuid.uuid4())
            title = f"[{f.status}] {f.rule.target_term} @ {f.station}"
            desc = f"{f.evidence} (근거: {f.rule.source_clause or 'KCS/KDS'})"
            z.writestr(f"{tg}/markup.bcf",
                       _markup(tg, cg, title, desc, advisory, f.status))
    return len(issues)
