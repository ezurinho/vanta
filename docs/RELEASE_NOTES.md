# VANTA 0.3.7

Windows preview, built from the tag. Verify every download against
`SHA256SUMS.txt`.

## Debug page

- Every state says what is true. A probe that fails now clears the four
  engine rows instead of leaving green "Active" rows under a sentence that
  says the manager did not answer. The reason goes to Logs.
- A probe cancelled by hiding the page is asked again when the page comes
  back, and the follow timer keeps running instead of freezing after the
  first frame.
- A new session clears the previous frame's numbers, and the frame carries
  the mode it was played in.
- The copied report is grouped under the page's own headings, with a blank
  line between cards; each card's sentence travels with its rows.
- Copy stays anchored when the "Copied" receipt appears, and uses a copy
  icon rather than code brackets.

## Shell

- `Ctrl 0` opens the tenth page (Debug); `Ctrl 1`-`Ctrl 9` keep their order.
- The packaged selftest shows Debug, checks its rows and reads the copied
  report (35 checks).

## Limits

The live route has not been run armed against the game. It is screen-only
and never reads memory or touches game files. The full list, including
display scales and untested emulators, is in the README.

## Checks

The tag is built only after ruff and the full suite pass. The release
executable runs its own selftest before upload.
