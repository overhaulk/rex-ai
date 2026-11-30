# Third Party License Inventory

REX-AI source code, the bundled C fixture sources, and the fixture-derived reports and data in this distribution are released under the project’s [MIT license](LICENSE).

The release archive contains source, tests, documentation, the benchmark snapshot, and example outputs. Users obtain each external tool, package, and model separately. The inventory identifies the tools used with this release and the licenses or terms supplied by their publishers.

| Component | Role and distribution | License or terms |
| --- | --- | --- |
| CPython | Required Windows runtime, installed separately. | Python Software Foundation License and accompanying notices. [Python license](https://docs.python.org/3/license.html) |
| SQLite | Local cache and governance storage through CPython's `sqlite3` module. Supplied by the Python installation. | Public domain dedication. [SQLite copyright](https://sqlite.org/copyright.html) |
| LIEF 1.0.0 | Pinned Python dependency for PE metadata. The user installs the wheel from the package index. | Apache License 2.0. [LIEF 1.0.0 license](https://github.com/lief-project/LIEF/blob/1.0.0/LICENSE) |
| Ghidra | Headless analysis tool, installed separately. | Apache License 2.0 for Ghidra, with component notices in its distribution. [Ghidra license](https://github.com/NationalSecurityAgency/ghidra/blob/master/LICENSE) |
| Eclipse Temurin OpenJDK | JDK used with Ghidra during verification, installed separately. | GPL v2 with the Classpath Exception. [Adoptium license information](https://adoptium.net/docs/faq/#is-eclipse-temurin-free-to-use) |
| GNU GCC for MinGW | Compiles the local C fixtures. Installed separately. | GCC is GPL v3 or later. GCC runtime files bearing the exception carry the GCC Runtime Library Exception. Other toolchain components ship their own notices. [GCC licensing](https://gcc.gnu.org/onlinedocs/libstdc++/manual/license.html) |
| LM Studio | Optional local model server, installed separately. | LM Studio App Terms of Service. [App terms](https://lmstudio.ai/app-terms) |
| Qwen2.5-1.5B-Instruct GGUF | Optional model used for the live demo. Model weights are downloaded separately. | Apache License 2.0. [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) |
| `actions/checkout@v4` and `actions/setup-python@v5` | GitHub Actions dependencies referenced by the CI workflow. | MIT. [Checkout license](https://github.com/actions/checkout/blob/v4/LICENSE) · [Setup Python license](https://github.com/actions/setup-python/blob/v5/LICENSE) |
| `actions/configure-pages@v5`, `actions/upload-pages-artifact@v4`, and `actions/deploy-pages@v4` | GitHub Actions dependencies referenced by the demo deployment workflow. | MIT. [Configure Pages](https://github.com/actions/configure-pages/blob/v5/LICENSE) · [Upload Pages artifact](https://github.com/actions/upload-pages-artifact/blob/v4/LICENSE) · [Deploy Pages](https://github.com/actions/deploy-pages/blob/v4/LICENSE) |

The project credits [morluto/rea](https://github.com/morluto/rea) as an architectural reference. This release is an independent implementation.
