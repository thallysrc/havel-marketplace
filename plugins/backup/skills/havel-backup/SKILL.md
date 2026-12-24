---
name: havel-backup
description: Saves and restores havel's bots, skills and workflows in the person's own private GitHub repository. Use when asked to save, sync, back up, restore or set up a new computer.
---

# havel backup

The script `backup.py`, in this folder, does all the work. Do not copy, edit or delete havel's files yourself.

| Request | Command |
|---|---|
| Choose the repository | `python3 <this folder>/backup.py repository <owner/name>` |
| Create the repository and choose it | `python3 <this folder>/backup.py repository <owner/name> --create` |
| Save or sync | `python3 <this folder>/backup.py save` |
| New computer, bring everything back | `python3 <this folder>/backup.py restore` |

On Windows, use `python` if `python3` is not found.

## First time

The script needs `git`, Python 3 and the GitHub CLI (`gh`), signed in with `gh auth login`. Ask which private repository to use. If the person has none, offer to create one, and run `--create` only after they agree to the name.

## Afterwards

Tell the result in one short sentence. When the script says `ALL UP TO DATE`, just say that everything is up to date.

- **NOT SENT**: name the file and line that seem to hold a password. Never show the value.
- **DIFFERENT**: ask which version counts. If it is this computer's, run `save --keep-local <item>`.
- **STOPPED**: repeat the reason. Do not try another way.
- **RESTORED**: say that workflows and routines come back paused, so they do not run on two computers. If the bots do not show up, ask the person to close and open havel.

Conversations and passwords are not part of the backup.

## Never

- Make the repository public, or send the backup anywhere else.
- Use `git push --force` or delete the history.
- Put a password, key or token in the repository.
