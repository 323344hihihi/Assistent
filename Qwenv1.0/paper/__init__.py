"""论文筛选器顶层包（与 core/llm/rag 平级）。 

  

main.py 只需要 from paper import triage，调用四个入口即可： 

    triage.run()        抓取 -> 门禁 -> 打分 -> 入库（返回统计） 

    triage.shortlist()  查短名单（总分达标的） 

    triage.rejected()   查被淘汰的及原因（审计假阴性） 

    triage.download()   下载短名单 PDF 

    triage.export()     导出计分卡 CSV 

  

整条管线只用标准库抓元数据/门禁/打分/入库/导 CSV； 

唯一可能用到第三方的是门禁1的语义相似度（sentence-transformers）， 

缺依赖时 gate 自动降级成关键词匹配，主流程照常跑。 

外部信号（Semantic Scholar / Hugging Face）走标准库 urllib，软降级。 

""" 

from . import triage 

  

__all__ = ['triage']