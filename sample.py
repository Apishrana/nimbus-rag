"""Run against the local sample with Ollama running."""

import json
from pathlib import Path

from api.main import Question, ask, service

if __name__ == "__main__":
    index = service()
    if not index.source.key.startswith("local:"):
        raise SystemExit("Unset DRIVE_FOLDER_ID to run the local demo")
    print(json.dumps(index.sync(), indent=2))
    for line in Path("nimbus_sample_data/README.txt").read_text().splitlines():
        if line.startswith("- "):
            q = line[2:]
            result = ask(Question(query=q), index)
            print(
                "### "
                + q
                + "\n\n"
                + result["answer"]
                + "\n\nSources — "
                + (", ".join(result["sources"]) or "None")
                + "\n",
                flush=True,
            )
