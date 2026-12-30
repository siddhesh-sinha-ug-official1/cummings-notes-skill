---
name: cummings-notes-synchronous
description: "[SINGLE-AGENT & CHATBOX] Converts LaTeX (.tex/.zip), Typst (.typ), Markdown (.md), or HTML notes into Calibrated v5.2 Jay Cummings LaTeX & Typst textbooks using pure-Python parsing, clustered review queues, audit-verified builds, and self-contained Mode B chat output. Route to cummings-notes-asynchronous when multi-agent subagents apply."
license: AGPL-3.0-only
compatibility: "Python 3.9+ stdlib, optional LaTeX/Typst/PyMuPDF; Mode B zero-tool chat."
---

# Cummings Notes Suite — Synchronous (v2.0)

## 1. Routing & Modes

- **Multi-agent (`> 1,500` lines):** Use `cummings-notes-asynchronous` unless synchronous/chat mode is requested.
- **Mode A (CLI Gates):** Load **one** playbook per phase:
  1. `references/stage-a-audit-slice.md` (`probe`->`convert`/`polish`->`db/{ir_summary,review_queue,catalog_summary}.json`)
  2. `references/stage-b-convert-build.md` (3-round `catalog`->`db/proposals/`->apply+`--verify`, fix `Q###`+`lint`->`compile`)
  3. `references/stage-c-visual-audit.md` (confirm `catalog_verification`+150-dpi PNGs->`db/visual_review.json`->`verify-audit`)
- **Mode B (Zero-Tool Chat):** Apply Sections 2–4 with the self-contained v5.2 LaTeX shell. Raw `--input *.pdf` fails closed (`exit 1`); run Mathpix/OCR first and pass `--ref-pdf` only for 150-dpi checks.

---

## 2. Core Fidelity & "In Situation X, Do Y Instead of Z"

1. **Preserve Author Voice:** Keep wording, numbering (`Theorem 2'`), cross-refs, exercises, and bibliography intact. Fix ONLY syntax bugs, math TODOs, collapsed lists/`iff` density, and verified OCR garbles; log genuine source typos separately.
2. **3-Round Catalog:** Never rely on `review_queue.json` `samples[:3]` for whole-book style! Run `catalog` (`db/pedagogical_catalog.json`), mark `apply`/`skip` in `db/proposals/*.json` (`--merge-proposals`), apply + run `catalog --verify`. Skip edits only when queue & catalog are empty.
3. **Structured Readability:** Lift `N1.`–`N5.`/`(1)`–`(k)`/`(a)`–`(k)`/`(i)`–`(k)` to bold upright lists; split monolithic (`Conversely,`/`N1`..`N5`) proofs into shallow `description`/`\proofstep` verbatim. On dense/quantified `iff` boxes, hoist quantifiers above `(1)`, `(2)` + `$(1) \iff (2)$`. Emphasize defined terms (`\emph{...}` in boxes & running prose), bridge comma-adjacent formulas (`then`/`where`/`\quad`), flatten `d\left(a,a_n\right)`->`d(a,a_n)`, optionally split definitions with `\cummingsconnective{if}`, and drop blanks after box/proof `\label` & before continuations.
4. **3-Phase Order & Adapters:** Never edit core `.sty`/`.typ`. Keep `makeidx`/`biblatex` in Phase 1, custom macros in `0BSD` `cummings-adapter.sty` (Phase 3), and `\frontmatter` before `\cummingsmaketitlepage` in `book`.
5. **TeX & Toolchain Hygiene:** Brace box opts with `,`/`[`/`=`; strip single-letter math `\mathrm{v}` preserving `\cmd ` (`\langle v`); keep `$\square u = 0$` inside proofs; use `cummingsfig`+`\linewidth` in boxes and `ampersand replacement=\&` in macro `tikzcd`. Use `python -B`, native UTF-8 `.log` (never PS `>`), `compile` as sole writer of `db/audit.json`, and `verify-audit`.

---

## 3. Calibrated v5.2 Design (`theme=playful` Default)

- **Layout:** `11pt`, `twoside`, `letterpaper`/`a4`, `book`/`article`, margins `exact` (`1.5in`)|`balanced` (`1.0in`)|`compact` (`0.85in`), `lmodern` (`0` Type 3)+`microtype`, `4.26pt` header gap, `\if@mainmatter` headers, `0.4\textwidth` footnote rule.
- **16 Boxes (`2pt` frame, `xshift=13.2pt`, `tabRise=13.2pt`, `examplelong` breakable):** `Theorem` `#6D28D9`, `Proposition` `#3730A3`, `Lemma` `#15803D`, `Corollary` `#0369A1`, `Definition`/`Notation` `#0F766E`, `Conjecture`/`FakeProposition` `#BE123C`, `Example`/`Fact`/`Axiom`/`Property` `#B45309`, `Remark`/`Note` `#9333EA`, `Principle` `#1D4ED8`; swap via `[theme=grayscale|cobalt|forest|burgundy]`.
- **Typst v5.2:** `#import "cummings-style.typ": *` (`>=0.12`), `cummings_book`, `#cummings_title_page`, `cummings_frontmatter`, `#cummings_results_outline`, `cummings_mainmatter`, `#theorem`..`#notebox`, `@ref`.

---

## 4. Mode B Self-Contained LaTeX v5.2 Preamble Shell

