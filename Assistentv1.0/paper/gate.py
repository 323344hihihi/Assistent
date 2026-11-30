"""阶段2 门禁：三关硬减法，淘汰明显不读的。门禁不调 LLM，用最省钱的规则。

  门禁1 真相关：标题/摘要与 PAPER_KEYWORDS 语义相似；缺嵌入模型时降级为关键词命中。
  门禁2 有贡献：摘要里是「提出方法」而非「报告某模型表现」。
  门禁3 可证伪：提到实验/基线/数字，而非纯立场文章。

每个淘汰都带原因字符串，便于审计假阴性。
"""
import re

import config

CONTRIB = re.compile(
    r'\b(we (propose|introduce|present|develop|design)|our (method|approach|framework)'
    r'|a new (method|framework|architecture|estimator))\b', re.I)
REPORT = re.compile(
    r'\b(we (show|find|observe|study|investigate|evaluate) that\s+'
    r'(gpt|llama|claude|gemini|an? llm|large language)'
    r'|a case study|we benchmark)\b', re.I)
EVIDENCE = re.compile(
    r'\b(baseline|ablation|outperform|improve|accuracy|\d+(\.\d+)?\s?%'
    r'|experiments?\s+(on|show|across)|we test)\b', re.I)

# 嵌入模型惰性加载（缺依赖时降级）
_ENC = None
_ENC_TRIED = False


def _encoder():
    global _ENC, _ENC_TRIED
    if _ENC_TRIED:
        return _ENC
    _ENC_TRIED = True
    try:
        from sentence_transformers import SentenceTransformer
        _ENC = SentenceTransformer(config.EMBED_MODEL)
    except Exception:
        _ENC = None
    return _ENC


def _anchor_text():
    """相关性锚点由用户配置的关键词拼成，改关键词即改门禁。"""
    return ' '.join(k for k in config.PAPER_KEYWORDS if k.strip())


def _similar(text):
    """语义相似度。无嵌入模型时退化为关键词命中。"""
    enc = _encoder()
    if enc is not None:
        import numpy as np
        anchor = _anchor_text()
        if not anchor:
            return True
        vecs = enc.encode([anchor, text])
        a, b = vecs[0], vecs[1]
        cos = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
        return cos >= config.PAPER_SIM_THRESHOLD

    # 降级：命中任意一个配置关键词即视为相关
    low = text.lower()
    kws = [k.lower() for k in config.PAPER_KEYWORDS if k.strip()]
    return any(k in low for k in kws)


def run_gates(p):
    """返回 (是否通过, 淘汰原因)。原因空串表示通过。"""
    text = p['title'] + '. ' + p['abstract']
    if not _similar(text):
        return False, 'gate1_offtopic'
    if not CONTRIB.search(text):
        return False, 'gate2_no_contribution'
    if REPORT.search(text) and not CONTRIB.search(text):
        return False, 'gate2_report_only'
    if not EVIDENCE.search(text):
        return False, 'gate3_not_falsifiable'
    return True, ''
