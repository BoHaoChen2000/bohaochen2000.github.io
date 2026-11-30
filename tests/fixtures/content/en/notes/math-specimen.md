---
title: "LOCAL FIXTURE · Mathematical typesetting"
slug: math-specimen
date: 2026-01-15T09:00:00+08:00
lastmod: 2026-02-03T09:00:00+08:00
description: ""
translationKey: fixture-math
draft: true
fixture: true
topics: [methods-test]
featuredOrder: 20
homeBlock: research
nature: "Technical layout specimen"
toc: true
---

This is a technical layout specimen, not a research claim. It tests mathematics, tables, code, footnotes, and local attachments.

## Inline and display mathematics

For \(x \in \RR\), an inline expression is \(E = mc^2\). Superscripts and subscripts: \(a_i^{n+1}\). A custom macro: \(\vect{v} \in \RR^3\).

\[
\int_0^1 x^2 \, \dd x = \frac{1}{3}
\]

## Alignment and matrices

$$
\begin{aligned}
f(x) &= x^2 + 2x + 1 \\
     &= (x+1)^2
\end{aligned}
$$

$$
A = \begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix}, \qquad x_n^{2} + y_n^{2} = 1
$$

## A deliberately wide equation

$$
\underbrace{a_1+a_2+a_3+a_4+a_5+a_6+a_7+a_8+a_9+a_{10}+a_{11}+a_{12}+a_{13}+a_{14}+a_{15}+a_{16}+a_{17}+a_{18}}_{\text{A long expression to test horizontal scrolling}} = \sum_{i=1}^{18}a_i
$$

## Code, tables, and attachments

```python
# This intentionally long comment tests scrolling inside the code block without making the whole document wider than the viewport.
def square(x):
    return x * x
```

| Column one | Column two | Column three | Column four | Column five | Column six |
| --- | --- | --- | --- | --- | --- |
| Original value | Revised value | Description | More information | A longer annotation | Final value |

A footnote supports a statement without interrupting reading.[^layout]

[^layout]: This footnote exists only to verify layout and return navigation.

![A square and two perpendicular axes, for layout testing](/fixtures/diagram.svg "Layout test diagram")

Figure: a project-owned SVG test illustration.

[Download the clearly labelled test PDF](/fixtures/sample-cv.pdf)
