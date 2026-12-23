The reviewer fixture is the unmodified UTF-8 blob from
`git show 35b2f5a812e4de81621d928c48528b0ea9c83710:prompts/reviewer.md`.
Its SHA-256 is `b9e9f4e1e4aa2a38fca7e4e089f0b9ed818be86c83693ea6d35cba82f71f5269`.

Portable amendment receipts name that historical revision. They must replay its
bytes, including the final newline, rather than load the current reviewer prompt.
The real release validator checks this pin and the same-call receipt independently.
