// 固定的只读/回放入口。忽略命令行额外参数，不允许打开实机路径。
process.argv.splice(2, process.argv.length, '--skydive');
await import('../bettergi-mcp.mjs');
