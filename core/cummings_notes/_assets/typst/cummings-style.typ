// cummings-style.typ — Native Typst (>= 0.12.0) v5.2 Jay Cummings Textbook Style Module
// SPDX-License-Identifier: AGPL-3.0-only
// Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
// Licensed under GNU AGPL-3.0-only with Section 7 Compiled Document Output
// and Unmodified Core Style-File Redistribution Exceptions (see LICENSE-EXCEPTIONS.md).

#let _palettes = (
  playful: (
    thm: rgb("#6D28D9"), thm_bg: rgb("#F5F3FF"),
    prop: rgb("#3730A3"), prop_bg: rgb("#EEF2FF"),
    lem: rgb("#15803D"), lem_bg: rgb("#F0FDF4"),
    cor: rgb("#0369A1"), cor_bg: rgb("#F0F9FF"),
    def: rgb("#0F766E"), def_bg: rgb("#F0FDFA"),
    conj: rgb("#BE123C"), conj_bg: rgb("#FFF1F2"),
    ex: rgb("#B45309"), ex_bg: rgb("#FFFBEB"),
    rem: rgb("#9333EA"), rem_bg: rgb("#FAF5FF"),
    prin: rgb("#1D4ED8"), prin_bg: rgb("#EFF6FF"),
    outline: rgb("#3B82F6"), outline_bg: rgb("#F8FAFC"),
    chap: rgb("#3730A3"), sec: rgb("#0F766E"),
    proof: rgb("#3730A3"), idea: rgb("#B45309"), rule: rgb("#3730A3"),
    link: rgb("#0369A1"),
  ),
  grayscale: (
    thm: luma(38), thm_bg: white,
    prop: luma(38), prop_bg: white,
    lem: luma(38), lem_bg: white,
    cor: luma(38), cor_bg: white,
    def: luma(128), def_bg: white,
    conj: luma(38), conj_bg: white,
    ex: luma(128), ex_bg: white,
    rem: luma(128), rem_bg: white,
    prin: luma(38), prin_bg: white,
    outline: black, outline_bg: white,
    chap: black, sec: black,
    proof: black, idea: black, rule: black,
    link: black,
  ),
  cobalt: (
    thm: rgb("#1B365D"), thm_bg: rgb("#F7FAFC"),
    prop: rgb("#1B365D"), prop_bg: rgb("#F7FAFC"),
    lem: rgb("#1B365D"), lem_bg: rgb("#F7FAFC"),
    cor: rgb("#1B365D"), cor_bg: rgb("#F7FAFC"),
    def: rgb("#507295"), def_bg: rgb("#F4F7FA"),
    conj: rgb("#1B365D"), conj_bg: rgb("#F7FAFC"),
    ex: rgb("#507295"), ex_bg: rgb("#F4F7FA"),
    rem: rgb("#507295"), rem_bg: rgb("#F4F7FA"),
    prin: rgb("#1B365D"), prin_bg: rgb("#F7FAFC"),
    outline: rgb("#1B365D"), outline_bg: white,
    chap: rgb("#1B365D"), sec: rgb("#507295"),
    proof: rgb("#1B365D"), idea: rgb("#507295"), rule: rgb("#1B365D"),
    link: rgb("#1B365D"),
  ),
  forest: (
    thm: rgb("#1B4332"), thm_bg: rgb("#F5FAF7"),
    prop: rgb("#1B4332"), prop_bg: rgb("#F5FAF7"),
    lem: rgb("#1B4332"), lem_bg: rgb("#F5FAF7"),
    cor: rgb("#1B4332"), cor_bg: rgb("#F5FAF7"),
    def: rgb("#52796F"), def_bg: rgb("#F4F8F6"),
    conj: rgb("#1B4332"), conj_bg: rgb("#F5FAF7"),
    ex: rgb("#52796F"), ex_bg: rgb("#F4F8F6"),
    rem: rgb("#52796F"), rem_bg: rgb("#F4F8F6"),
    prin: rgb("#1B4332"), prin_bg: rgb("#F5FAF7"),
    outline: rgb("#1B4332"), outline_bg: white,
    chap: rgb("#1B4332"), sec: rgb("#52796F"),
    proof: rgb("#1B4332"), idea: rgb("#52796F"), rule: rgb("#1B4332"),
    link: rgb("#1B4332"),
  ),
  burgundy: (
    thm: rgb("#5C1D2E"), thm_bg: rgb("#FCF7F8"),
    prop: rgb("#5C1D2E"), prop_bg: rgb("#FCF7F8"),
    lem: rgb("#5C1D2E"), lem_bg: rgb("#FCF7F8"),
    cor: rgb("#5C1D2E"), cor_bg: rgb("#FCF7F8"),
    def: rgb("#8A5A67"), def_bg: rgb("#FAF6F7"),
    conj: rgb("#5C1D2E"), conj_bg: rgb("#FCF7F8"),
    ex: rgb("#8A5A67"), ex_bg: rgb("#FAF6F7"),
    rem: rgb("#8A5A67"), rem_bg: rgb("#FAF6F7"),
    prin: rgb("#5C1D2E"), prin_bg: rgb("#FCF7F8"),
    outline: rgb("#5C1D2E"), outline_bg: white,
    chap: rgb("#5C1D2E"), sec: rgb("#8A5A67"),
    proof: rgb("#5C1D2E"), idea: rgb("#8A5A67"), rule: rgb("#5C1D2E"),
    link: rgb("#5C1D2E"),
  ),
)

