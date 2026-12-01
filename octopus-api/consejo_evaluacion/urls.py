from django.urls import path

from .views import (
    CouncilConfigurationDetailView,
    CouncilConfigurationListCreateView,
    EvaluationCouncilDetailView,
    EvaluationCouncilIniciarView,
    EvaluationCouncilListCreateView,
    EvaluationCouncilParticipantesView,
    EvaluationCouncilPreparacionView,
    EvaluationCouncilPrepararView,
    EvaluationCouncilReanudarView,
    EvaluationCouncilSuspenderView,
)
from .views_cierre import (
    EvaluationCouncilActaView,
    EvaluationCouncilBoletinesView,
    EvaluationCouncilCerrarView,
    EvaluationCouncilPrevisualizarCierreView,
    EvaluationCouncilReabrirView,
)
from .views_colaboracion import (
    EvaluationCouncilEventosView,
    EvaluationCouncilPropuestaDecidirView,
    EvaluationCouncilPropuestasView,
    EvaluationCouncilSnapshotBloqueoView,
    EvaluationCouncilSyncView,
)
from .views_matriz import (
    EvaluationCouncilMatrizView,
    EvaluationCouncilSessionControlView,
    EvaluationCouncilSimularView,
    EvaluationCouncilStudentFichaView,
    EvaluationCouncilStudentUpdateView,
)

urlpatterns = [
    path('configuraciones/', CouncilConfigurationListCreateView.as_view()),
    path('configuraciones/<int:pk>/', CouncilConfigurationDetailView.as_view()),
    path('consejos/', EvaluationCouncilListCreateView.as_view()),
    path('consejos/<int:pk>/', EvaluationCouncilDetailView.as_view()),
    path('consejos/<int:pk>/preparacion/', EvaluationCouncilPreparacionView.as_view()),
    path('consejos/<int:pk>/preparar/', EvaluationCouncilPrepararView.as_view()),
    path('consejos/<int:pk>/participantes/', EvaluationCouncilParticipantesView.as_view()),
    path('consejos/<int:pk>/iniciar/', EvaluationCouncilIniciarView.as_view()),
    path('consejos/<int:pk>/suspender/', EvaluationCouncilSuspenderView.as_view()),
    path('consejos/<int:pk>/reanudar/', EvaluationCouncilReanudarView.as_view()),
    path('consejos/<int:pk>/matriz/', EvaluationCouncilMatrizView.as_view()),
    path('consejos/<int:pk>/sesion/', EvaluationCouncilSessionControlView.as_view()),
    path('consejos/<int:pk>/estudiantes/<int:student_id>/', EvaluationCouncilStudentUpdateView.as_view()),
    path('consejos/<int:pk>/estudiantes/<int:student_id>/ficha/', EvaluationCouncilStudentFichaView.as_view()),
    path('consejos/<int:pk>/estudiantes/<int:student_id>/simular/', EvaluationCouncilSimularView.as_view()),
    path('consejos/<int:pk>/propuestas/', EvaluationCouncilPropuestasView.as_view()),
    path('consejos/<int:pk>/propuestas/<int:prop_id>/decidir/', EvaluationCouncilPropuestaDecidirView.as_view()),
    path('consejos/<int:pk>/snapshots/<int:snap_id>/bloqueo/', EvaluationCouncilSnapshotBloqueoView.as_view()),
    path('consejos/<int:pk>/eventos/', EvaluationCouncilEventosView.as_view()),
    path('consejos/<int:pk>/sync/', EvaluationCouncilSyncView.as_view()),
    path('consejos/<int:pk>/previsualizar-cierre/', EvaluationCouncilPrevisualizarCierreView.as_view()),
    path('consejos/<int:pk>/cerrar/', EvaluationCouncilCerrarView.as_view()),
    path('consejos/<int:pk>/reabrir/', EvaluationCouncilReabrirView.as_view()),
    path('consejos/<int:pk>/acta/', EvaluationCouncilActaView.as_view()),
    path('consejos/<int:pk>/boletines/', EvaluationCouncilBoletinesView.as_view()),
]
