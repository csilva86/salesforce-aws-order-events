"""
Turns `terraform show -json tfplan` (stdin) into a Markdown summary for the GitHub job page:
which resources change and how, never their values. The repository is public.
"""
import json
import sys

ICONS = {"create": "➕", "update": "✏️", "delete": "🗑️", "replace": "♻️"}


def main():
    # UTF-8 both ways, whatever the console's code page (Windows defaults to cp1252).
    sys.stdout.reconfigure(encoding="utf-8")
    plan = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    rows = []
    for change in plan.get("resource_changes", []):
        actions = change["change"]["actions"]
        if actions in (["no-op"], ["read"]):
            continue
        kind = "replace" if sorted(actions) == ["create", "delete"] else actions[0]
        rows.append((kind, change["address"]))
    print("### Terraform plan\n")
    if not rows:
        print("No changes.")
        return
    counts = {k: sum(1 for kind, _ in rows if kind == k) for k in ICONS}
    print(" · ".join(f"{ICONS[k]} {n} {k}" for k, n in counts.items() if n) + "\n")
    print("| Change | Resource |\n| --- | --- |")
    for kind, address in sorted(rows, key=lambda r: (list(ICONS).index(r[0]), r[1])):
        print(f"| {ICONS[kind]} {kind} | `{address}` |")


if __name__ == "__main__":
    main()
