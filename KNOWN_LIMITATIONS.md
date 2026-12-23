# Known limitations

- M4: OTP attempt counters reset after the cooldown when a new login or resend
  issues a new code. This allows about 5 guesses per minute per account. Rate
  limits and the 60-second cooldown reduce the risk. No per-account lockout
  across codes is implemented.
- L2: If sending the OTP email fails during login, the user is still redirected
  to the verification page with no code sent.
- L3: Production startup does not validate mail settings or reject a localhost
  `APP_BASE_URL`.
