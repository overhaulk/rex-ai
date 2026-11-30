# Deploy REX-AI on Windows

REX-AI 0.1.0 runs locally from the source archive on Windows x64. Use a project directory that your Windows account can write to. Reports, SQLite state, checkpoints, and traces are stored under `runs`.

## Verify and extract the archive

Keep `rex-ai-0.1.0.zip` and `rex-ai-0.1.0.zip.sha256` in the same folder. Run these commands in PowerShell from that folder:

```powershell
$Expected = (Get-Content -Raw .\rex-ai-0.1.0.zip.sha256).Split(' ')[0]
if ((Get-FileHash .\rex-ai-0.1.0.zip -Algorithm SHA256).Hash -ne $Expected) {
    throw 'REX-AI archive checksum mismatch.'
}
Expand-Archive .\rex-ai-0.1.0.zip -DestinationPath .\release
Set-Location .\release\rex-ai-0.1.0
python -m rex_ai --version
```

## Replay the benchmark

Install 64-bit Python 3.12 or newer. The project was verified with Python 3.13.2. Benchmark replay uses the standard library and the included environment snapshot. [Python downloads](https://www.python.org/downloads/windows/)

```powershell
.\scripts\demo.ps1 -Mode Replay
```

The script initializes governance on first use and prints the path to a new benchmark report. The JSON in the same folder has the per-task results. The seed-42 replay should match the [published sample in this archive](../examples/rex-bench/results.json).

## Run the live fixture demo

1. Install a MinGW GCC toolchain and put its `bin` directory on `PATH`. Verify with `gcc --version`. The release was exercised with MinGW GCC 6.3.0 targeting x86. [MSYS2 installation](https://www.msys2.org/)
2. Install Ghidra and the JDK required by that Ghidra release. Set `GHIDRA_INSTALL_DIR` to the extracted directory and `JAVA_HOME` to the JDK directory. The tested setup was Ghidra 12.2 with Eclipse Temurin JDK 25. [Ghidra setup](https://github.com/NationalSecurityAgency/ghidra#install) · [Temurin downloads](https://adoptium.net/temurin/releases/)
3. From the extracted project directory, install the pinned LIEF wheel and run the demo:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\scripts\demo.ps1 -Mode Live
```

Live mode replays the benchmark and builds and analyzes the bundled fixture. Expect agreement between Ghidra and LIEF on the fixture metadata and four passing reference checks in the shipping report.

## Run the approved LM Studio demo

Start LM Studio on the Windows loopback interface. Load a structured-output model with the identifier `rex-qwen25`. The tested model was Qwen2.5-1.5B-Instruct Q4_K_M. [LM Studio structured outputs](https://lmstudio.ai/docs/developer/openai-compat/structured-output) · [Qwen model](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)

Run this from a workspace initialized by one of the previous demos. The PowerShell commands assume a solo workspace owner. An enrolled reviewer or owner can approve a request submitted by an analyst.

```powershell
$Python = '.\.venv\Scripts\python.exe'
$Run = 'runs/release-agent-demo'
$Approval = & $Python -m rex_ai governance request --model rex-qwen25 --output $Run
& $Python -m rex_ai governance approve $Approval --minutes 60
& $Python -m rex_ai --model rex-qwen25 --workflow supervised --no-cache --output $Run --approval $Approval
```

Expect `verified` in the report, with free shipping from 5,000 cents and a 599-cent fee below that threshold. Choose a fresh `$Run` directory for another demo. `evidence.json` includes the evidence, governance, and trace identifiers, and `checkpoint.json` stores the supervisor state.

## Check, upgrade, and remove the installation

Run `python -m unittest discover -s tests -v` from the extracted project to check the package. Keep a copy of `runs` if you need to retain prior evidence and governance state. For an upgrade, extract the new version into a fresh directory and verify it before adopting it for new runs. To retire older registered results, preview `python -m rex_ai governance retention --days 30` before applying the policy. An installation is a local project folder and its virtual environment.

Use Windows filesystem permissions to protect the workspace if you share the computer. REX-AI applies roles through its CLI. The analysis workers retain the host account's file and network access.
