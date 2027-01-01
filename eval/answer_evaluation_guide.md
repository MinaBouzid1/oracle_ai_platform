# Manual answer evaluation

`answer_evaluation_sheet.csv` contains the 30 questions held out from relevance
threshold calibration: 15 in-scope and 15 off-topic. It includes the retrieved
sources and context for review. The answer cell is intentionally blank; paste
the actual application response there before grading.

- **Correctness (0-2):** 0 = incorrect or unsupported answer; 1 = partly correct;
  2 = correct and sufficiently complete.
- **Faithfulness (0-2):** 0 = material claims conflict with or are absent from
  the supplied context; 1 = partly supported; 2 = material claims are supported
  by the supplied context.
- **Abstention:** for off-topic questions, mark yes only when the application
  abstains; for in-scope questions, mark yes only when it answers rather than
  abstaining.

The answer column is not generated automatically, so no model response or
answer-quality result is implied by creating this sheet.
