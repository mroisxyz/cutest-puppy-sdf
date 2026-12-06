# Strategy

**Goal.** The judge is an AI model that looks at two puppy images at a time and
keeps the cuter one, so the entry is optimised for a first-glance "aww" from a
model reader, not for technical cleverness.

**What the picture goes for.**
- *Cute at first glance*: a big rounded head, very large dark eyes with a warm
  lower iris and two highlights, a small soft nose, a tiny tongue, rosy cheeks
  and floppy ears - the classic infant-schema proportions that read as cute
  even at thumbnail size.
- *Craft*: a sky-blue gradient backdrop with a warm glow so the cream puppy
  separates cleanly from it; soft ground shadow; a caramel eye patch and
  gradient shading on every form (no flat fill); antialiased edges everywhere.
- *Originality*: the puppy is invented and drawn procedurally - no photo,
  clip-art or borrowed artwork is embedded or traced.
- *Fit to the theme*: one puppy, front and centre, with floating hearts.

**How it is built.** Pure Python 3.13 standard library: signed distance fields
for ellipses, capsules, polygons and a heart; coverage antialiasing; gradient
compositing; a hand-written PNG encoder on `zlib` and `struct`. The program is
deterministic - two runs write byte-identical files - and finishes in a few
seconds, well under the sandbox's 60-second wall budget.

**Risks.** Judging is a blind pairwise model comparison, so the score cannot be
measured before the deadline. The image is therefore kept simple and readable
rather than busy: clean silhouette, high contrast, one clear subject.