#let _theme_state = state("cummings_theme", "playful")
#let _palette_override_state = state("cummings_palette_override", (:))
#let _docclass_state = state("cummings_docclass", "book")
#let _openany_state = state("cummings_openany", false)
#let _ex_counter = counter("cummings_exercise")

#let _get_pal(theme, overrides) = {
  let base = _palettes.at(theme, default: _palettes.playful)
  let out = (:)
  for (k, v) in base.pairs() {
    let ov = overrides.at(k, default: none)
    out.insert(k, if ov != none { ov } else { v })
  }
  out
}

#let _margin_map = (
  exact: 1.5in,
  balanced: 1.0in,
  compact: 0.85in,
)

#let _paper_map = (
  "us-letter": "us-letter",
  "letter": "us-letter",
  "a4": "a4",
)

#let cummings_book(
  title: "Book Title",
  head_title: none,
  subtitle: "A Long-Form Mathematics Textbook",
  author: "Author Name",
  theme: "playful",
  margins: "exact",
  paper: "us-letter",
  openany: false,
  colorlinks: false,
  docclass: "book",
  palette_override: (:),
  doc,
) = {
  _theme_state.update(theme)
  _palette_override_state.update(palette_override)
  _docclass_state.update(docclass)
  _openany_state.update(openany)
  let pal = _get_pal(theme, palette_override)
  let hmargin = _margin_map.at(margins, default: 1.5in)
  let paper_fmt = _paper_map.at(paper, default: "us-letter")
  let run_head = if head_title == none { title } else { head_title }

  set document(title: title, author: author)
  set page(
    paper: paper_fmt,
    margin: if margins == "compact" {
      (left: hmargin, right: hmargin, top: 1.05in, bottom: 1.05in)
    } else if margins == "balanced" {
      (left: hmargin, right: hmargin, top: 1.15in, bottom: 1.15in)
    } else {
      (left: hmargin, right: hmargin, top: 1.3in, bottom: 1.3in)
    },
    header-ascent: 21.6pt,
    footer-descent: 24pt,
    header: context {
      let phys = here().page()
      if phys <= 1 { return none }
      let is_blank_verso = calc.even(phys) and (
        query(<cummings-page-end>).any(m => m.location().page() == phys - 1) and
        not query(heading.where(level: 1)).any(h => h.location().page() == phys)
      )
      if is_blank_verso { return none }
      let lvl = 1
      let headings_here = query(heading.where(level: lvl))
        .filter(h => h.location().page() == phys)
      if headings_here.len() > 0 { return none }
      let prev_heads = query(heading.where(level: lvl))
        .filter(h => h.location().page() <= phys)
      let mark_txt = if prev_heads.len() > 0 {
        let last_h = prev_heads.last()
        if last_h.numbering != none {
          let nums = counter(heading).at(last_h.location())
          if _docclass_state.get() == "article" {
            [#nums.first(). #last_h.body]
          } else {
            [Chapter #nums.first(). #last_h.body]
          }
        } else {
          last_h.body
        }
      } else {
        run_head
      }
      let pg_disp = counter(page).display()
      let pal_now = _get_pal(_theme_state.get(), _palette_override_state.get())
      set text(size: 10pt)
      stack(
        spacing: 0pt,
        if calc.odd(phys) {
          grid(columns: (1fr, auto), align(left)[#smallcaps[#run_head]], align(right)[#pg_disp])
        } else {
          grid(columns: (auto, 1fr), align(left)[#pg_disp], align(right)[#smallcaps[#mark_txt]])
        },
        v(4.26pt),
        line(length: 100%, stroke: 0.4pt + pal_now.rule),
      )
    },
    footer: context {
      let phys = here().page()
      if phys <= 1 { return none }
      let is_blank_verso = calc.even(phys) and (
        query(<cummings-page-end>).any(m => m.location().page() == phys - 1) and
        not query(heading.where(level: 1)).any(h => h.location().page() == phys)
      )
      if is_blank_verso { return none }
      let headings_here = query(heading.where(level: 1))
        .filter(h => h.location().page() == phys)
      if headings_here.len() > 0 {
        align(center)[#counter(page).display()]
      }
    },
  )

  set text(font: ("New Computer Modern", "Libertinus Serif"), size: 11pt)
  set par(first-line-indent: 17pt, leading: 0.65em, spacing: 0.65em)
  set footnote.entry(separator: line(length: 40%, stroke: 0.4pt + pal.rule))

  show link: it => {
    if colorlinks { text(fill: pal.link)[#it] } else { it }
  }
  show ref: it => context {
    let el = it.element
    let content_node = if el != none and el.func() == figure and el.kind == "cummings-result" {
      let loc = el.location()
      let chap_vals = counter(heading).at(loc)
      let ch = if chap_vals.len() > 0 { chap_vals.first() } else { 0 }
      let rn = counter(figure.where(kind: "cummings-result")).at(loc).first()
      let num_txt = if ch > 0 { str(ch) + "." + str(rn) } else { str(rn) }
      link(loc)[#el.supplement #num_txt]
    } else {
      it
    }
    if colorlinks { text(fill: pal.link)[#content_node] } else { content_node }
  }

  // Enable breakable wrapper on outer result, custom-num & unnumbered figure containers;
  // inner non-breakable boxes enforce breakable: false via block().
  show figure.where(kind: "cummings-result"): set block(breakable: true)
  show figure.where(kind: "cummings-result"): set align(start)
  show figure.where(kind: "cummings-result"): it => it.body
  show figure.where(kind: "cummings-custom"): set block(breakable: true)
  show figure.where(kind: "cummings-custom"): set align(start)
  show figure.where(kind: "cummings-custom"): it => it.body
  show figure.where(kind: "cummings-unnum"): set block(breakable: true)
  show figure.where(kind: "cummings-unnum"): set align(start)
  show figure.where(kind: "cummings-unnum"): it => it.body

  show heading.where(level: 1): it => {
    if _docclass_state.get() != "article" {
      if not openany {
        [#metadata("chap-break")<cummings-page-end>]
        pagebreak(to: "odd", weak: true)
      } else {
        pagebreak(weak: true)
      }
      v(48pt)
      if it.numbering != none {
        counter(figure.where(kind: "cummings-result")).update(0)
        _ex_counter.update(0)
        let n = counter(heading).get().first()
        text(size: 24.88pt, weight: "bold")[
          #text(fill: pal.chap)[Chapter #n:]#h(0.65em)#it.body
        ]
      } else {
        text(size: 24.88pt, weight: "bold", fill: pal.chap)[#it.body]
      }
      v(40.6pt)
    } else {
      v(22pt, weak: true)
      text(size: 14.4pt, weight: "bold")[
        #if it.numbering != none {
          text(fill: pal.sec)[#counter(heading).display()]
          h(0.75em)
        }
        #it.body
      ]
      v(10pt, weak: true)
    }
  }

  show heading.where(level: 2): it => {
    v(22pt, weak: true)
    text(size: 14.4pt, weight: "bold")[
      #if it.numbering != none {
        text(fill: pal.sec)[#counter(heading).display()]
        h(0.75em)
      }
      #it.body
    ]
    v(10pt, weak: true)
  }

  show heading.where(level: 3): it => {
    v(14pt, weak: true)
    text(size: 12pt, weight: "bold")[
      #if it.numbering != none {
        text(fill: black)[#counter(heading).display()]
        h(0.65em)
      }
      #it.body
    ]
    v(5pt, weak: true)
  }

  set heading(numbering: "1.1")
  doc
}

#let cummings_frontmatter(doc) = {
  set page(numbering: "i")
  counter(page).update(1)
  doc
}

#let cummings_mainmatter(doc) = {
  [#metadata("mainmatter-break")<cummings-page-end>]
  context {
    if not _openany_state.get() {
      pagebreak(to: "odd", weak: true)
    } else {
      pagebreak(weak: true)
    }
  }
  set page(numbering: "1")
  counter(page).update(1)
  set heading(numbering: "1.1")
  doc
}

#let cummings_results_outline(title: none) = {
  show outline.entry: it => context {
    let el = it.element
    if el != none and el.func() == figure and el.kind == "cummings-result" {
      let loc = el.location()
      let chap_vals = counter(heading).at(loc)
      let ch = if chap_vals.len() > 0 { chap_vals.first() } else { 0 }
      let rn = counter(figure.where(kind: "cummings-result")).at(loc).first()
      let num_txt = if ch > 0 { str(ch) + "." + str(rn) } else { str(rn) }
      let cap_part = if el.caption != none and el.caption.body != [—] { [#h(0.6em)#el.caption.body] } else []
      let pfmt = loc.page-numbering()
      let pg = numbering(if pfmt != none { pfmt } else { "1" }, ..counter(page).at(loc))
      block(width: 100%, above: 0pt, below: 4pt)[
        #link(loc)[*#el.supplement #num_txt*#cap_part #box(width: 1fr, repeat[.]) #pg]
      ]
    } else if el != none and el.func() == figure and el.kind == "cummings-custom" {
      let loc = el.location()
      let cap_part = if el.caption != none and el.caption.body != [—] { [#h(0.6em)#el.caption.body] } else []
      let pfmt = loc.page-numbering()
      let pg = numbering(if pfmt != none { pfmt } else { "1" }, ..counter(page).at(loc))
      let head_lbl = if el.numbering != none {
        let n_part = numbering(el.numbering, ..counter(figure.where(kind: "cummings-custom")).at(loc))
        if n_part != [] { [#el.supplement #n_part] } else { [#el.supplement] }
      } else {
        [#el.supplement]
      }
      block(width: 100%, above: 0pt, below: 4pt)[
        #link(loc)[*#head_lbl*#cap_part #box(width: 1fr, repeat[.]) #pg]
      ]
    } else {
      it
    }
  }
  outline(
    title: title,
    target: selector.or(
      figure.where(kind: "cummings-result"),
      figure.where(kind: "cummings-custom"),
    ),
  )
}

#let cummings_backmatter(doc) = {
  set heading(numbering: none)
  doc
}

#let cummings_title_page(
  title: "Book Title",
  subtitle: "Lecture Notes & Textbook",
  author: "Author Name",
  affiliation: none,
  theme: "playful",
  palette_override: (:),
) = {
  let pal = _get_pal(theme, palette_override)
  page(header: none, footer: none)[
    #v(0.15in)
    #line(length: 100%, stroke: 1.0pt + pal.rule)
    #v(-9pt)
    #line(length: 100%, stroke: 0.4pt + pal.rule)
    #v(42pt)
    #align(center)[
      #text(size: 32pt, weight: "bold", fill: pal.chap)[#title]
      #v(16pt)
      #text(size: 14.4pt)[#subtitle]
      #v(22pt)
      #line(length: 30%, stroke: 0.4pt + pal.rule)
      #v(22pt)
      #text(size: 20pt)[#smallcaps[#author]]
      #if affiliation != none [
        #v(12pt)
        #text(size: 12pt, style: "italic")[#affiliation]
      ]
    ]
    #v(1fr)
    #line(length: 100%, stroke: 0.4pt + pal.rule)
    #v(-9pt)
    #line(length: 100%, stroke: 1.0pt + pal.rule)
    #v(0.15in)
    #metadata("title-end")<cummings-page-end>
  ]
}

// Floating-tab Cummings box builder (outermost figure enables @ref + Named Results outline)
#let cummings_box(
  kind: "Theorem",
  token: "thm",
  numbered: true,
  num: none,
  name: none,
  head: none,
  tab: none,
  breakable: false,
  body,
) = {
  let cap_content = if head != none {
    [—]
  } else if name != none {
    [#name]
  } else {
    [—]
  }
  let fig_kind = if numbered and num == none and head == none {
    "cummings-result"
  } else if numbered and (num != none or head != none) {
    "cummings-custom"
  } else {
    "cummings-unnum"
  }
  figure(
    kind: fig_kind,
    supplement: if head != none { [#head] } else { kind },
    caption: cap_content,
    numbering: if head != none {
      _n => []
    } else if numbered and num == none {
      "1"
    } else if numbered and num != none {
      _n => [#num]
    } else {
      _n => []
    },
  )[#context {
    let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
    let accent = pal.at(token, default: pal.thm)
    let bg = pal.at(token + "_bg", default: pal.thm_bg)
    let tab_label = if tab != none { tab } else { kind + "." }

    let chap_vals = counter(heading).get()
    let ch = if chap_vals.len() > 0 { chap_vals.first() } else { 0 }
    let raw_n = counter(figure.where(kind: "cummings-result")).get().first()
    let disp = if num != none {
      str(num)
    } else if numbered {
      if ch > 0 { str(ch) + "." + str(raw_n) } else { str(raw_n) }
    } else {
      ""
    }
    let lead_txt = if head != none {
      head
    } else if disp != "" {
      kind + " " + disp
    } else {
      kind
    }
    let leadin = [
      #text(weight: "bold", fill: accent)[#lead_txt]#if name != none [ #emph[(#name)]]#text(weight: "bold", fill: accent)[.]
    ]
    let tab_box = box(
      fill: accent,
      inset: (x: 21.2pt, top: 7.2pt, bottom: 6.5pt),
      text(fill: white, weight: "bold", size: 12pt)[#tab_label],
    )

    v(24pt, weak: true)
    if not breakable {
      block(
        width: 100%,
        breakable: false,
        above: 0pt,
        below: 0pt,
        inset: (top: 13.2pt),
      )[
        #block(
          width: 100%,
          breakable: false,
          above: 0pt,
          below: 0pt,
          fill: bg,
          stroke: 2pt + accent,
          inset: (left: 7.5pt, right: 7.5pt, top: 18pt, bottom: 9.5pt),
        )[
          #set par(first-line-indent: 0pt)
          #leadin #body
        ]
        #place(top + left, dx: 13.2pt, dy: -13.2pt, tab_box)
      ]
    } else {
      // Sticky top-frame header strip glued with zero gap onto breakable body block
      block(width: 100%, breakable: true, above: 0pt, below: 0pt, inset: (top: 13.2pt))[
        #block(
          width: 100%,
          breakable: false,
          sticky: true,
          above: 0pt,
          below: 0pt,
        )[
          #block(
            width: 100%,
            above: 0pt,
            below: 0pt,
            fill: bg,
            stroke: (top: 2pt + accent, left: 2pt + accent, right: 2pt + accent),
            inset: (left: 7.5pt, right: 7.5pt, top: 18pt, bottom: 3pt),
          )[
            #par(first-line-indent: 0pt)[#leadin]
          ]
          #place(top + left, dx: 13.2pt, dy: -13.2pt, tab_box)
        ]
        #block(
          width: 100%,
          breakable: true,
          above: 0pt,
          below: 0pt,
          fill: bg,
          stroke: (left: 2pt + accent, right: 2pt + accent, bottom: 2pt + accent),
          inset: (left: 7.5pt, right: 7.5pt, top: 2pt, bottom: 9.5pt),
        )[
          #set par(first-line-indent: 0pt)
          #body
        ]
      ]
    }
    v(14pt, weak: true)
  }]
}

// Complete 16-box family
#let definition = cummings_box.with(kind: "Definition", token: "def")
#let fact = cummings_box.with(kind: "Fact", token: "ex")
#let notation = cummings_box.with(kind: "Notation", token: "def")
#let axiom = cummings_box.with(kind: "Axiom", token: "ex")
#let property = cummings_box.with(kind: "Property", token: "ex")
#let proposition = cummings_box.with(kind: "Proposition", token: "prop")
#let theorem = cummings_box.with(kind: "Theorem", token: "thm")
#let lemma = cummings_box.with(kind: "Lemma", token: "lem")
#let corollary = cummings_box.with(kind: "Corollary", token: "cor")
#let principle = cummings_box.with(kind: "Principle", token: "prin")
#let conjecture = cummings_box.with(kind: "Conjecture", token: "conj")
#let fakeproposition = cummings_box.with(kind: "Fake Proposition", token: "conj")
#let example = cummings_box.with(kind: "Example", token: "ex")
#let examplelong = cummings_box.with(kind: "Example", token: "ex", breakable: true)
#let remark = cummings_box.with(kind: "Remark", token: "rem", numbered: false)
#let notebox = cummings_box.with(kind: "Note", token: "rem", numbered: false)

// Unboxed proofs & variants (supports multiple paragraphs and display equations safely)
#let cummings_proof(label: "Proof.", starred: false, body) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  v(10pt, weak: true)
  block(width: 100%, above: 0pt, below: 8pt)[
    #text(weight: "bold", style: "italic", fill: pal.proof)[#label]#h(0.4em)#body
    #if not starred [
      #h(1fr)#box[#text(fill: pal.proof)[□]]
    ]
  ]
}

#let fake_proof(label: "Fake Proof.", body) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  v(10pt, weak: true)
  block(width: 100%, above: 0pt, below: 8pt)[
    #text(style: "italic", fill: pal.conj)[#label]#h(0.4em)#body#h(1fr)#box[
      #text(fill: rgb("#FF0000"), weight: "bold")[☒]
    ]
  ]
}

#let proof_idea(label: "Proof Idea.", body) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  v(10pt, weak: true)
  block(width: 100%, above: 0pt, below: 6pt)[
    #text(weight: "bold", fill: pal.idea)[#label]#h(0.4em)#body
  ]
}

#let proof_sketch(label: "Proof Sketch.", body) = proof_idea(label: label, body)
#let scratch_work(label: "Scratch Work.", body) = proof_idea(label: label, body)
#let solution(label: "Solution.", body) = cummings_proof(label: label, body)

#let proof_outline(body) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  v(10pt, weak: true)
  block(
    width: 100%,
    fill: pal.outline_bg,
    stroke: 0.4pt + pal.outline,
    inset: (x: 12pt, y: 10pt),
  )[#body]
  v(10pt, weak: true)
}

#let proof_step(title, body) = {
  v(4pt, weak: true)
  if body == [] {
    block(width: 100%, breakable: false, sticky: true, above: 0pt, below: 0pt)[
      #par(first-line-indent: 0pt)[#underline[#title]]
    ]
  } else {
    par(first-line-indent: 0pt)[#underline[#title] #body]
  }
}

#let cummings_connective(word) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  parbreak()
  v(5pt)
  block(
    width: 100%,
    breakable: false,
    sticky: true,
    above: 0pt,
    below: 0pt,
  )[
    #align(center)[#text(style: "italic", fill: pal.rule)[#word]]
  ]
  v(5pt)
}

// Banners & Headings
#let cummings_banner(title, inline: false) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  if not inline { pagebreak(weak: true) } else { v(18pt, weak: true) }
  align(center)[
    #text(size: if inline { 18pt } else { 24pt })[
      #text(fill: pal.chap)[—] #title #text(fill: pal.chap)[—]
    ]
  ]
  v(12pt, weak: true)
}

#let cummings_minibanner(title) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  v(12pt, weak: true)
  align(center)[
    #text(size: 11pt)[
      #text(fill: pal.chap)[–] #title #text(fill: pal.chap)[–]
    ]
  ]
  v(6pt, weak: true)
}

#let cummings_unnumchap(title) = {
  heading(level: 1, numbering: none)[#title]
}

#let cummings_appendix(title) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  pagebreak(weak: true)
  v(36pt)
  text(size: 24.88pt, weight: "bold")[
    #text(fill: pal.chap)[Appendix:]#h(0.45em)#title
  ]
  v(40.6pt)
}

// Exercises
#let exercises(inline: false, body) = {
  cummings_banner("Exercises", inline: inline)
  body
}

#let exercise(num: none, starred: false, body) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  if num == none { _ex_counter.step() }
  let chap_vals = counter(heading).get()
  let ch = if chap_vals.len() > 0 { chap_vals.first() } else { 0 }
  let disp = if num != none {
    str(num)
  } else if ch > 0 {
    str(ch) + "." + str(_ex_counter.get().first() + 1)
  } else {
    str(_ex_counter.get().first() + 1)
  }
  v(15pt, weak: true)
  block(width: 100%, above: 0pt, below: 0pt)[
    #if starred { place(top + left, dx: -0.9em)[#text(fill: pal.prop)[\*]] }
    #set par(first-line-indent: 0pt)
    #text(size: 12pt, weight: "bold", fill: pal.prop)[Exercise #disp.] #body
  ]
}

// Figures, tables, callouts & math bridge placeholders
#let cummings_fig(caption: none, content) = figure(
  kind: image,
  supplement: [Figure],
  caption: caption,
)[
  #v(8pt, weak: true)
  #content
  #v(8pt, weak: true)
]

#let cummings_table(caption: none, body) = figure(
  kind: table,
  supplement: [Table],
  caption: caption,
)[
  #align(center)[#body]
]

#let cummings_marginnote(body) = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  block(
    width: 100%,
    fill: pal.thm_bg,
    stroke: 0.5pt + pal.rule,
    inset: 6pt,
  )[#text(size: 8.5pt)[#body]]
}

#let cummings_upsidedown(body) = rotate(180deg, reflow: true)[#body]

#let cummings_raw_math_todo(reason: "unsupported", raw: "") = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  block(
    width: 100%,
    fill: pal.ex_bg,
    stroke: 0.8pt + pal.conj,
    inset: 6pt,
  )[
    #text(size: 9pt, weight: "bold", fill: pal.conj)[[MATH TODO: #reason]]
    #h(0.5em)
    #raw
  ]
}

#let cummings_raw_math_inline(reason: "unsupported", raw: "") = context {
  let pal = _get_pal(_theme_state.get(), _palette_override_state.get())
  box(
    fill: pal.ex_bg,
    stroke: 0.5pt + pal.conj,
    inset: (x: 3pt, y: 1pt),
    text(size: 9pt)[#raw],
  )
}
