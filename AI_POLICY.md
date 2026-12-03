# AI Disclosure Policy

DraftByte uses AI tools as drafting assistance. This policy says what is
disclosed, and what it does and does not mean.

### What is disclosed

- Pull requests and commits that used AI assistance state, in the description
  or an `Assisted-by:` trailer, which tool and model were used.
- Repositories carry a provenance record (see `ai-manifest.schema.json` and
  `provenance.json`) describing which AI tools drafted which parts, as judged
  by their maintainer.

### What that disclosure is

Disclosure is **self-reported**. It is an honest statement by the author about
how the work was produced. It is not proof of correctness, not a security
certification, and not a guarantee that anything was reviewed by anyone other
than the author. Readers should treat it as context, not assurance.

### What is not required

- There is no required multi-agent workflow, pipeline, or tooling.
- AI use is not required, and human-only contributions are equally welcome.
- There is no verification score, trust score, or certification attached to
  any claim.

### Who is responsible

The human who opens a pull request or cuts a release is fully responsible for
it, the same as if they had written every line themselves. A tool's output
being involved changes nothing about that responsibility.

### Proportionality

This repository is a one-person workshop, not an organization with compliance
needs. Disclosure here is kept proportionate: state what you used, state what
you personally checked, and do not dress the rest up as more than it is.
