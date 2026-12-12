from dataclasses import replace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.inference import (
    DataClass,
    DecisionReason,
    InferenceGateway,
    InferenceRequest,
    Operation,
    ProcessingPolicy,
    Provider,
    ResultStatus,
    Route,
)

CANARY = "synthetic sensitive tender detail"
PUBLIC_NOTICE = "synthetic public procurement notice"


@pytest.fixture
def request_template():
    return InferenceRequest(
        organization_id=uuid4(),
        run_id=uuid4(),
        operation=Operation.GENERATE,
        payload=CANARY,
        source_classes=(DataClass.C2,),
    )


@pytest.mark.parametrize("operation", list(Operation))
@pytest.mark.parametrize("data_class", [DataClass.C1, DataClass.C2])
def test_local_only_blocks_before_any_hosted_call(request_template, operation, data_class):
    decisions = []
    hosted = Mock(spec=Provider)
    gateway = InferenceGateway(record_decision=decisions.append, approved_public_provider=hosted)
    request = replace(request_template, operation=operation, source_classes=(data_class,))

    result = gateway.invoke(request)

    assert result.status is ResultStatus.BLOCKED
    assert result.error_code == "POLICY_BLOCKED"
    assert result.decision.route is Route.BLOCKED
    assert result.decision.reason is DecisionReason.NO_LOCAL_ROUTE
    assert result.decision.data_class is data_class
    assert result.decision.operation is operation
    assert result.decision.run_policy is ProcessingPolicy.LOCAL_ONLY
    assert result.decision.current_policy is ProcessingPolicy.LOCAL_ONLY
    assert result.decision.organization_id == request.organization_id
    assert result.decision.run_id == request.run_id
    assert decisions == [result.decision]
    assert CANARY not in repr((request, result, decisions))
    hosted.invoke.assert_not_called()


@pytest.mark.parametrize(
    ("classes", "expected"),
    [
        ((DataClass.C0, DataClass.C1), DataClass.C1),
        ((DataClass.C1, DataClass.C2), DataClass.C2),
        ((DataClass.C0, None), DataClass.C2),
        ((), DataClass.C2),
    ],
)
def test_restricted_and_unknown_sources_stay_local(request_template, classes, expected):
    hosted, local = Mock(spec=Provider), Mock(spec=Provider)
    local.invoke.return_value = "synthetic local response"
    gateway = InferenceGateway(
        record_decision=Mock(), local_provider=local, approved_public_provider=hosted
    )
    request = replace(
        request_template,
        source_classes=classes,
        run_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
        current_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
    )

    result = gateway.invoke(request)

    assert result.status is ResultStatus.SUCCEEDED
    assert result.decision.route is Route.LOCAL
    assert result.decision.data_class is expected
    local.invoke.assert_called_once_with(Operation.GENERATE, CANARY)
    hosted.invoke.assert_not_called()


@pytest.mark.parametrize("operation", [Operation.GENERATE, Operation.EMBED, Operation.EVALUATE])
def test_public_route_requires_a_recorded_decision_before_dispatch(request_template, operation):
    decisions = []
    hosted, local = Mock(spec=Provider), Mock(spec=Provider)

    def provide(_operation, _payload):
        assert len(decisions) == 1 and decisions[0].route is Route.HOSTED
        return "synthetic hosted response"

    hosted.invoke.side_effect = provide
    gateway = InferenceGateway(
        record_decision=decisions.append, local_provider=local, approved_public_provider=hosted
    )
    public_request = replace(
        request_template,
        source_classes=(DataClass.C0,),
        payload=PUBLIC_NOTICE,
        operation=operation,
        run_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
        current_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
    )

    result = gateway.invoke(public_request)

    assert result.status is ResultStatus.SUCCEEDED
    assert result.output == "synthetic hosted response"
    hosted.invoke.assert_called_once_with(operation, PUBLIC_NOTICE)
    local.invoke.assert_not_called()


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"run_policy": ProcessingPolicy.LOCAL_ONLY}, DecisionReason.NO_LOCAL_ROUTE),
        ({"current_policy": ProcessingPolicy.LOCAL_ONLY}, DecisionReason.NO_LOCAL_ROUTE),
        ({"operation": Operation.RETRY}, DecisionReason.NO_LOCAL_ROUTE),
        ({"operation": Operation.REPAIR}, DecisionReason.NO_LOCAL_ROUTE),
        (
            {"current_policy": ProcessingPolicy.HOSTED_APPROVED_ROUTE},
            DecisionReason.UNSUPPORTED_POLICY,
        ),
        ({"current_policy": "unrecognized"}, DecisionReason.UNSUPPORTED_POLICY),
        ({"source_classes": (DataClass.C0, DataClass.C3)}, DecisionReason.OPERATIONAL_DATA),
        ({"source_classes": ("unrecognized",)}, DecisionReason.INVALID_CLASSIFICATION),
    ],
)
def test_policy_or_payload_rules_prevent_dispatch(request_template, changes, expected):
    hosted = Mock(spec=Provider)
    gateway = InferenceGateway(record_decision=Mock(), approved_public_provider=hosted)
    public_request = replace(
        request_template,
        source_classes=(DataClass.C0,),
        run_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
        current_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
    )
    assert gateway.invoke(replace(public_request, **changes)).decision.reason is expected
    hosted.invoke.assert_not_called()


def test_operational_data_cannot_reach_even_a_local_provider(request_template):
    local = Mock(spec=Provider)
    gateway = InferenceGateway(record_decision=Mock(), local_provider=local)
    result = gateway.invoke(replace(request_template, source_classes=(DataClass.C3,)))
    assert result.decision.reason is DecisionReason.OPERATIONAL_DATA
    local.invoke.assert_not_called()


def test_missing_approved_public_route_returns_a_policy_block(request_template):
    gateway = InferenceGateway(record_decision=Mock())
    request = replace(
        request_template,
        source_classes=(DataClass.C0,),
        run_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
        current_policy=ProcessingPolicy.HOSTED_PUBLIC_ONLY,
    )
    result = gateway.invoke(request)
    assert result.status is ResultStatus.BLOCKED
    assert result.decision.reason is DecisionReason.NO_APPROVED_PUBLIC_ROUTE


def test_local_timeout_does_not_fall_back_to_hosted(request_template, caplog):
    hosted, local = Mock(spec=Provider), Mock(spec=Provider)
    local.invoke.side_effect = TimeoutError(CANARY)
    gateway = InferenceGateway(
        record_decision=Mock(), local_provider=local, approved_public_provider=hosted
    )

    result = gateway.invoke(request_template)

    assert result.status is ResultStatus.FAILED
    assert result.error_code == "PROVIDER_FAILED"
    assert result.decision.route is Route.LOCAL
    assert CANARY not in repr(result) and CANARY not in caplog.text
    local.invoke.assert_called_once_with(Operation.GENERATE, CANARY)
    hosted.invoke.assert_not_called()


def test_provider_is_not_called_if_decision_cannot_be_recorded(request_template):
    local = Mock(spec=Provider)
    recorder = Mock(side_effect=RuntimeError("synthetic audit failure"))
    gateway = InferenceGateway(record_decision=recorder, local_provider=local)

    with pytest.raises(RuntimeError, match="audit failure"):
        gateway.invoke(request_template)

    local.invoke.assert_not_called()
