// 独立的 AI 客户端入口。禁止通过追加参数混入原版安装工具和旧的实机开关。
process.argv.splice(2, process.argv.length, '--skydive', '--local-bgi');
await import('../bettergi-mcp.mjs');
