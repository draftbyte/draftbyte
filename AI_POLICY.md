# AI Drafting & Verification Policy

Repositories under **DraftByte** are produced through partitioned multi-agent AI workflows paired with human sign-off.

### Core Rules

1. **Manifest Transparency:** Every repository must include a root `ai-manifest.json` specifying the workflow type, models involved, and audited components.
2. **Zero Blind Merges:** No AI-generated code is tagged as a release (`v0.1.0+`) without manual review of architecture, security boundaries, and resource usage.
3. **Minimal Dependencies:** External libraries are avoided unless strictly necessary; standard library implementations are preferred.
4. **Clear Versioning:**
   - `v0.0.x` — Unaudited or experimental AI draft.
   - `v0.1.0+` — Human-audited, tested, and ready for general use.
