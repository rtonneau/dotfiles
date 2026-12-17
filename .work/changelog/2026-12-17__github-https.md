---
bump: patch
floor: patch
---
- git: GitHub URLs are no longer rewritten to SSH; clone, fetch and push use HTTPS with Git Credential Manager or `gh auth setup-git`, so no SSH key passphrase is asked.
