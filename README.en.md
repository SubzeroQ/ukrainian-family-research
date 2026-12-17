# Ukrainian family research — a skill for Claude

Helps you find Ukrainian ancestors even if you only know a few names. It asks simple questions, searches archives, civil registration books (ZAGS/RATsS) and war databases itself, checks that it isn't attaching strangers to your tree, and builds a family tree, a migration map and a surname story — each with its evidence.

It replies in the language you write in. Made with the diaspora in mind: Canada, the US, Australia, Argentina, Germany.

## Install

**Easiest:** send Claude this message:

> Install the skill from https://github.com/SubzeroQ/ukrainian-family-research

Claude will read the instructions in [README.md](README.md#інструкція-для-claude) (section «Інструкція для Claude») and do the rest. Then open a new chat and write, for example: "I want to find my Ukrainian ancestors — where do I start?"

By hand:
- **Claude Code:** `git clone https://github.com/SubzeroQ/ukrainian-family-research.git ~/.claude/skills/ukrainian-family-research`
- **Claude on the web or the app:** download `ukrainian-family-research.skill` from the [latest release](https://github.com/SubzeroQ/ukrainian-family-research/releases/latest), then Settings → Capabilities → Skills → upload.

**Updates:** the skill checks GitHub once a day and offers to update. By hand: `python3 ~/.claude/skills/ukrainian-family-research/scripts/update.py --apply`, or ask Claude "update the skill".

## What helps it most

- Names as they were written back home (Іван, not John), plus any spelling you've seen.
- A village, district (повіт / район) or oblast — even an approximate one.
- Dates of emigration, ship or port, naturalization papers: these often name the village.
- Old letters, photos with writing on the back, church certificates.

## Other assistants

Works fully in Claude Code; in Claude on the web the case lives only inside the conversation. ChatGPT or Gemini cannot install it; they can read `SKILL.md` and `references/` as advice, but the scripts and the archive search will not run there.

## Requirements

Python 3 and curl (preinstalled on Mac and Linux). For viewing scans — Pillow or ffmpeg. For PDF — Chrome, Chromium or Edge.

Your case stays on your computer. The skill does not look up living people and publishes nothing without your explicit permission.


## For developers

- `scripts/htr.py` searches names in recognised handwriting (your own page notes, PAGE XML, ALTO, JSON) tolerating pre-reform letters, look-alike letters, case endings and line-break hyphens; `htr.py variants` lists likely spellings of a surname.
- `tests/`: unit tests for the scripts and the skill itself, `python3 -m unittest discover -s tests` (also run on GitHub for every push).
- `evals/`: behaviour checks on fictional cases (namesakes, a missing record, handwriting, a living person), `python3 evals/run.py` (needs a Claude Code login).
- `tools/build.py` builds the `.skill` file for a release.

## Author

Volodymyr Butenko · [Instagram](https://instagram.com/vova.bootenko) · MIT license
