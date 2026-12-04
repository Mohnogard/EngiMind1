import json
from pathlib import Path

latest = sorted((Path(__file__).parent / "results").glob("*.json"))[-1] #"*.json  was *_rag.json"
data = json.loads(latest.read_text(encoding="utf-8"))
print("File:", latest.name)
for r in data["rows"]:
    if not r["spec_ok"]:
        print(f"\n{r['case']} run {r['run']}  answer={r['answer_ok']} citation={r['citation_ok']} abstention={r['abstention_ok']}")
        print("  A:", r["answer"][:300].replace("\n", " "))
        print("  citations:", r["citations"])