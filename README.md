# BariStore Anisette availability

The scheduler on main checks this branch every 30 minutes (at minutes 7 and 37 UTC, subject to GitHub scheduling delays). Changes to candidates.json or check.py also trigger a check. Only servers.json is consumed by the store. Its checked_at field is Unix time in UTC. If every check fails, the job fails and the previous timestamp stays unchanged.

Review operator ownership and protocol compatibility before changing candidates.json. The starting set combines BariStore 1.5.1 and HTTPS entries of kinds 1 and 2 from [SideStore](https://servers.sidestore.io/servers.json). No community feed is imported automatically.

Two direct TLS GET requests within eight seconds each must return matching, compatible, bounded v3 client metadata. Results retain the reviewed order. The job does not provision devices, send credentials or test Apple sign-in. Availability is not an endorsement by Apple or a security audit of the operator.

The additional StikStore endpoint uses the same domain as the two existing StikStore hosts. Community entries are excluded unless independently reviewed. An HTTP 200 alone does not establish operator trust.
