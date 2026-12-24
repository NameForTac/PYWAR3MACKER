# Runtime SDK 单点交付目录（Open-Core 边界）

本目录用于承接由闭源核心仓库单向发布的签名运行时二进制包与公开接口存根：

- `bin/`：闭源签名二进制载荷落盘位（已被 `.gitignore` 忽略，不进入对外 Git 源码历史）。
- `stubs/`：公开 Python `.pyi` / LuaLS `---@meta` 类型声明存根。
- `BINARY_RUNTIME_NOTICE.md`：闭源运行时二进制再分发与使用声明。
