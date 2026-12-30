# Windows 一键复现（PowerShell）
$ErrorActionPreference = "Stop"
$PY = ".\.venv\Scripts\python.exe"
$MODEL = "qwen1.5b-q4km.gguf"

& $PY src\crawl.py --config config.yaml
& $PY src\clean.py
& $PY src\extract_llm.py --model $MODEL --limit 240 --max-chars 500 --max-tokens 150 --threads 10 --resume
& $PY src\baseline_regex.py
& $PY src\evaluate.py
& $PY src\error_analysis.py
& $PY src\analyze.py --source regex --out data\processed\stats.json
& $PY src\analyze.py --source llm --out data\processed\stats_llm.json
& $PY src\viz.py

