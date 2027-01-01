# md-link-check

> 零依赖的 Markdown 链接检查工具，适合直接放进 CI。

[![CI](https://github.com/LceAn/md-link-check/actions/workflows/test.yml/badge.svg)](https://github.com/LceAn/md-link-check/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](#快速开始)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) · 简体中文

`md-link-check` 可以直接在 CI 检查外部链接，也能离线检查文件、图片和 Markdown 标题。整理项目目录时，可以先查谁引用了旧页面，再看移动后需要改哪些路径。基础命令只用 Python 标准库。

## 离线检查项目文档

提交前运行 `python md_link_check.py --offline --root . README.md README.zh-CN.md`。传入目录会递归检查 Markdown。增加 `--format json` 可获取含文件、行号、目标及原因的列表。退出码 0 表示通过，1 表示发现问题，2 表示输入错误。

离线模式不会发起网络请求。相对链接按当前文档定位，以斜杠开头的路径和标准输入以项目根目录为基准，越界路径会报告错误。支持本地图片、转义文件名、井号标题锚点和重复标题后缀，跳过围栏代码块和单行行内代码。单行引用定义按定义行检查一次。暂未覆盖跨行定义、HTML 锚点、下划线标题及自定义锚点插件。

## 迁移前先看影响

```bash
python md_link_check.py --offline . --backlinks README.md
python md_link_check.py --offline . --backlinks README.md --move-to docs/overview.md --format json
```

第一个命令查找指向页面的显式路径。第二个命令预演移动，同时检查该页指向其他文件的链接。两个命令都只读，接受一个目录作为根。结果包含原文件、从 1 开始的行列号、原路径长度 `length` 和建议路径 `pathOnly`。位置按 Unicode 码点计，保留原有查询参数、片段和标题。同一行多处修改要从右往左处理。默认每页 20 条，`--limit` 可设为 1 到 50。将 `next` 传给 `--offset` 获取下一页。操作成功返回 0。

## 可选的本地 MCP

```bash
python -m pip install ".[mcp]"
md-link-check-mcp .
```

客户端用 stdio 启动 `md-link-check-mcp`，唯一参数为选定项目的绝对目录。先读取 `docs://workspace/summary` 了解范围，再用 `docs_search` 按路径和标题锚点检索，用 `docs_check` 查问题，用 `docs_backlinks` 查引用，最后用 `docs_move_preview` 预演。服务器只读取启动时的快照，编辑后要重启。工具输出会显示相对路径和部分标题锚点，请选择可向当前客户端公开的本地目录。

迁移预览只处理能定位的路径，包含带失效锚点的现有文件。普通离线检查还会报告找不到的目标。索引按大小写区分路径，跳过点开头的名称、非通用文件名、符号链接、目录联接及常见依赖和构建目录。建议对稳定的项目副本使用。上限为 40,000 项、2,000 篇 Markdown、单篇 2 MiB、合计 24 MiB、单行 32,768 个字符和 100,000 个链接。超限请缩小范围。

## 功能特性

- 提取 Markdown 中的行内链接（`[text](https://...)`），默认检查 HTTP(S) 地址。
- 自动去掉提取结果末尾的标点（`.,;:!?` 以及全角标点）。
- 跨文件全局去重，同一个 URL 只请求一次。
- 先发 `HEAD` 请求，服务端返回 `405` 或 `501` 时自动回退到 `GET`。
- 可通过 `--workers` 启用线程池并发检查。
- 支持读取文件，也支持从标准输入读取（参数写 `-`）。
- 每个失效位置都会以 `BROKEN <file>: <url> -> <status> <reason>` 的格式输出到 stderr。
- 全部链接正常时退出码为 `0`，存在失效链接时为 `1`。

## 快速开始

需要 Python 3.10 或更高版本，无运行时依赖。

在源码目录安装：

```bash
python -m pip install .
md-link-check --offline .
```

也可以直接从源码运行：

```bash
git clone https://github.com/LceAn/md-link-check.git
cd md-link-check
python md_link_check.py README.md
python md_link_check.py --skip-local --workers 8 README.md README.zh-CN.md
cat README.md | python md_link_check.py -
```

## 使用

```text
python md_link_check.py [options] paths [paths ...]
```

| 参数 | 说明 | 默认值 |
| --- | --- | --- |
| `paths` | 要扫描的一个或多个 Markdown 文件；写 `-` 表示从标准输入读取 | 必填 |
| `--skip-local` | 跳过主机为 localhost 或回环 IP 的链接 | 关闭 |
| `--timeout` | 单个请求的超时秒数 | `8.0` |
| `--user-agent` | 请求携带的 `User-Agent` | `md-link-check/0.3` |
| `--workers` | 并发请求数，最小为 `1` | `1` |

响应状态码大于等于 `400`，或请求在网络层失败（状态记为 `0`），都算失效链接。`--workers 1` 时逐个串行请求，大于 `1` 时使用线程池。

### CI 示例

```yaml
- name: Check links
  run: python md_link_check.py --skip-local --workers 8 README.md README.zh-CN.md
```

## 项目结构

```text
md-link-check/
├── md_link_check.py            # 命令行入口与可复用的函数
├── md_doc_index.py             # 本地快照、反向链接、移动预演
├── md_link_mcp.py              # 可选 stdio 服务
├── pyproject.toml              # 包元数据、命令行脚本、Python >= 3.10
├── Makefile                    # test、build、clean
├── tests/
│   └── test_md_link_check.py   # 离线单元测试
├── .github/workflows/test.yml  # CI：单元测试与命令行冒烟测试
├── CONTRIBUTING.md
├── LICENSE
└── README.md / README.zh-CN.md
```

模块导出了 `extract_links`、`check_url`、`collect_links`、`scan` 和 `main`，可以作为库复用。

## 开发

```bash
git clone https://github.com/LceAn/md-link-check.git
cd md-link-check
make test
```

| 命令 | 作用 |
| --- | --- |
| `make test` | 运行 `python -m unittest discover -s tests -v` |
| `make build` | 用 `python -m build` 构建 sdist 和 wheel（需先执行 `pip install -e ".[dev]"`） |
| `make clean` | 清理 `build`、`dist` 和 `*.egg-info` |

测试完全离线：网络请求都用 `unittest.mock` 替换，不会访问外部站点。CI 会在 Python 3.10、3.11、3.12、3.13 上运行同样的测试命令，再执行 `python md_link_check.py --help` 做冒烟检查。

## 文档

[协作与 AI 使用指南](AGENTS.md) · [变更记录](CHANGELOG.md)

- [CONTRIBUTING.md](CONTRIBUTING.md) — 开发环境与 PR 约定

## 许可证

MIT — 见 [LICENSE](LICENSE)。