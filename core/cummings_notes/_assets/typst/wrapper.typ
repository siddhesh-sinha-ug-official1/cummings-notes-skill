// Modular Typst master shell — Calibrated v5.2 Jay Cummings Style
// SPDX-License-Identifier: 0BSD
#import "cummings-style.typ": *

#let THEME = "playful" // playful | grayscale | cobalt | forest | burgundy
#let TITLE = "Book or Lecture Notes Title"
#let SUBTITLE = "Typeset in Calibrated v5.2 Cummings Style"
#let AUTHOR = "Author Name"

#show: doc => cummings_book(
  title: TITLE,
  subtitle: SUBTITLE,
  author: AUTHOR,
  theme: THEME,
  margins: "exact",
  paper: "us-letter",
  doc,
)

#cummings_title_page(title: TITLE, subtitle: SUBTITLE, author: AUTHOR, theme: THEME)

#show: cummings_frontmatter
#outline(title: "Contents", depth: 2)

#show: cummings_mainmatter
// #include "chapters/ch01.typ"
