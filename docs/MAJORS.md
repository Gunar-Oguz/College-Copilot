# Majors and CIP codes (backend/majors.py)

Federal data files describe majors with 4-digit CIP codes ("26.15" = neuroscience). Colleges report the same
major under different codes: computer science is 11.07 at some colleges and 11.01 at others (UW-Madison's
computer science earnings are under 11.01). So a major is a family of codes, not one code.

`backend/majors.py` is the one place that maps majors to code families:

- `MAJOR_CIPS`: key, label, form pattern, primary codes, related codes, last-resort codes, competitive flag, note.
  It is the same table as LIST_METHOD.md section 4.1 (the list-v2 branch has a copy in `school_list.py`; when
  that branch merges, `school_list` should import `MAJOR_CIPS` and `resolve_major` from here).
- `resolve_major(text)`: for a major typed in a form ("neuro", "comp sci", "undecided").
- `QUESTION_PATTERNS` and `majors_in_question(question)`: stricter patterns for free-text questions, so
  "financial aid" is not finance and "economic mobility" is not economics.
- `prompt_table()`: the whole map, written into the Ask planner's system prompt (cached).

How Ask uses it (`guardrails.major_hint`):

1. Every primary code of the family is filtered (`cip_code IN ('11.07', '11.01')`).
2. For a named school, the related codes are tried before the answer says "not reported".
3. "Best colleges for neuroscience under 30k" keeps only schools that award the bachelor's degree
   (program_awards), shows the major's degrees awarded, admission rate, net price and graduation rate, and is
   sorted by the size of the major's program unless another measure is asked. It is never sorted by the
   CollegeCopilot Score.

To add a major: add a row to `MAJOR_CIPS` (specific entries before general ones) and, if students ask about it
in questions, a pattern in `QUESTION_PATTERNS`. `tests/test_answers_fix.py` covers the matching.
