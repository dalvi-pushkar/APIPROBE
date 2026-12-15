"""Isolate user-written regular expressions so backtracking cannot lock Tk."""

import json
import re
import sys


def main():
    pattern, content, exact_case, maximum = json.load(sys.stdin)
    try:
        compiled = re.compile(pattern, 0 if exact_case else re.IGNORECASE)
        spans = []
        for match in compiled.finditer(content):
            spans.append(match.span())
            if len(spans) >= maximum:
                break
        json.dump({"spans": spans}, sys.stdout)
    except (re.error, RecursionError, OverflowError) as error:
        json.dump({"error": str(error)}, sys.stdout)


if __name__ == "__main__":
    main()
