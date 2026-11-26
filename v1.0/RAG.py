import chromadb
from sentence_transformers import SentenceTransformer

# 1. 初始化嵌入模型和向量数据库
embedding_model = SentenceTransformer('all-MiniLM-L6-v2') # 本地轻量级模型
client = chromadb.Client()
collection = client.create_collection(name="my_assistant_db")

# 2. 离线数据准备：读取你之前写的 Docs.txt 并存入向量库
def add_docs_to_rag(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        # 假设你的文档是用 '---' 分隔的多个事件
        content = f.read()
        chunks = content.split('---') 
        
        for i, chunk in enumerate(chunks):
            if chunk.strip(): # 过滤空块
                # 生成向量
                embedding = embedding_model.encode(chunk).tolist()
                # 存入数据库
                collection.add(
                    embeddings=[embedding],
                    documents=[chunk],
                    ids=[f"doc_{i}"]
                )

# 3. 在线查询处理：用户提问并获取回答
def rag_query(user_question):
    # 3.1 将用户问题向量化
    query_embedding = embedding_model.encode(user_question).tolist()
    
    # 3.2 检索最相关的 Top 2 个文本块
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=2
    )
    
    # 3.3 提取检索到的上下文
    context = "\n".join(results['documents'][0])
    
    # 3.4 组装提示词（这里你可以接入你调用的 LLM API）
    prompt = f"""请根据以下参考资料回答用户的问题。如果资料中没有答案，请说不知道。
    参考资料：
    {context}
    
    用户问题：{user_question}
    """
    
    # 3.5 调用 LLM 生成回答（伪代码，需替换为你实际调用的 API）
    # final_answer = call_llm_api(prompt)
    print(f"--- 组装后的 Prompt ---\n{prompt}")
    # return final_answer

# 测试运行
# add_docs_to_rag('Docs.txt')
# rag_query("我上周三记录了什么事件？")