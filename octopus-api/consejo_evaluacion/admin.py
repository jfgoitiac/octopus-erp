from django.contrib import admin

from .models import (
    AdjustmentApproval,
    AdjustmentProposal,
    CouncilAuditLog,
    CouncilConfiguration,
    CouncilIdempotencyRecord,
    CouncilMinutes,
    CouncilParticipant,
    CouncilSession,
    CouncilStudent,
    EvaluationCouncil,
    GradeAdjustment,
    GradeSnapshot,
)

for model in (
    CouncilConfiguration,
    EvaluationCouncil,
    CouncilSession,
    CouncilParticipant,
    CouncilStudent,
    GradeSnapshot,
    AdjustmentProposal,
    AdjustmentApproval,
    GradeAdjustment,
    CouncilMinutes,
    CouncilAuditLog,
    CouncilIdempotencyRecord,
):
    admin.site.register(model)
