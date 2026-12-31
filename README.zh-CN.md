# md-link-check

> 零依赖的 Markdown 链接检查工具，适合直接放进 CI。

[![CI](https://github.com/LceAn/md-link-check/actions/workflows/test.yml/badge.svg)](https://github.com/LceAn/md-link-check/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab.svg)](#快速开始)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) · 简体中文

`md-link-check` 用于扫描 Markdown 文件中的失效 `HTTP(S)` 链接。整个工具只有一个 Python 模块，只用标准库，不引入任何运行时依赖，可以直接放进 CI 流水线、提交钩子或本地终端里使用。每条失效链接都会标出所在的文件，命令退出码直接反映检查是否通过。

## 离线检查项目文档

提交前运行 `python md_link_check.py --offline --root . README.md README.zh-CN.md`。传入目录会递归检查 Markdown。增加 `--format json` 可获取含文件、行号、目标及原因的列表。退出码 0 表示通过，1 表示发现问题，2 表示输入错误。

离线模式不会发起网络请求。相对链接按当前文档定位，以斜杠开头的路径和标准输入以项目根目录为基准，越界路径会报告错误。支持本地图片、转义文件名、井号标题锚点和重复标题后缀，跳过围栏代码块和单行行内代码。暂未覆盖引用式链接、HTML 锚点、下划线标题及自定义锚点插件。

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

从 PyPI 安装：

```bash
pip install md-link-check
md-link-check README.md docs/*.md
```

也可以直接从源码运行：

```bash
git clone https://github.com/LceAn/md-link-check.git
cd md-link-check
python md_link_check.py README.md
python md_link_check.py --skip-local --workers 8 docs/*.md
cat README.md | python md_link_check.py -
```

## 使用

```text
python md_link_check.py [options] paths [paths ...]
```

| 参数 | 说明 | 默认值 |
| --- | --- | --- |
| `paths` | 要扫描的一个或多个 Markdown 文件；写 `-` 表示从标准输入读取 | 必填 |
| `--skip-local` | 跳过包含 `localhost` 或 `127.0.0.1` 的链接 | 关闭 |
| `--timeout` | 单个请求的超时秒数 | `8.0` |
| `--user-agent` | 请求携带的 `User-Agent` | `md-link-check/0.1` |
| `--workers` | 并发请求数，最小为 `1` | `1` |

响应状态码大于等于 `400`，或请求在网络层失败（状态记为 `0`），都算失效链接。`--workers 1` 时逐个串行请求，大于 `1` 时使用线程池。

### CI 示例

```yaml
- name: Check links
  run: python md_link_check.py --skip-local --workers 8 docs/*.md
```

## 项目结构

```text
md-link-check/
├── md_link_check.py            # 命令行入口与可复用的函数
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

- [CONTRIBUTING.md](CONTRIBUTING.md) — 开发环境与 PR 约定

## 许可证

MIT — 见 [LICENSE](LICENSE)。
