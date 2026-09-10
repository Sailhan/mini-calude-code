import asyncio
import json
import concurrent.futures
from datetime import datetime
from typing import Any, Callable
from config import DEST, FUNC
from tool_definitions import execute_tool

SAFE_TOOLS = {"read_file", "list_files", "grep_search", "web_fetch", "get_current_time"}


class ToolExecutor:
    """
        执行工具，记录工具的执行结果，
    """

    def __init__(self, router: Callable[[DEST, FUNC, Any], None], max_workers=5, time_out=30):
        self.tasks = {}  # 记录工具的 asyncio task，key是task，value是tc_id
        self.tool_call_info = {}  # key是id，value是dict，含有name，args，
        self._tool_results = {}  # 记录工具执行结果，返回给openai
        # self._tool_log = {}  # 记录工具的使用情况，名称，开始时间，结束时间
        self.timeout = time_out
        self.router = router

    def reset(self):
        self.tool_call_info.clear()
        self._tool_results.clear()

    def _add_result(self, tc_id: str, res: str) -> None:
        """添加工具执行结果"""
        self._tool_results[tc_id] = {
            "role": "tool",
            "tool_call_id": tc_id,
            "content": res
        }

    async def collect_results(self) -> list[dict]:
        # 因为工具在线程中执行，所以需要等待所有线程执行完毕，才能返回结果
        if not self.tasks:
            return list(self._tool_results.values())
        results = await asyncio.gather(*self.tasks.keys(), return_exceptions=True)
        for task, result in zip(self.tasks.keys(), results):
            tc_id = self.tasks[task]
            func_name = self.tool_call_info[tc_id]["name"]
            func_args = self.tool_call_info[tc_id]["args"]
            if isinstance(result, Exception):
                res = f"错误: {str(result)}"
            else:
                res = result
            self._add_result(tc_id, res)
            await self.router("printer", "print_tool_result", func_name, func_args, res)
        self.tasks.clear()
        return list(self._tool_results.values())


    async def execute_single(self, tc) -> str:
        """线程里执行的是这个函数，返回执行结果，可能是正常结果，也可能是错误信息，但都是str"""
        #NOTE:
        #   检查权限，首先加载用户自定义的权限，如果命中，直接返回拒绝消息
        #   检查当前模式，判断是否允许执行
        #   最后执行
        function_name = tc["function_name"]
        try:
            function_args = json.loads(tc['function_args'])
            # ── 权限闸门：执行前检查，被拒的工具调用根本不执行，拒绝消息作为工具结果返回给模型 ──
            perm = await self.router("permission_ctx", "check_permission", function_name, function_args)
            if perm["action"] == "deny":
                await self.router("printer", "print_info", f"已拒绝: {perm.get('message', '')}")
                return f"操作已拒绝: {perm.get('message', '')}"
            if perm["action"] == "confirm":
                message = perm.get("message", "")
                if await self.router("permission_ctx", "should_ask", message):
                    await self.router("printer", "print_confirmation", message)
                if not await self.router("permission_ctx", "confirm", message):
                    return "User denied this action."
            # ── 权限闸门结束 ──
            tool_res = await execute_tool(function_name, function_args)

            return tool_res
        except Exception as e:
            # end_time = datetime.now()
            # duration = (end_time - start_time).total_seconds()

            # from tool_logger import log_tool_execution
            # log_tool_execution(function_name, function_args, start_time, end_time, duration, success=False)
            return f"错误: {str(e)}"

    async def execute_tool(self, tc):
        """执行工具，这里相信传进来的参数是安全的"""
        # NOTE：这里把工具是否安全的判断给删了，暂时。
        if tc["id"] in self.tool_call_info:
            # 说明已经传过来一次了，传过来就会执行，所以执行过了。
            return
        task = asyncio.ensure_future(self.execute_single(tc))
        self.tasks[task] = tc["id"]
        self.tool_call_info[tc["id"]] = {'name': tc["function_name"], 'args': tc["function_args"], 'state': "running"}
        # self.router("printer", "print_tool_call", tc["function_name"], tc["function_args"])
        # if name in SAFE_TOOLS and tc.get('id'):
            

    # def get_early_results(self):
    #     # 获取执行的结果
    #     results = {}
    #     for future, tool_id in self.futures.items():
    #         try:
    #             result = future.result(timeout=30)
    #             results[tool_id] = result
    #         except Exception as e:
    #             results[tool_id] = {
    #                 "role": "tool",
    #                 "tool_call_id": tool_id,
    #                 "content": f"Error: {str(e)}"
    #             }
    #     self.futures.clear()
    #     return results

    # def run_all(self, tool_calls, early_results=None):
    #     early_results = early_results or {}
    #     safe_tools = []
    #     unsafe_tools = []
    #     all_results = []

    #     for tc in tool_calls.values():
    #         if tc.get('id') and tc.get('id') in early_results:
    #             all_results.append(early_results[tc['id']])
    #         elif tc.get('function_name') in SAFE_TOOLS:
    #             safe_tools.append(tc)
    #         else:
    #             unsafe_tools.append(tc)

    #     if safe_tools:  # 这里是不是又执行了一次？
    #         futures = [self.executor.submit(self.execute_single, tc) for tc in safe_tools]
    #         for future in concurrent.futures.as_completed(futures):
    #             result = future.result(timeout=30)
    #             all_results.append(result)

    #     for tc in unsafe_tools:
    #         result = self.execute_single(tc)
    #         all_results.append(result)

    #     return all_results