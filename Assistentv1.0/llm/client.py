"""LLM 调用层（OpenAI 兼容协议）。

云端与本地共用同一套接口：DeepSeek / 通义 / 本地 Ollama 都走
chat/completions，只改 base_url 与 model 即可切换。
区别只在鉴权：
  - config.LLM_MODE == "cloud"：需要 API key（环境变量，见 config.LLM_API_KEY_ENV）
  - config.LLM_MODE == "local"：本地 Ollama 不需要 key，用占位符即可

密钥只从环境变量读，绝不写进代码或落盘。openai 包是可选依赖，
没装时其它功能（课表/待办/日记/论文抓取）照常可用。
"""
import json
import os
import re

import config

# 延迟导入：没装 openai 包时，主程序其它功能照样能用
try:
    from openai import OpenAI
    AVAILABLE = True
except ImportError:
    OpenAI = None
    AVAILABLE = False


def _api_key():
    """云端读环境变量；本地用占位符。返回 (key, 是否齐备)。"""
    if getattr(config, 'LLM_MODE', 'cloud') == 'local':
        return 'EMPTY', True
    key = os.environ.get(getattr(config, 'LLM_API_KEY_ENV', 'OPENAI_API_KEY'), '')
    return key, bool(key)


class LLMClient:
    def __init__(self, base_url=None, model=None, api_key=None):
        """初始化。参数不传用 config 默认值。"""
        if not AVAILABLE:
            raise RuntimeError('未安装 openai 包，请执行：pip install openai')
        if api_key is None:
            api_key, ok = _api_key()
            if not ok:
                raise RuntimeError(
                    '未设置 API 密钥。请设置环境变量 %s'
                    % getattr(config, 'LLM_API_KEY_ENV', 'OPENAI_API_KEY'))
        self.api_key = api_key
        self.base_url = base_url or config.LLM_BASE_URL
        self.model = model or config.LLM_MODEL
        self.mode = getattr(config, 'LLM_MODE', 'cloud')
        self._client = OpenAI(api_key=self.api_key, base_url=self.base_url,
                              timeout=config.LLM_TIMEOUT)

    def chat(self, messages, temperature=None, max_tokens=None):
        """最底层调用：传 messages 列表，返回回答文本。"""
        resp = self._client.chat.completions.create(
            model=self.model, messages=messages,
            temperature=config.LLM_TEMPERATURE if temperature is None else temperature,
            max_tokens=max_tokens or config.LLM_MAX_TOKENS)
        return resp.choices[0].message.content

    def chat_json(self, messages, temperature=None, max_tokens=None):
        """调用并把回答解析为 JSON。失败返回 (None, 原始文本)。

        对「要求严格 JSON 输出」的任务，采用：系统提示强调只输出 JSON +
        正则提取首个 {..} 块 + json.loads 容错，保证下游稳定。
        """
        raw = self.chat(messages, temperature=temperature, max_tokens=max_tokens)
        return extract_json(raw), raw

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


def extract_json(text):
    """从模型回答里提取第一个 JSON 对象并解析。失败返回 None。"""
    if not text:
        return None
    # 优先尝试直接解析（模型可能直接给出纯 JSON）
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        pass
    # 回退：提取首个 { ... } 块
    m = re.search(r'\{[\s\S]*\}', text)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except (ValueError, TypeError):
        return None


def check_ready():
    """检查 LLM 是否可用。返回 (是否可用, 说明)。"""
    if not AVAILABLE:
        return False, '未安装 openai 包，请执行：pip install openai'
    if getattr(config, 'LLM_MODE', 'cloud') == 'local':
        return True, ('本地模式（%s），无需 API key。请确认 Ollama 已启动且模型 %s 已拉取。'
                      % (config.LLM_BASE_URL, config.LLM_MODEL))
    key, ok = _api_key()
    if not ok:
        return False, ('未设置 API 密钥。请设置环境变量 %s，'
                       '例如 PowerShell：$env:%s="sk-xxx"'
                       % (config.LLM_API_KEY_ENV, config.LLM_API_KEY_ENV))
    return True, ('云端模式 OK：%s / %s' % (config.LLM_BASE_URL, config.LLM_MODEL))
