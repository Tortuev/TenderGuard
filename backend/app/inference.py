"""Foundation gateway for server-classified model payloads and configured routes."""

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol
from uuid import UUID, uuid4


class DataClass(StrEnum):
    C0 = "C0"  # Verified public material.
    C1 = "C1"  # Personal data.
    C2 = "C2"  # Commercially sensitive or unclassified material.
    C3 = "C3"  # Operational material. Excluded from model calls.


class ProcessingPolicy(StrEnum):
    LOCAL_ONLY = "LOCAL_ONLY"
    HOSTED_PUBLIC_ONLY = "HOSTED_PUBLIC_ONLY"
    HOSTED_APPROVED_ROUTE = "HOSTED_APPROVED_ROUTE"


class Operation(StrEnum):
    GENERATE = "GENERATE"
    EMBED = "EMBED"
    RETRY = "RETRY"
    REPAIR = "REPAIR"
    EVALUATE = "EVALUATE"


class Route(StrEnum):
    LOCAL = "LOCAL"
    HOSTED = "HOSTED"
    BLOCKED = "BLOCKED"


class ResultStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class DecisionReason(StrEnum):
    INVALID_CLASSIFICATION = "INVALID_CLASSIFICATION"
    OPERATIONAL_DATA = "OPERATIONAL_DATA"
    UNSUPPORTED_POLICY = "UNSUPPORTED_POLICY"
    NO_LOCAL_ROUTE = "NO_LOCAL_ROUTE"
    NO_APPROVED_PUBLIC_ROUTE = "NO_APPROVED_PUBLIC_ROUTE"


@dataclass(frozen=True)
class InferenceRequest:
    """Internal request built from authorized sources and server-owned policies."""

    organization_id: UUID
    operation: Operation
    payload: str = field(repr=False)
    source_classes: tuple[DataClass | None, ...]
    run_id: UUID | None = None
    run_policy: ProcessingPolicy = ProcessingPolicy.LOCAL_ONLY
    current_policy: ProcessingPolicy = ProcessingPolicy.LOCAL_ONLY

    def __post_init__(self) -> None:
        if not isinstance(self.operation, Operation):
            raise ValueError("An internal inference operation is required")


@dataclass(frozen=True)
class GatewayDecision:
    call_id: UUID
    organization_id: UUID
    run_id: UUID | None
    operation: Operation
    data_class: DataClass | None
    run_policy: ProcessingPolicy | None
    current_policy: ProcessingPolicy | None
    route: Route
    reason: DecisionReason | None = None


@dataclass(frozen=True)
class InferenceResult:
    status: ResultStatus
    decision: GatewayDecision
    output: str | None = field(default=None, repr=False)
    error_code: str | None = None


class ProviderError(Exception):
    """Provider adapters translate expected transport and response failures to this error."""


class Provider(Protocol):
    def invoke(self, operation: Operation, payload: str) -> str: ...


def effective_data_class(source_classes: tuple[DataClass | None, ...]) -> DataClass:
    """Keep the highest source class, with a conservative default for unknown sources."""
    return max(
        (DataClass.C2 if source is None else DataClass(source) for source in source_classes),
        default=DataClass.C2,
    )


class InferenceGateway:
    def __init__(
        self,
        *,
        record_decision: Callable[[GatewayDecision], None],
        local_provider: Provider | None = None,
        approved_public_provider: Provider | None = None,
    ) -> None:
        self._record_decision = record_decision
        self._local_provider = local_provider
        self._approved_public_provider = approved_public_provider

    def invoke(self, request: InferenceRequest) -> InferenceResult:
        decision = self._decide(request)
        self._record_decision(decision)
        if decision.route is Route.BLOCKED:
            return InferenceResult(ResultStatus.BLOCKED, decision, error_code="POLICY_BLOCKED")

        provider = (
            self._local_provider
            if decision.route is Route.LOCAL
            else self._approved_public_provider
        )
        assert provider is not None
        try:
            output = provider.invoke(request.operation, request.payload)
        except (ProviderError, TimeoutError):
            return InferenceResult(ResultStatus.FAILED, decision, error_code="PROVIDER_FAILED")
        return InferenceResult(ResultStatus.SUCCEEDED, decision, output=output)

    def _decide(self, request: InferenceRequest) -> GatewayDecision:
        call_id = uuid4()
        run_policy = (
            request.run_policy if isinstance(request.run_policy, ProcessingPolicy) else None
        )
        current_policy = (
            request.current_policy if isinstance(request.current_policy, ProcessingPolicy) else None
        )

        def decision(
            data_class: DataClass | None, route: Route, reason: DecisionReason | None = None
        ) -> GatewayDecision:
            return GatewayDecision(
                call_id,
                request.organization_id,
                request.run_id,
                request.operation,
                data_class,
                run_policy,
                current_policy,
                route,
                reason,
            )

        try:
            data_class = effective_data_class(request.source_classes)
        except ValueError:
            return decision(None, Route.BLOCKED, DecisionReason.INVALID_CLASSIFICATION)
        if data_class is DataClass.C3:
            return decision(data_class, Route.BLOCKED, DecisionReason.OPERATIONAL_DATA)

        policies = (run_policy, current_policy)
        supported = (ProcessingPolicy.LOCAL_ONLY, ProcessingPolicy.HOSTED_PUBLIC_ONLY)
        if any(policy not in supported for policy in policies):
            return decision(data_class, Route.BLOCKED, DecisionReason.UNSUPPORTED_POLICY)

        # Foundation keeps follow-up calls local until the original route can be verified.
        if (
            data_class is DataClass.C0
            and all(policy is ProcessingPolicy.HOSTED_PUBLIC_ONLY for policy in policies)
            and request.operation in (Operation.GENERATE, Operation.EMBED, Operation.EVALUATE)
        ):
            if self._approved_public_provider is None:
                return decision(data_class, Route.BLOCKED, DecisionReason.NO_APPROVED_PUBLIC_ROUTE)
            return decision(data_class, Route.HOSTED)

        if self._local_provider is None:
            return decision(data_class, Route.BLOCKED, DecisionReason.NO_LOCAL_ROUTE)
        return decision(data_class, Route.LOCAL)
