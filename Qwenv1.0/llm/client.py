"""LLM 调用层。 

  

原理（零基础）：大语言模型是「续写机器」，给它一段文字它预测下一个词直到写完。 

它不知道你私人的日记/待办，也可能编造（幻觉）。所以把相关资料塞进 prompt， 

让它照着回答——这就是 RAG（检索增强生成）。本文件负责「生成」， 

rag/retriever.py 负责「检索」。 

  

用法：LLM 是 HTTP 接口（API），调用发一个 POST，body 是 JSON： 

    {"model": ..., "messages": [{"role":"system",...},{"role":"user",...}], 

     "temperature": 0.3} 

messages 的 role：system 设定身份规则（优先级最高），user 用户的话， 

assistant 模型上一轮回答（多轮才用）。 

用 OpenAI 兼容格式：DeepSeek、通义、本地 Ollama 都是同一套接口， 

只改 base_url 和 model 就能换服务商。密钥走环境变量 OPENAI_API_KEY， 

绝不写进代码或提交 Git。openai 包只是把 HTTP 请求封装成函数调用。 

""" 

import os 

  

import config 

  

# 延迟导入：没装 openai 包时，主程序其它功能照样能用 

try: 

    from openai import OpenAI 

    AVAILABLE = True 

except ImportError: 

    OpenAI = None 

    AVAILABLE = False 

  

  

class LLMClient: 

    def __init__(self, base_url=None, model=None, api_key=None): 

        """初始化。参数不传用 config 默认值。密钥优先参数其次环境变量。""" 

        if not AVAILABLE: 

            raise RuntimeError('未安装 openai 包，请执行：pip install openai') 

        self.api_key = api_key or os.environ.get('OPENAI_API_KEY', '') or 'EMPTY' 

        self.base_url = base_url or config.LLM_BASE_URL 

        self.model = model or config.LLM_MODEL 

        self._client = OpenAI(api_key=self.api_key, base_url=self.base_url, 

                              timeout=config.LLM_TIMEOUT) 

  

    def chat(self, messages, temperature=None, max_tokens=None): 

        """最底层调用：传 messages 列表，返回回答文本。 

        temperature 控制随机性（0 稳定适合问答，0.7 有创造性）； 

        max_tokens 限制回答长度。返回结构 resp.choices[0].message.content。 

        """ 

        resp = self._client.chat.completions.create( 

            model=self.model, messages=messages, 

            temperature=config.LLM_TEMPERATURE if temperature is None else temperature, 

            max_tokens=max_tokens or config.LLM_MAX_TOKENS) 

        return resp.choices[0].message.content 

  

    def ask(self, question, system=None): 

        """单轮问答便捷方法。""" 

        from .prompts import SYSTEM_ASSISTANT 

        return self.chat([{'role': 'system', 'content': system or SYSTEM_ASSISTANT}, 

                          {'role': 'user', 'content': question}]) 

  

    def ask_with_context(self, question, context): 

        """RAG 专用：带检索资料回答。提示词模板见 prompts.py。""" 

        from .prompts import RAG_TEMPLATE 

        prompt = RAG_TEMPLATE.format(context=context, question=question) 

        return self.chat([ 

            {'role': 'system', 

             'content': '你是个严谨的个人助理，只依据提供的资料回答。'}, 

            {'role': 'user', 'content': prompt}]) 

  

  

def check_ready(): 

    """检查 LLM 是否可用。返回 (是否可用, 说明)。""" 

    if not AVAILABLE: 

        return False, '未安装 openai 包，请执行：pip install openai' 

    if not os.environ.get('OPENAI_API_KEY'): 

        return False, ('未设置 API 密钥。请设置环境变量 OPENAI_API_KEY，' 

                       '例如 PowerShell：$env:OPENAI_API_KEY="sk-xxx"') 

    return True, 'OK'