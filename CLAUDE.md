# OCR_Center

- Before changing anything the user sees, read [.interface-design/system.md](.interface-design/system.md). It outranks the installed UI skills in `.claude/skills/`. Update it in the same change.
- The web UI is plain JavaScript modules and one style sheet. Do not add a framework, Tailwind, a build step or an animation library.
- Check UI changes with `scripts/check_ui.py` (`--axe` for accessibility, `--shots` for screenshots).
