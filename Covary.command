#!/bin/zsh
set -e
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
if [[ -x "$HOME/Applications/Covary.app/Contents/MacOS/Covary" ]]; then
    exec open "$HOME/Applications/Covary.app"
else
    exec uv run --locked covary desktop
fi
