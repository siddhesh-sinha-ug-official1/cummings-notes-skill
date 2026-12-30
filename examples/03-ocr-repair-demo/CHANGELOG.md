# Conversion Changelog (`03-ocr-repair-demo`)

- `raw_ocr_input.tex:L8-L9`: Converted stray `\footnotetext{\begin{itemize}\item[$\dagger$] ... \end{itemize}}` into `\cummingssecfootnote{...}` anchored inline on the section heading.
- `raw_ocr_input.tex:L12-L14`: Healed mid-word PDF page-break soft hyphen `Sim-\n\nilarly` -> `Similarly` *before* paragraph splitting so Definition 1.1 stays intact (preserving `$\square u = 0$` inside the math span).
- `raw_ocr_input.tex:L18`: Stripped italic-context single-letter `\mathrm{v}` -> `v` without fusing into `\langle`, and repaired Markdown-mangled `(\textit{)` -> `(*)`.
- `raw_ocr_input.tex:L19-L21`: Converted raw display math `$$ ... $$` -> `\[ ... \]`.
- `raw_ocr_input.tex:L24-L26`: Stripped duplicate trailing `\square` before `\end{cummingsproof}` (preserving `\cummingsproof` auto-placed QED).
- Verified output: `main.pdf` (`0` errors, `0` warnings, `0` Type 3 fonts, `verify-audit --require-pdf-audit` OK).
