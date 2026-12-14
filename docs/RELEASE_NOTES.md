# VANTA 0.5.53

The Updates page now answers from a six-hour cache, so a launch does not wait
on GitHub:

- A background check reuses the saved release answer for six hours. Only a
  click on **check now** skips the cache and asks GitHub again.
- A failed background check never replaces a good answer with an error. A click
  that fails names the failure in its own line and keeps the last release it
  saw under it.
- The cache lives beside the app's other data, is written atomically and is
  bounded: a corrupt or missing file is a cache miss, not a crash.
- The page still shows installed, latest and published versions, the changelog,
  the release link, the download and the restart action. Download size and
  SHA-256 are verified before a file is staged.
- Updates remain opt-in: with the policy set to **notify only**, nothing is
  downloaded until the button is pressed.

The 0.5.52 window check, the Home goal strip and the 1120x700 floor stay as
they were. The headless suite, the installer dry-run and the documentation
checks pass.

`VANTA.exe` is an unsigned Windows preview. Windows SmartScreen may warn.
