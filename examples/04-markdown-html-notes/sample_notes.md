---
title: Real Functions and Continuity
subtitle: Markdown and HTML Multi-Format Showcase
author: Cummings Notes Suite Contributors
theme: playful
margins: exact
---

# Continuous Functions and Compactness

## Topological Equivalence of Continuity

**Definition (Metric Continuity).** Let $(X, d_X)$ and $(Y, d_Y)$ be metric spaces. A function $f : X \to Y$ is continuous at $x_0 \in X$ if for every $\varepsilon > 0$ there exists $\delta > 0$ such that $d_X(x, x_0) < \delta$ implies $d_Y(f(x), f(x_0)) < \varepsilon$.

**Theorem (Sequential Criterion).** A map $f : X \to Y$ between metric spaces is continuous if and only if for every convergent sequence $x_n \to x$ in $X$, the image sequence satisfies $f(x_n) \to f(x)$ in $Y$.

*Proof.* Assume first that $f$ is continuous at $x$ and let $\varepsilon > 0$. Choose $\delta > 0$ satisfying the epsilon-delta condition at $x$. Since $x_n \to x$, there exists $N \in \mathbb{N}$ such that $d_X(x_n, x) < \delta$ for all $n \ge N$, yielding $d_Y(f(x_n), f(x)) < \varepsilon$.

Conversely, suppose $f$ is not continuous at $x$. Then there exists $\varepsilon_0 > 0$ such that for each $n \ge 1$ we may pick $x_n$ with $d_X(x_n, x) < 1/n$ while $d_Y(f(x_n), f(x)) \ge \varepsilon_0$, contradicting sequential convergence.

**Lemma (Compact Images).** If $K \subseteq X$ is compact and $f : X \to Y$ is continuous, then $f(K)$ is compact in $Y$.

**Corollary (Extreme Value Principle).** Every continuous real-valued function $f : K \to \mathbb{R}$ on a nonempty compact set attains its minimum and maximum values:

$$\min_{x \in K} f(x) \le f(p) \le \max_{x \in K} f(x).$$

**Example (Failure Without Compactness).** The continuous map $g(x) = 1/x$ on the open interval $(0, 1)$ is unbounded above, confirming compactness cannot be dropped in the Extreme Value Principle.

| Domain Property | Continuity Type | Image Property |
|---|---|---|
| Compact | Continuous | Compact & Bounded |
| Connected | Continuous | Connected |
| Bounded | Uniformly Continuous | Totally Bounded |

**Exercises.**

1. Prove that every continuous map on $[a, b]$ is uniformly continuous.
2. Give an example showing that continuous images of closed sets need not be closed.
