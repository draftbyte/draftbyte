# DraftByte

DraftByte is a personal workshop for a small number of offline, dependency-light
command-line tools, built as AI-assisted drafts that a human reviews and verifies
before release. It is for people running software on constrained machines —
Termux, SSH sessions, minimal containers, CI — who want small tools and an honest
account of how they were made.

## Status

Released tools live in their own repositories — see the
[project showcase](https://draftbyte.github.io/draftby-website/): dbcheck,
pocketbox, plainaudit, envsync, deadlink, slopguard, agentsweep, and the
starter-landing template. The [live dashboard](https://github.com/draftbyte/command-center) is
also up and running.

This repository currently contains documentation and a schema:

- [`AI_POLICY.md`](AI_POLICY.md) — how AI assistance is disclosed and what a human is responsible for.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — how to propose changes.
- [`ai-manifest.schema.json`](ai-manifest.schema.json) — a draft schema for AI provenance manifests (under revision).
- [`provenance.json`](provenance.json) — the provenance record for this repository itself.

## Standards in this repository

- [AI disclosure policy](AI_POLICY.md)
- [Contribution guidelines](CONTRIBUTING.md)
- [AI manifest schema](ai-manifest.schema.json)
- [Security policy](SECURITY.md)
- [Code of conduct](CODE_OF_CONDUCT.md)

Claims about what has been verified are made by the maintainer, self-reported,
and limited to what the files in a repository actually show. Nothing here is a
certification, and every tool is released with its own provenance record.

## License

MIT. See [`LICENSE`](LICENSE).
