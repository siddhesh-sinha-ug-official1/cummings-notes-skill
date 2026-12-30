// Modular Typst showcase — Calibrated v5.2 Jay Cummings Style
// SPDX-License-Identifier: 0BSD
#import "cummings-style.typ": *

#let THEME = "playful"
#let TITLE = "Linear and Abstract Algebra"
#let SUBTITLE = "Original Typst v5.2 Showcase"
#let AUTHOR = "Cummings Notes Suite Contributors"

#show: doc => cummings_book(
  title: TITLE,
  subtitle: SUBTITLE,
  author: AUTHOR,
  theme: THEME,
  margins: "exact",
  paper: "us-letter",
  doc,
)

#cummings_title_page(
  title: TITLE,
  subtitle: SUBTITLE,
  author: AUTHOR,
  affiliation: "Synthetic Open-Source Example",
  theme: THEME,
)

#show: cummings_frontmatter
#outline(title: "Contents", depth: 2)
#cummings_results_outline(title: "Named Results")

#heading(level: 1, numbering: none)[Preface]

These original lecture notes demonstrate the native Typst `>= 0.12.0` *Calibrated v5.2 Cummings Style* with outermost `figure` cross-reference anchors (`@def:vspace`, `@thm:rank-nullity`), an automatic `Named Results` outline, unboxed multi-paragraph proofs, sticky breakable long examples, and bundled scalable math fonts (`New Computer Modern`).

#show: cummings_mainmatter

= Vector Spaces and Linear Maps

== Subspaces, Dimension, and Rank-Nullity

We recall the core axioms of a finite-dimensional vector space over a field $FF$.

#definition(name: "Vector Space Over a Field")[
  A #emph[vector space] over a field $FF$ is a nonempty set $V$ equipped with vector addition $V times V -> V$ and scalar multiplication $FF times V -> V$ satisfying associativity, commutativity of addition, additive identity $0$, additive inverses, scalar unity, and distributivity.
] <def:vspace>

#lemma(name: "Kernel and Image Are Subspaces")[
  Let $T : V -> W$ be a linear map between vector spaces over $FF$, defined using @def:vspace. Then both $ker(T) = \{v in V : T(v) = 0\}$ and $op("im")(T) = \{T(v) : v in V\}$ are subspaces of $V$ and $W$, respectively.
] <lem:ker-im>

#proposition(name: "Basis Extension")[
  Every linearly independent subset of a finite-dimensional vector space $V$ can be extended to a full basis of $V$.
] <prop:extend>

#theorem(name: "Rank-Nullity Theorem")[
  If $T : V -> W$ is a linear map and $V$ is finite-dimensional, then
  $
    dim(V) = dim(ker T) + dim(op("im") T).
  $
] <thm:rank-nullity>

#cummings_proof(label: "Proof of Theorem 1.4")[
  By @lem:ker-im, $ker(T)$ is a subspace of $V$, so it has a finite basis $u_1, dots.h, u_k$. Using @prop:extend, extend this list to a basis $u_1, dots.h, u_k, v_1, dots.h, v_r$ of $V$.

  We verify that $T(v_1), dots.h, T(v_r)$ form a basis of $op("im")(T)$. Any $w in op("im")(T)$ satisfies $w = T(v)$ for some linear combination of the extended basis; since $T(u_j) = 0$, the vectors $T(v_i)$ span $op("im")(T)$. Moreover, if $sum_(i=1)^r c_i T(v_i) = 0$, then $sum_(i=1)^r c_i v_i in ker(T)$, forcing all $c_i = 0$ by linear independence.
]

#corollary(name: "Equivalence for Square Matrices")[
  For any $n times n$ matrix $A in FF^(n times n)$, injectivity and surjectivity of $x |-> A x$ are equivalent by @thm:rank-nullity.
] <cor:square>

#principle(name: "Linearity Transfers Finite Basis Calculations")[
  A linear map is uniquely determined by its values on any basis.
]

#conjecture(name: "Sparse Matrix Rank Stability")[
  Random structured perturbations preserve generic rank outside a thin Zariski-closed variety.
]

#examplelong(name: "Projection Along Complementary Subspaces")[
  Let $V = RR^2$ and consider $T(x, y) = (x, 0)$. Here $ker(T) = op("span")((0, 1))$ has dimension $1$ and $op("im")(T) = op("span")((1, 0))$ has dimension $1$.

  Checking @thm:rank-nullity directly gives $1 + 1 = 2 = dim(RR^2)$. Furthermore, $T^2 = T$, so $T$ is an idempotent projection splitting $V$ as a direct sum $V = ker(T) plus.o op("im")(T)$.
]

#remark[
  Notice how `@ref` links (`Theorem 1.4`, `Lemma 1.2`) resolve automatically via the outermost `figure(kind: "cummings-result")` wrapper while floating tabs render crisply above top box rules.
]

#cummings_table(caption: [Summary of fundamental linear map invariants.])[#table(
  columns: 3,
  [*Object*], [*Definition*], [*Key Invariant*],
  [Kernel], [$\{v in V : T(v) = 0\}$], [Nullity $dim(ker T)$],
  [Image], [$\{T(v) : v in V\}$], [Rank $dim(op("im") T)$],
)]

#exercises(inline: true)[
  #exercise[
    Prove @cor:square cleanly from @thm:rank-nullity without invoking determinants.
  ]
  #exercise(starred: true)[
    Show that if $T : V -> W$ and $S : W -> U$ are linear maps, then $op("nullity")(S compose T) <= op("nullity")(T) + op("nullity")(S)$.
  ]
]
