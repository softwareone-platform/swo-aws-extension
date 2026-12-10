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
- Run the `roles_sync_onboard_status` schema migration before deploying the daily agreement sync that starts the services onboarding. It adds the `agreementSync` parameter. Otherwise an onboarding started by the sync cannot be stored, and only the Teams error keeps its execution ARN.

## When To Update This Document

Update this file when the repository changes:

- migration file locations
- migration command entry points
- required execution order
- rollout or safety constraints specific to this repository
