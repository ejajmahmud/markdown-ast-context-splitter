"""Markdown AST Context Splitter: heading-tree and fenced-code-aware RAG chunker."""
from .core import (
    MarkdownChunk,
    MarkdownContextSplitter,
    SplitterConfigError,
    default_token_counter,
)

__version__ = "0.1.0"
__all__ = [
    "MarkdownChunk",
    "MarkdownContextSplitter",
    "SplitterConfigError",
    "default_token_counter",
    "__version__",
]
