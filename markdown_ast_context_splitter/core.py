"""Core fence-aware Markdown parser, heading tree, and min/max token chunker."""
import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple


_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE_OPEN_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
_TOKEN_RE = re.compile(r"\w+|[^\w\s]")


class SplitterConfigError(ValueError):
    """Raised when chunker token limits or separator parameters are invalid."""


def default_token_counter(text: str) -> int:
    """Deterministic whitespace/punctuation token estimator."""
    if not text.strip():
        return 0
    return len(_TOKEN_RE.findall(text))


@dataclass(frozen=True)
class _Block:
    heading_path: Tuple[str, ...]
    text: str
    start_line: int
    end_line: int
    is_code: bool


@dataclass(frozen=True)
class MarkdownChunk:
    """Self-contained Markdown chunk enriched with hierarchical breadcrumb context."""
    chunk_id: int
    text: str
    raw_text: str
    breadcrumb: str
    heading_path: Tuple[str, ...]
    token_count: int
    start_line: int
    end_line: int
    contains_code: bool


class MarkdownContextSplitter:
    """Splits Markdown into token-bounded chunks preserving headings and code fences."""

    def __init__(
        self,
        max_tokens: int = 256,
        min_tokens: int = 32,
        breadcrumb_sep: str = " > ",
        token_counter: Optional[Callable[[str], int]] = None,
    ) -> None:
        if max_tokens <= 0:
            raise SplitterConfigError("max_tokens must be positive")
        if min_tokens < 0:
            raise SplitterConfigError("min_tokens must be >= 0")
        if min_tokens > max_tokens:
            raise SplitterConfigError("min_tokens cannot exceed max_tokens")
        self.max_tokens = max_tokens
        self.min_tokens = min_tokens
        self.breadcrumb_sep = breadcrumb_sep
        self.count_tokens = token_counter or default_token_counter

    def _parse_blocks(self, markdown: str) -> List[_Block]:
        lines = markdown.splitlines()
        heading_stack: List[Tuple[int, str]] = []
        blocks: List[_Block] = []

        buf: List[str] = []
        buf_start = 1
        in_fence = False
        fence_char = ""
        fence_len = 0

        def flush_paragraph(end_line: int) -> None:
            nonlocal buf
            body = "\n".join(buf).strip()
            if body:
                path = tuple(label for _, label in heading_stack)
                blocks.append(_Block(path, body, buf_start, end_line, False))
            buf = []

        for idx, line in enumerate(lines, start=1):
            if in_fence:
                buf.append(line)
                stripped = line.strip()
                if (
                    stripped.startswith(fence_char * fence_len)
                    and set(stripped) == {fence_char}
                ):
                    path = tuple(label for _, label in heading_stack)
                    blocks.append(_Block(path, "\n".join(buf), buf_start, idx, True))
                    buf = []
                    in_fence = False
                continue

            fence_match = _FENCE_OPEN_RE.match(line)
            if fence_match:
                flush_paragraph(idx - 1)
                fence_seq = fence_match.group(1)
                fence_char = fence_seq[0]
                fence_len = len(fence_seq)
                in_fence = True
                buf = [line]
                buf_start = idx
                continue

            heading_match = _ATX_HEADING_RE.match(line)
            if heading_match:
                flush_paragraph(idx - 1)
                hashes, title = heading_match.group(1), heading_match.group(2).strip()
                level = len(hashes)
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, f"{hashes} {title}"))
                continue

            if not line.strip():
                flush_paragraph(idx - 1)
                continue

            if not buf:
                buf_start = idx
            buf.append(line)

        if buf:
            path = tuple(label for _, label in heading_stack)
            blocks.append(_Block(path, "\n".join(buf).strip(), buf_start, len(lines), in_fence))

        return blocks

    def _format_breadcrumb(self, heading_path: Tuple[str, ...]) -> str:
        return self.breadcrumb_sep.join(heading_path)

    def _render(self, breadcrumb: str, raw_text: str) -> str:
        if breadcrumb:
            return f"{breadcrumb}\n\n{raw_text}"
        return raw_text

    def _split_long_line_by_words(self, line: str, bc: str) -> List[str]:
        words = line.split()
        if not words:
            return []
        segments: List[str] = []
        cur: List[str] = []
        for w in words:
            cand = " ".join(cur + [w])
            if cur and self.count_tokens(self._render(bc, cand)) > self.max_tokens:
                segments.append(" ".join(cur))
                cur = [w]
            else:
                cur.append(w)
        if cur:
            segments.append(" ".join(cur))
        return segments

    def _split_oversized_block(self, block: _Block, bc: str) -> List[_Block]:
        lines = block.text.splitlines()
        if not lines:
            return []
        pieces: List[_Block] = []
        cur_lines: List[str] = []
        cur_start = block.start_line

        is_fenced = block.is_code and len(lines) >= 2 and _FENCE_OPEN_RE.match(lines[0])
        open_fence = lines[0] if is_fenced else ""
        close_fence = open_fence[:3] if is_fenced else ""
        inner_lines = lines[1:-1] if is_fenced and lines[-1].strip().startswith(open_fence[:3]) else lines

        expanded_lines: List[Tuple[int, str]] = []
        for offset, line in enumerate(inner_lines):
            if not is_fenced and self.count_tokens(self._render(bc, line)) > self.max_tokens:
                for sub in self._split_long_line_by_words(line, bc):
                    expanded_lines.append((offset, sub))
            else:
                expanded_lines.append((offset, line))

        for offset, line in expanded_lines:
            candidate_lines = cur_lines + [line]
            candidate_text = "\n".join(
                ([open_fence] + candidate_lines + [close_fence]) if is_fenced else candidate_lines
            )
            if cur_lines and self.count_tokens(self._render(bc, candidate_text)) > self.max_tokens:
                body = "\n".join(
                    ([open_fence] + cur_lines + [close_fence]) if is_fenced else cur_lines
                )
                end_line = block.start_line + offset - 1
                pieces.append(_Block(block.heading_path, body, cur_start, max(cur_start, end_line), block.is_code))
                cur_lines = [line]
                cur_start = block.start_line + offset
            else:
                cur_lines = candidate_lines

        if cur_lines:
            body = "\n".join(
                ([open_fence] + cur_lines + [close_fence]) if is_fenced else cur_lines
            )
            pieces.append(_Block(block.heading_path, body, cur_start, block.end_line, block.is_code))
        return pieces

    def split(self, markdown: str) -> List[MarkdownChunk]:
        """Split Markdown document into breadcrumb-prefixed hierarchical chunks."""
        if not markdown or not markdown.strip():
            return []

        raw_blocks = self._parse_blocks(markdown)
        if not raw_blocks:
            return []

        # Step 1: ensure no atomic block exceeds max_tokens
        expanded: List[_Block] = []
        for blk in raw_blocks:
            bc = self._format_breadcrumb(blk.heading_path)
            rendered = self._render(bc, blk.text)
            if self.count_tokens(rendered) <= self.max_tokens:
                expanded.append(blk)
            else:
                expanded.extend(self._split_oversized_block(blk, bc))

        # Step 2: group blocks under same heading path up to max_tokens
        grouped: List[Tuple[Tuple[str, ...], List[_Block]]] = []
        for blk in expanded:
            if grouped and grouped[-1][0] == blk.heading_path:
                prev_blocks = grouped[-1][1]
                combined_raw = "\n\n".join(b.text for b in prev_blocks + [blk])
                bc = self._format_breadcrumb(blk.heading_path)
                if self.count_tokens(self._render(bc, combined_raw)) <= self.max_tokens:
                    prev_blocks.append(blk)
                    continue
            grouped.append((blk.heading_path, [blk]))

        # Step 3: merge undersized adjacent chunks (< min_tokens) when sharing same top heading
        merged: List[Tuple[Tuple[str, ...], List[_Block]]] = []
        for path, blks in grouped:
            if merged:
                prev_path, prev_blks = merged[-1]
                same_root = (
                    (not prev_path and not path)
                    or (bool(prev_path) and bool(path) and prev_path[0] == path[0])
                )
                prev_raw = "\n\n".join(b.text for b in prev_blks)
                prev_tok = self.count_tokens(self._render(self._format_breadcrumb(prev_path), prev_raw))
                cur_raw = "\n\n".join(b.text for b in blks)
                cur_tok = self.count_tokens(self._render(self._format_breadcrumb(path), cur_raw))
                if same_root and (prev_tok < self.min_tokens or cur_tok < self.min_tokens):
                    common_path = prev_path if len(prev_path) <= len(path) else path
                    if prev_path != path:
                        # Compute longest common heading prefix
                        common = []
                        for a, b in zip(prev_path, path):
                            if a == b:
                                common.append(a)
                            else:
                                break
                        common_path = tuple(common)
                    cand_raw = prev_raw + "\n\n" + cur_raw
                    cand_tok = self.count_tokens(self._render(self._format_breadcrumb(common_path), cand_raw))
                    if cand_tok <= self.max_tokens:
                        merged[-1] = (common_path, prev_blks + blks)
                        continue
            merged.append((path, blks))

        chunks: List[MarkdownChunk] = []
        for idx, (path, blks) in enumerate(merged):
            bc = self._format_breadcrumb(path)
            raw_text = "\n\n".join(b.text for b in blks)
            full_text = self._render(bc, raw_text)
            chunks.append(
                MarkdownChunk(
                    chunk_id=idx,
                    text=full_text,
                    raw_text=raw_text,
                    breadcrumb=bc,
                    heading_path=path,
                    token_count=self.count_tokens(full_text),
                    start_line=blks[0].start_line,
                    end_line=blks[-1].end_line,
                    contains_code=any(b.is_code for b in blks),
                )
            )
        return chunks
