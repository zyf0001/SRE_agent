from mcp.server.mcpserver import MCPServer

from agent.app.rag.hybrid import hybrid_search
from agent.app.tools.changes import recent_changes
from agent.app.tools.logs import search_logs
from agent.app.tools.metrics import service_metrics
from agent.app.tools.traces import recent_traces

mcp = MCPServer("Rootline Observability")

@mcp.tool()
async def metrics(service: str) -> dict:
    """获取某个服务的请求速率、5xx 错误率与 p95 延迟。"""
    return await service_metrics(service)

@mcp.tool()
async def logs(service: str, contains: str = "") -> dict:
    """搜索近期的结构化日志。"""
    return await search_logs(service, contains)

@mcp.tool()
async def traces(service: str) -> dict:
    """从 Jaeger 获取近期的分布式链路追踪数据。"""
    return await recent_traces(service)

@mcp.tool()
async def changes(service: str) -> dict:
    """获取近期的部署记录与 GitHub 提交。"""
    return await recent_changes(service)

@mcp.tool()
def runbooks(query: str) -> list[dict]:
    """在 runbook 与历史事故上执行混合检索。"""
    return hybrid_search(query)

if __name__ == "__main__":
    mcp.run()
