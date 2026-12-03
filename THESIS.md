# DraftByte — Thesis

## What DraftByte is

DraftByte is a one-person workshop of small tools. Each tool is designed to run
offline, with no runtime dependencies, on constrained machines: Termux on
Android, plain SSH sessions, minimal containers, and CI runners. If a tool
needs more than the Python standard library (or the shell already on the
machine), it is redesigned or cut.

The core practice is the pairing of two activities:

1. **AI drafts.** An assistant writes the first version of code, docs, or
   configuration.
2. **Visible, honest human audit.** A person reviews the draft, edits it, and
   records what was checked and what was not — in public, next to the work.

The value is not in automating review. It is in making the review's existence,
scope, and limits legible to a stranger.

## What the audit records are — and are not

Every audit record in this repository is **self-reported**. This must be read
literally:

- An audit record is **not proof** that anything was actually reviewed.
- It is **not certification** of any quality, safety, or provenance property.
- It is **not AI detection**, and makes no claim about how much of a file was
  machine-generated versus human-written.

A record is a statement by one person about what they did. A reader can weigh
it, but nothing here can verify it beyond the mechanical checks described
below.

## What DraftByte refuses to be

- **Not an organization.** DraftByte runs on a personal account. There is no
  "Organization Standards" document because there is no organization.
- **Not a lab.** No research program, no experiments framed as studies.
- **Not an industry standard.** The formats here are personal conventions, not
  proposals to govern anyone else's workflow.
- **Not an AI showcase.** The interesting part is the audit, not the model.
- **No trust scores.** No numeric rating of humans, repos, or commits.
- **No "AI-free" or "100% verified" claims.** These phrases are uncheckable
  and therefore banned from this project's own writing.
- **At most ~3 active projects.** Focus is a hard constraint, not a goal.
- **No second project before the first reaches v1.0 and has real use.**
  Until the flagship tool ships and is actually used (including on this
  repository itself), nothing else gets started.

## The defect being fixed

The current `ai-manifest.json` is a form, not a record. Its schema has no
`required` inside `audit`, no `additionalProperties: false`, and binds claims
to nothing. `{"audit": {}}` validates. A manifest that looks strict but
carries zero information is worse than no manifest at all: a reader who
understands JSON Schema will see the gap, and the appearance of discipline
without its substance is the exact failure mode DraftByte exists to avoid.

The fix has three parts:

1. **Claims bound to commits.** Each claim names the commit it applies to.
   If the claimed commit is not the current HEAD, the record's status is
   visibly `stale` — nothing is silently re-validated.
2. **Content-hashed evidence.** Each claim points to an evidence file in the
   repository (or an immutable URL) with a content hash. Evidence cannot be
   swapped after the fact without detection.
3. **Checkable by a stranger.** One small command verifies the hashes and the
   commit binding and exits non-zero on failure. The checker is a single
   file using only the standard library, small enough to be read in one
   sitting. A stranger with `git` and `python3` can run it offline and see
   for themselves what holds and what does not.

This changes audit claims from *asserted* to *derived*: the checker does not
believe the record, it recomputes what can be recomputed and reports the rest
as explicitly unverified. "What was NOT verified" is a mandatory field, not
an optional disclosure. The format asks for no prompt transcripts, no private
data, and makes no claim to replace SLSA, CycloneDX-style SBOMs, or
Scorecard — it covers a narrower thing: one person's stated audit trail.

## The commitment, stated plainly

DraftByte publishes small tools and honest, self-reported audit records that
are mechanically bound to commits and evidence. Anyone can re-run the check.
Nothing here proves safety, detects AI, or earns trust beyond what a stranger
can verify with one readable command.

*Source material: `/workspace/draftbyte/MASTER_PLAN.md` (§1 position, §2
defect, §3 flagship).*