```latex
\documentclass[11pt,letterpaper,twoside,openright]{book}
\usepackage[T1]{fontenc}\usepackage[utf8]{inputenc}\usepackage{lmodern,microtype,xcolor}
\usepackage{amsmath,amssymb,mathtools,array,booktabs,enumitem,fancyhdr,titlesec,makeidx}
\usepackage[export]{adjustbox}\usepackage[nointegrals]{wasysym}
\usepackage[letterpaper,left=1.5in,right=1.5in,top=1.3in,bottom=1.3in,headheight=14pt,headsep=21.6pt,footskip=38pt]{geometry}
\usepackage[most]{tcolorbox}\usepackage{tikz,tikz-cd,xparse}
\definecolor{cThm}{HTML}{6D28D9}\definecolor{cThmB}{HTML}{F5F3FF}\definecolor{cProp}{HTML}{3730A3}\definecolor{cPropB}{HTML}{EEF2FF}
\definecolor{cLem}{HTML}{15803D}\definecolor{cLemB}{HTML}{F0FDF4}\definecolor{cCor}{HTML}{0369A1}\definecolor{cCorB}{HTML}{F0F9FF}
\definecolor{cDef}{HTML}{0F766E}\definecolor{cDefB}{HTML}{F0FDFA}\definecolor{cConj}{HTML}{BE123C}\definecolor{cConjB}{HTML}{FFF1F2}
\definecolor{cEx}{HTML}{B45309}\definecolor{cExB}{HTML}{FFFBEB}\definecolor{cRem}{HTML}{9333EA}\definecolor{cRemB}{HTML}{FAF5FF}
\allowdisplaybreaks[2]\AtBeginDocument{\SetSymbolFont{wasy}{bold}{U}{wasy}{m}{n}}
\pagestyle{fancy}\fancyhf{}\renewcommand{\headrulewidth}{0.4pt}\renewcommand{\headrule}{\color{cProp}\hrule width\headwidth height.4pt\vskip-.4pt}
\makeatletter\renewcommand{\chaptermark}[1]{\if@mainmatter\markboth{\@chapapp\ \thechapter.\ #1}{}\else\markboth{#1}{}\fi}\makeatother
\fancyhead[LE]{\thepage}\fancyhead[RE]{\scshape\leftmark}\fancyhead[LO]{\scshape Book Title}\fancyhead[RO]{\thepage}
\fancypagestyle{plain}{\fancyhf{}\renewcommand{\headrulewidth}{0pt}\fancyfoot[C]{\thepage}}
\titleformat{\chapter}[hang]{\Huge\bfseries\raggedright\color{cProp}}{\chaptername\ \thechapter:}{0.75em}{\color{black}}
\titleformat{\section}{\Large\bfseries\raggedright\color{cDef}}{\thesection}{0.85em}{\color{black}}
\tcbset{ctab/.style n args={2}{enhanced,sharp corners,colback=#2,colframe=#1,boxrule=2pt,boxsep=0pt,left=7.5pt,right=7.5pt,top=18pt,bottom=9.5pt,before skip=24pt,after skip=14pt,attach boxed title to top left={xshift=13.2pt,yshift=-\tcboxedtitleheight+13.2pt},boxed title style={sharp corners,boxrule=0pt,frame hidden,colback=#1,boxsep=0pt,left=21.2pt,right=21.2pt,top=7.2pt,bottom=6.5pt},fonttitle=\bfseries\large,coltitle=white,parbox=false,breakable=false}}
\newcounter{cres}[chapter]\renewcommand{\thecres}{\thechapter.\arabic{cres}}
\newcommand{\cbox}[4]{\NewDocumentEnvironment{#1}{O{}}{\refstepcounter{cres}\begin{tcolorbox}[ctab={#3}{#4},title={#2.}]{\bfseries\textcolor{#3}{#2\ \thecres}}\if\relax\detokenize{##1}\relax\else\ {\itshape(##1)}\fi{\bfseries\textcolor{#3}{.}}\ \ignorespaces}{\end{tcolorbox}}}
\cbox{theorem}{Theorem}{cThm}{cThmB}\cbox{proposition}{Proposition}{cProp}{cPropB}\cbox{lemma}{Lemma}{cLem}{cLemB}\cbox{corollary}{Corollary}{cCor}{cCorB}\cbox{definition}{Definition}{cDef}{cDefB}\cbox{conjecture}{Conjecture}{cConj}{cConjB}\cbox{example}{Example}{cEx}{cExB}\cbox{remark}{Remark}{cRem}{cRemB}
\newcommand{\cqed}{{\ifhmode\unskip\nobreak\hfil\penalty50\hskip1em\hbox{}\nobreak\hfil\else\nopagebreak\noindent\hfill\fi\textcolor{cProp}{$\square$}\parfillskip=0pt\finalhyphendemerits=0\endgraf}\addvspace{6pt}}
\newenvironment{cummingsproof}[1][Proof.]{\par\addvspace{10pt}\noindent{\bfseries\itshape\textcolor{cProp}{#1}}\ \ignorespaces}{\cqed\par\addvspace{6pt}}
\usepackage[plainpages=false,pdfpagelabels=true,hypertexnames=true,colorlinks=true,linkcolor=cCor]{hyperref}\usepackage{bookmark}
\makeindex
\title{Book Title}\author{Author Name}\date{}
\begin{document}
\frontmatter\maketitle\tableofcontents
\mainmatter
% Emit converted chapters/sections cleanly here.
\end{document}
```
