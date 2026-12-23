from django.db import DatabaseError
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from .retrieval import retrieve
from .team import ChiefOnly
from .models import Policy, Operator
from rest_framework.filters import SearchFilter
from rest_framework.permissions import BasePermission

from users.models import ManagerCode
from .models import Article, DeskCase, Presence, ReplyTemplate, TeamEntry, Attachment


RELEASE_MIGRATIONS = (
    "0025_attachment_voice_meta_attachment_voice_started_and_more",
    "0024_draftschedule_ticket_draft_checked",
    '0014_ticket_rating_requested',
    '0015_modelcall_policy_disabled_features_policy_targets_and_more',
    '0016_policy_threshold_incident',
    '0017_revision',
    '0018_policy_auto_assign_policy_capacity_rule',
    '0019_incident_excluded',
    '0020_policy_weights_qualityreview',
    '0021_operator_analytics',
    '0022_operator_last_pick_operator_preferences_and_more',
    '0023_comment_tone_comment_tone_ai',
)


class ManagerOnly(BasePermission):
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'manager'


class ArticleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Article
        fields = ('id', 'title', 'body', 'published', 'updated_at')


class ArticleViewSet(viewsets.ModelViewSet):
    permission_classes = [ChiefOnly]
    serializer_class = ArticleSerializer

    def perform_update(self, serializer):
        from django.db import transaction
        from .models import Revision
        with transaction.atomic():
            old=Article.objects.select_for_update().get(pk=serializer.instance.pk)
            Revision.objects.create(article=old,title=old.title,body=old.body,actor=self.request.user)
            serializer.instance=old
            serializer.save()

    queryset = Article.objects.order_by('-updated_at', '-pk')
    filter_backends = [SearchFilter]
    search_fields = ['title', 'body']

    @action(detail=False, methods=['post'])
    def preview(self, request):
        question = serializers.CharField(max_length=1500).run_validation(request.data.get('question'))
        return Response(retrieve(question))


@never_cache
def ready(request):
    try:
        for table in (Article, DeskCase, Presence, ReplyTemplate, TeamEntry, Attachment, Policy, Operator):
            table.objects.exists()
        ManagerCode.objects.exists()
        from django.db.migrations.recorder import MigrationRecorder
        applied = MigrationRecorder.Migration.objects.filter(
            app="tickets", name__in=RELEASE_MIGRATIONS
        ).count() == len(RELEASE_MIGRATIONS)
    except DatabaseError:
        return JsonResponse({'ready': False}, status=503)
    return JsonResponse({'ready': True, 'schema_current': applied})
