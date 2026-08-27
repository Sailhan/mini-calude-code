import json
import os
from datetime import datetime

LOG_FILE = "tool_execution_log.json"


def log_tool_execution(tool_name, tool_args, start_time, end_time, duration, success=True):
    log_entry = {
        "tool_name": tool_name,
        "tool_args": tool_args,
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "duration_ms": duration * 1000,
        "success": success,
        "timestamp": datetime.now().isoformat()
    }

    logs = []
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, 'r', encoding='utf-8') as f:
                logs = json.load(f)
        except:
            logs = []

    logs.append(log_entry)

    with open(LOG_FILE, 'w', encoding='utf-8') as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)