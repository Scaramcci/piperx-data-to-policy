#!/bin/zsh
cd "${0:A:h}" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
../../Embodied-AI-Study/.venv-piper/bin/python -B scripts/local_trial.py
result=$?
read -r "?按回车关闭窗口…"
exit "$result"
