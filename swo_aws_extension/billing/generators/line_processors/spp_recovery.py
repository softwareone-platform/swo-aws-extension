from typing import override

from swo_aws_extension.billing.generators.line_processors.base import (
    JournalLineProcessor,
)
from swo_aws_extension.billing.models.context import LineProcessorContext
from swo_aws_extension.billing.models.journal_line import JournalLine
from swo_aws_extension.billing.models.usage import ServiceMetric
from swo_aws_extension.constants import DEC_ZERO

SPP_PREFIX = "SPP - "
SPP_SUFFIX = (
    " - Invoice amount is 0 with credits applied. The SPP value will not be "
    "charged to the customer."
)


SPP_USAGE_COVERED_SUFFIX = (
    " - Usage is covered by credits. The SPP value will not be charged to the customer."
)


class SppRecoveryJournalLineProcessor(JournalLineProcessor):
    """Generates SPP recovery lines when the credits cover the usage.

    The SPP discount is the provider benefit and is normally excluded from the
    journal. When the principal invoice amount is zero (usage fully covered by
    credits), every SPP metric is returned to the customer so the journal
    reconciles to the zero invoice, including SPP on usage whose credit is
    reported under a different service.

    When the credits cover the whole usage but the invoice is above zero because of
    charges the credits do not reach (support, registrar), only the SPP discount on
    usage is returned. The SPP discount on support stays with the provider.
    """

    def __init__(self) -> None:
        super().__init__(prefix_name=SPP_PREFIX, suffix_name=SPP_SUFFIX)
        self._usage_covered_processor = JournalLineProcessor(
            prefix_name=SPP_PREFIX, suffix_name=SPP_USAGE_COVERED_SUFFIX
        )

    @override
    def process(
        self,
        metric: ServiceMetric,
        context: LineProcessorContext,
    ) -> list[JournalLine]:
        """Process an SPP metric, only returned to the customer when credits cover the usage.

        Args:
            metric: The service metric to process.
            context: Shared context for the current account.

        Returns:
            List of journal lines (empty unless the SPP discount is returned).
        """
        if context.organization_invoice.principal_invoice_amount == DEC_ZERO:
            return super().process(metric, context)
        if context.usage_covered_by_credits and metric.service_name not in context.support_services:
            return self._usage_covered_processor.process(metric, context)
        return []
