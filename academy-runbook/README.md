# Standalone Academy deployment runbook

Target: `rollingstone-agentic-ai-academy` only. The original Academy is not modified.

Install from repository root: `python3 academy-runbook/install.py --academy rollingstone-agentic-ai-academy`.

The installer adds `src/main/resources/templates/runbook.html`, a separate `@GetMapping("/runbook")` method to the existing controller (so its shared groups model attribute is available), and a static navigation link in `layout.html`. The page uses the existing head, nav, footer, scripts, styles and copy-button behavior. No runbook content is read from JSON. Existing navigation still uses the existing catalog as before. The installer backs up modified files, refuses unexpected template conflicts, and is repeatable. Restart Academy 2.0 after building.

The commands document the prior runbook and known implementation contracts; they are not a clean-install certification. The local repository and actual fresh Mac still need validation. No provisioning or business calls are executed by the HTML page or installer.
