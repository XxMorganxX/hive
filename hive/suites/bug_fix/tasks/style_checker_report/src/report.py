"""The style checker's report: where each finding is, and the line of source it is on."""

from positions import line_and_column, line_starts, line_text


def checker_report(source: str, findings: list[tuple[int, str]]) -> dict:
    """The findings of one check run, located in `source`.

    `source` is the text of the checked file and `findings` holds (offset, message) for each
    finding, where offset is a character index into `source` with 0 <= offset <= len(source).

    Returns:
        {
            "lines": how many lines the source has (see positions.line_starts),
            "findings": [{"line": int, "column": int, "message": str, "source_line": str}, ...],
        }
    Line and column are numbered from 1 (see positions.line_and_column) and source_line is the
    text of the finding's line without its line terminator (see positions.line_text). Findings
    are listed by line and then column; findings at the same position keep the order they were
    given in. An offset outside the source raises ValueError.
    """
    starts = line_starts(source)
    located = []
    for offset, message in findings:
        if not 0 <= offset <= len(source):
            raise ValueError(f"offset {offset} is outside a source of {len(source)} characters")
        line, column = line_and_column(starts, offset)
        located.append(
            {"line": line, "column": column, "message": message, "source_line": line_text(source, starts, line)}
        )
    # sort is stable, so findings at the same position stay in the order they were given.
    located.sort(key=lambda finding: (finding["line"], finding["column"]))
    return {"lines": len(starts), "findings": located}
