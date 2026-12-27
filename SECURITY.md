# Security policy

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Use GitHub's private vulnerability reporting: open the **Security** tab of this repository and choose
**Report a vulnerability**.

Include what you did, what happened, and the version or commit you used. Do not paste real keys,
tokens, or private code into the report.

## Scope

unfogme listens to meeting audio and reads your code. The question or recent transcript, and the matching
code excerpts, are sent to the provider behind the model you choose. Secret files and token-like strings
are filtered out, but the filter cannot recognise every secret. Reports of secrets getting past the filter
are welcome; use made-up values to demonstrate them.
