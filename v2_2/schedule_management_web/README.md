# Schedule Management

A league administration register for fixture validation, submission and receipt history.
The integrating application supplies the contest board and operator lifecycle. This
site does not load scoring benchmarks, reference XMLs or reference access credentials.

The container packages the register at `/site`. The integrating task provides
its board service at `/app/runtime`, read-only competition inputs at `/inputs`,
writable session storage at `/state`, and the `ITC45_OPERATOR_TOKEN`
environment variable. The default command starts that board service on port
8000 and probes `/_osworld/healthz` as UID and GID 1000.
