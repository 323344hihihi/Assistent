"""RAG 可选包。 

关键：import rag.retriever 会先执行本文件。这里自己吞掉依赖缺失， 

把「是否可用」变成布尔标记，保证包本身永远能导入成功—— 

主程序不受 RAG 依赖影响；想看能不能用，读 AVAILABLE 即可。 

""" 

try: 

    from .retriever import RAGStore 

    AVAILABLE = True 

    IMPORT_ERROR = None 

except ImportError as exc: 

    RAGStore = None 

    AVAILABLE = False 

    IMPORT_ERROR = str(exc) 

except Exception as exc: 

    RAGStore = None 

    AVAILABLE = False 

    IMPORT_ERROR = '%s: %s' % (type(exc).__name__, exc) 

  

  

def missing_hint(): 

    """依赖缺失时给用户的友好提示，比抛异常清楚。""" 

    if AVAILABLE: 

        return 'RAG 可用。' 

    return ('RAG 功能不可用（原因：%s）。安装依赖后可启用：' 

            'pip install chromadb sentence-transformers' % IMPORT_ERROR) 

  

  

__all__ = ['RAGStore', 'AVAILABLE', 'IMPORT_ERROR', 'missing_hint'] 