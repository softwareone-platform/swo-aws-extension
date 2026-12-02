# Migrations

Shared migration knowledge lives in:

- [knowledge/migrations.md](https://github.com/softwareone-platform/mpt-extension-skills/blob/main/knowledge/migrations.md)
- [knowledge/make-targets.md](https://github.com/softwareone-platform/mpt-extension-skills/blob/main/knowledge/make-targets.md)

This file documents repository-specific migration behavior only.

## Migration Files

Repository migration scripts live in [`migrations/`](../migrations).

This repository uses the standard migration workflow and standard make-based command wiring used across related repositories. Use the shared migration knowledge above as the primary reference.

## Repository-Specific Constraints

- Migration commands are exposed through [`make/migrations.mk`](../make/migrations.mk) and run `mpt-service-cli migrate` inside the Docker-based app container.
- Repository job and billing flows under [`swo_aws_extension/flows/jobs/`](../swo_aws_extension/flows/jobs) are business workflows, not `mpt-service-cli` migrations.
- Changes to reporting, billing journal generation, or querying logic do not automatically require a new schema or data migration.
- The `pls_charge_percentage` schema migration sets `plsChargePercentage` to `5` on every active agreement that does not have it, regardless of `EXT_PLS_CHARGE_PERCENTAGE`. In an environment where that setting is not `5`, those agreements change their PLS charge to 5% once the migration runs.
- Deploy the validation change that hides `masterPayerID` before running the `master_payer_id_visible` schema migration. Otherwise every regular draft shows the parameter until the deploy completes.
- Run the `termination_parameters` schema migration before a termination order reaches the new pipeline. It creates `terminationPhase`, `crmCommitmentTicketId` and `offboardExecutionArn` on the product. The `terminationPhase` options follow the termination pipeline order, starting with `processFixedCommitment` and `processNoticePeriod`. It does not change the `phase` parameter. It adds the new parameters to Active and Updating agreements. An agreement that fails to update is logged and skipped, and the migration continues with the other agreements. At the end, the migration fails and lists the agreements it could not update. SetupContext stops a termination order on an agreement without the parameters, with a Teams notification.

## When To Update This Document

Update this file when the repository changes:

- migration file locations
- migration command entry points
- required execution order
- rollout or safety constraints specific to this repository
