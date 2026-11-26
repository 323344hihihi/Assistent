"""RAG 检索层。 

  

原理（零基础）：LLM 不知道你日记内容，所以每次提问先把相关内容塞进 prompt。 

    第1步 建库（离线）：每篇日记用嵌入模型变成「向量」（一串数字，语义坐标， 

            意思相近的文本坐标也相近），存进本地向量库 Chroma。 

    第2步 检索（每次提问）：把问题也变成向量，找库里距离最近的几段（近=相关）。 

    第3步 生成：找到的文本 + 问题拼成 prompt 交给 LLM 照资料回答。 

本文件负责第1、2步和拼 prompt；第3步交给 llm/client.py。 

依赖：pip install chromadb sentence-transformers 

""" 

import chromadb 

from sentence_transformers import SentenceTransformer 

  

import config 

  

AVAILABLE = True 

  

  

class RAGStore: 

    def __init__(self): 

        # PersistentClient：数据存本地文件夹，重启不用重建 

        self.client = chromadb.PersistentClient(path=str(config.DATA_DIR / 'chroma')) 

        self.collection = self.client.get_or_create_collection( 

            name=config.RAG_COLLECTION) 

        self.model = SentenceTransformer(config.EMBED_MODEL) 

  

    def rebuild(self, docs): 

        """全量重建向量库。docs=[(id, 文本), ...]。 

        个人数据量小，全量重建比增量同步简单可靠。返回写入条数。""" 

        if self.collection.count() > 0: 

            self.client.delete_collection(config.RAG_COLLECTION) 

        self.collection = self.client.create_collection(name=config.RAG_COLLECTION) 

        if not docs: 

            return 0 

        ids = [str(i) for i, _ in docs] 

        texts = [t for _, t in docs] 

        embeddings = self.model.encode(texts).tolist() 

        self.collection.add(embeddings=embeddings, documents=texts, ids=ids) 

        return len(docs) 

  

    def search(self, question, top_k=None): 

        """检索：返回与问题语义最接近的 top_k 段原文。""" 

        top_k = top_k or config.RAG_TOP_K 

        if self.collection.count() == 0: 

            return [] 

        q_emb = self.model.encode([question]).tolist() 

        res = self.collection.query(query_embeddings=q_emb, n_results=top_k) 

        return res['documents'][0] 

  

    def build_prompt(self, question, top_k=None): 

        """检索 + 拼 prompt，但不调 LLM（便于先检查检索质量）。""" 

        from llm.prompts import RAG_TEMPLATE 

        context = '\n---\n'.join(self.search(question, top_k)) 

        return RAG_TEMPLATE.format(context=context, question=question)