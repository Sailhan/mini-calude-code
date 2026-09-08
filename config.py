



from typing import Literal, TypeAlias


EMBEDDING_MODEL_NAME = "qwen3.7-text-embedding"
LLM_MODEL_NAME = "qwen3.7-flash-2026-07-15"
API_KEY = "sk-7eca9c4e26d74663875b5e8657910df3"
BASE_URL = "https://llm-1en0htcabsyntmyi.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"


DEST : TypeAlias = Literal["parser", "executor", "printer"]
FUNC : TypeAlias = Literal["execute_tool", "print_header", "print_assistant_text", "print_agent_header", "print_tool_call", "print_tool_result", "print_think_text", "print_info", "print_confirmation"]

MODEL_CONTEXT_WINDOW = 131072
EFFECTIVE_WINDOW = MODEL_CONTEXT_WINDOW - 20000


# import openai


# client = openai.OpenAI(
#     api_key=API_KEY,
#     base_url=BASE_URL,
# )

# completion = client.chat.completions.create(
#     model=LLM_MODEL_NAME,
#     messages=[
#         {"role": "system", "content": "You are a helpful assistant."},
#         {"role": "user", "content": "你是谁？"},
#     ]
# )
# print(completion.model_dump_json())