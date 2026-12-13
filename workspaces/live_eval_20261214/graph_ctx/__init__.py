"""G3 双层状态化金融图谱工作区、只读工具 API 与上下文编译器（Part 2C · Hydrogen-C）。

对外暴露标准接口：
1. 路线 2（Hydrogen / Codex 自主翻冻结图谱沙盒）：
   - build_readonly_graph_workspace(cutoff_ts, base_dir=None, snapshot_dir=None) -> Path
   - cleanup_graph_workspace(workspace_path)
   - select_frozen_snapshot(cutoff_ts, snapshot_dir=None)
2. 路线 2（DeepSeek API Function Calling 只读图谱工具）：
   - TOOL_SCHEMAS
   - list_graph_nodes(keyword="", node_type="", limit=20) -> dict
   - read_fast_node(node_name, cutoff_ts) -> dict
   - read_slow_node(node_name, max_chars=4000) -> dict
   - dispatch_graph_tool(name, arguments, cutoff_ts) -> str
3. 路线 1 自动回退兜底 & 消融对比（毫秒级上下文编译）：
   - compile_context(event, cutoff_ts, max_chars=10000, include_expectations=True, slow_only=False) -> dict
   - GraphContextCompiler / get_default_compiler / parse_cutoff_ts
"""
from .compiler import (
    GraphContextCompiler,
    compile_context,
    get_default_compiler,
    parse_cutoff_ts,
)
from .tools_api import (
    TOOL_SCHEMAS,
    dispatch_graph_tool,
    list_graph_nodes,
    read_fast_node,
    read_slow_node,
)
from .workspace_builder import (
    build_readonly_graph_workspace,
    cleanup_graph_workspace,
    select_frozen_snapshot,
)

__all__ = [
    # Route 2: Readonly Frozen Graph Sandbox
    "build_readonly_graph_workspace",
    "cleanup_graph_workspace",
    "select_frozen_snapshot",
    # Route 2: DeepSeek Function Calling Read-Only Tools
    "TOOL_SCHEMAS",
    "list_graph_nodes",
    "read_fast_node",
    "read_slow_node",
    "dispatch_graph_tool",
    # Route 1 Fallback & Ablation Compiler
    "GraphContextCompiler",
    "compile_context",
    "get_default_compiler",
    "parse_cutoff_ts",
]
