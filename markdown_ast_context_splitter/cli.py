"""CLI for Markdown AST Context Splitter."""
import argparse
import json
import sys
from typing import List, Optional
from .core import MarkdownContextSplitter


_DEMO_MD = """# Retrieval Architecture
## Chunking Strategy
Markdown documents contain headings and fenced code blocks.

```python
# Not a heading inside code!
def split_doc(text):
    return text.splitlines()
```

## Token Budgets
Each chunk receives its parent breadcrumb prefix.
"""


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Split Markdown into heading-aware RAG chunks")
    parser.add_argument("--input", help="Path to Markdown file")
    parser.add_argument("--max-tokens", type=int, default=64, help="Maximum tokens per chunk")
    parser.add_argument("--min-tokens", type=int, default=8, help="Minimum tokens before merging")
    parser.add_argument("--sep", default=" > ", help="Breadcrumb separator")
    args = parser.parse_args(argv)

    if args.input:
        with open(args.input, "r", encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = _DEMO_MD

    splitter = MarkdownContextSplitter(
        max_tokens=args.max_tokens,
        min_tokens=args.min_tokens,
        breadcrumb_sep=args.sep,
    )
    chunks = splitter.split(text)
    print(json.dumps({
        "chunk_count": len(chunks),
        "chunks": [
            {
                "chunk_id": c.chunk_id,
                "breadcrumb": c.breadcrumb,
                "token_count": c.token_count,
                "contains_code": c.contains_code,
                "lines": [c.start_line, c.end_line],
                "text": c.text,
            }
            for c in chunks
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
